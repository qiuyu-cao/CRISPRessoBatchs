"""Orchestration: resolve targets, run them (optionally in parallel), summarise."""

from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from ._version import __version__
from .crispresso import build_command, format_command, run_crispresso_batch
from .organize import build_batch_file
from .table import load_batch_amp_records, report_missing_guides
from .types import BatchAmpRecord, CrispressoRunOptions, FastqMode
from .utils import git_commit, human_duration, platform_info, safe_dir_name

logger = logging.getLogger(__name__)

SUCCEEDED = "succeeded"
FAILED = "failed"
SKIPPED = "skipped"
PLANNED = "planned"
MISSING = "missing"

MANIFEST_NAME = "crispressobatchs_run.json"
SUMMARY_NAME = "summary.tsv"

# CRISPResso2 writes a status file that is not always valid JSON (its message
# carries an ASCII-art logo with backslashes), so the fields are also scraped.
_PERCENT_RE = re.compile(r'"percent_complete"\s*:\s*([0-9]+(?:\.[0-9]+)?)')
_COMPLETED_RE = re.compile(r'"completed"\s*:\s*(true|false)', re.IGNORECASE)


@dataclass
class TargetResult:
    """Outcome of one target."""

    name: str
    status: str
    returncode: Optional[int] = None
    elapsed_s: float = 0.0
    result_dir: str = ""
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status in (SUCCEEDED, SKIPPED, PLANNED)


def _is_batch_completed(result_dir: Path) -> bool:
    """True when CRISPRessoBatch recorded ``percent_complete == 100``.

    The status file CRISPResso2 writes is not always valid JSON: its completion
    message contains an ASCII-art logo with backslashes (``\_``), which breaks
    strict parsing. The percentage is therefore read by regex first, with a
    ``json`` fallback for files that do parse.

    Called only when the status file exists, so a crash mid-run (status file
    present, percentage below 100) never counts as complete.
    """
    status_file = result_dir / "CRISPRessoBatch_on_batch" / "CRISPRessoBatch_status.json"
    if not status_file.exists():
        return False

    try:
        text = status_file.read_text(errors="replace")
    except OSError:
        return False

    match = _PERCENT_RE.search(text)
    if match:
        try:
            if float(match.group(1)) >= 100:
                return True
        except ValueError:
            pass

    match = _COMPLETED_RE.search(text)
    if match and match.group(1).lower() == "true":
        return True

    try:
        status = json.loads(text)
    except json.JSONDecodeError:
        return False
    percent = status.get("percent_complete", 0)
    return isinstance(percent, (int, float)) and percent >= 100


def _resolve_sample_input_dir(base_dir: Path, record_name: str) -> Optional[Path]:
    """Find the per-target input directory, tolerating sanitized names."""
    candidates = [base_dir / record_name]
    safe_name = safe_dir_name(record_name)
    if safe_name != record_name:
        candidates.append(base_dir / safe_name)

    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def _count_samples(batch_file: Path) -> int:
    """Number of sample rows in a generated ``batch.txt`` (header excluded)."""
    if not batch_file.exists():
        return 0
    with open(batch_file) as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def _execute_target(
    record: BatchAmpRecord,
    sample_fq_dir: Path,
    result_dir: Path,
    mode: FastqMode,
    options: CrispressoRunOptions,
    copy_fastq: bool,
    use_original_paths: bool,
    dry_run: bool = False,
) -> TargetResult:
    """Run one target, converting any failure into a result row."""
    if not dry_run and options.skip_existing and _is_batch_completed(result_dir):
        logger.info("[skip] %s: already complete", record.name)
        return TargetResult(record.name, SKIPPED, 0, 0.0, str(result_dir), "already complete")

    batch_file = result_dir / "batch.txt"
    expects_paired = mode is FastqMode.PAIRED

    if dry_run:
        cmd = build_command(batch_file, result_dir, record, options, expects_paired=expects_paired)
        print(format_command(cmd), flush=True)
        return TargetResult(record.name, PLANNED, None, 0.0, str(result_dir), "dry run")

    started = time.time()
    try:
        result_dir.mkdir(parents=True, exist_ok=True)
        batch_file, _ = build_batch_file(
            sample_fq_dir,
            result_dir,
            mode,
            copy_files=copy_fastq,
            use_original_paths=use_original_paths,
        )
        sample_count = _count_samples(batch_file)
        if sample_count == 0:
            raise RuntimeError(f"no FASTQ matched under {sample_fq_dir}")

        if record.is_multi_guide:
            logger.info(
                "%s: %d guides, one quantification window each: %s",
                record.name,
                len(record.guides),
                ", ".join(record.guides),
            )

        returncode = run_crispresso_batch(
            batch_file=batch_file,
            out_dir=result_dir,
            record=record,
            options=options,
            expects_paired=expects_paired,
        )
    except Exception as err:  # noqa: BLE001 - one target must not kill the batch
        elapsed = time.time() - started
        logger.error("%s: %s", record.name, err)
        return TargetResult(record.name, FAILED, None, elapsed, str(result_dir), str(err))

    elapsed = time.time() - started
    status = SUCCEEDED if returncode == 0 else FAILED
    message = f"{sample_count} sample(s)"
    if returncode != 0:
        logger.error("%s: CRISPRessoBatch exit code %s", record.name, returncode)
    else:
        logger.info("[ok] %s: %s in %s (%s)", record.name, status, human_duration(elapsed), message)
    return TargetResult(record.name, status, returncode, elapsed, str(result_dir), message)


def _execute_all(
    items: Sequence[Tuple[BatchAmpRecord, Path, Path]],
    mode: FastqMode,
    options: CrispressoRunOptions,
    copy_fastq: bool,
    use_original_paths: bool,
    jobs: int,
    dry_run: bool,
) -> List[TargetResult]:
    """Run prepared targets, sequentially or with ``jobs`` worker threads."""
    kwargs = dict(
        mode=mode,
        options=options,
        copy_fastq=copy_fastq,
        use_original_paths=use_original_paths,
        dry_run=dry_run,
    )

    if dry_run:
        return [_execute_target(record, fq_dir, result_dir, **kwargs) for record, fq_dir, result_dir in items]

    if jobs <= 1 or len(items) == 1:
        return [_execute_target(record, fq_dir, result_dir, **kwargs) for record, fq_dir, result_dir in items]

    results: List[Optional[TargetResult]] = [None] * len(items)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {
            pool.submit(_execute_target, record, fq_dir, result_dir, **kwargs): index
            for index, (record, fq_dir, result_dir) in enumerate(items)
        }
        for future in as_completed(futures):
            index = futures[future]
            record = items[index][0]
            try:
                results[index] = future.result()
            except Exception as err:  # noqa: BLE001 - defensive, should not happen
                results[index] = TargetResult(
                    record.name, FAILED, None, 0.0, str(items[index][2]), str(err)
                )

    return [row for row in results if row is not None]


def write_summary_table(out_dir: Path, results: Sequence[TargetResult]) -> Path:
    """Write ``summary.tsv`` next to the results."""
    path = out_dir / SUMMARY_NAME
    lines = ["target\tstatus\texit_code\telapsed_s\tresult_dir\tmessage"]
    for row in results:
        lines.append(
            "\t".join(
                [
                    row.name,
                    row.status,
                    "" if row.returncode is None else str(row.returncode),
                    f"{row.elapsed_s:.1f}",
                    row.result_dir,
                    row.message.replace("\t", " "),
                ]
            )
        )
    path.write_text("\n".join(lines) + "\n")
    return path


def write_run_manifest(
    out_dir: str | Path,
    workflow: str,
    argv: Optional[Sequence[str]],
    results: Sequence[TargetResult],
    elapsed_s: float,
    options: Optional[CrispressoRunOptions] = None,
) -> Path:
    """Record what was run, with which version, on which platform.

    The manifest is the provenance anchor of a result directory: it survives
    copying the results elsewhere and answers "which code produced this?".
    """
    out_dir = Path(out_dir)
    payload = {
        "tool": "crispressobatchs",
        "version": __version__,
        "git_commit": git_commit(),
        "workflow": workflow,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_s": round(elapsed_s, 1),
        "platform": platform_info(),
        "argv": list(argv or []),
        "options": asdict(options) if options is not None else None,
        "targets": [asdict(row) for row in results],
    }

    path = out_dir / MANIFEST_NAME
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return path


def run_batch_workflow(
    fq_dir: str | Path,
    batch_amp: str | Path,
    out_dir: str | Path,
    mode: FastqMode,
    options: CrispressoRunOptions,
    copy_fastq: bool = False,
    use_original_paths: bool = False,
    input_subdir: Optional[str] = None,
    jobs: int = 1,
    dry_run: bool = False,
    workflow: str = "batch",
    argv: Optional[Sequence[str]] = None,
) -> Tuple[List[str], List[str]]:
    """Run the batch workflow over every target of the amplicon table.

    Args:
        fq_dir: Directory holding one subdirectory per target name.
        batch_amp: Amplicon table (xlsx/csv/tsv).
        out_dir: Output directory; one subdirectory per target is created.
        mode: FASTQ input mode.
        options: Shared run options.
        copy_fastq: Copy FASTQ instead of symlinking.
        use_original_paths: Reference the original FASTQ paths.
        input_subdir: Read FASTQ from this subdirectory of each target folder
            (used by the pools workflow, which stages reads under ``rawdata/``).
        jobs: Number of targets processed concurrently.
        dry_run: Print commands instead of running CRISPRessoBatch.
        workflow: Name recorded in the run manifest.
        argv: Original command line, recorded in the run manifest.

    Returns:
        ``(succeeded_targets, failed_targets)``.
    """
    fq_dir = Path(fq_dir).absolute()
    out_dir = Path(out_dir).absolute()

    if not fq_dir.is_dir():
        raise FileNotFoundError(f"FASTQ directory not found: {fq_dir}")

    records = load_batch_amp_records(batch_amp)
    report_missing_guides(records)

    started_all = time.time()
    results: List[TargetResult] = []
    items: List[Tuple[BatchAmpRecord, Path, Path]] = []

    for record in records:
        sample_root_dir = _resolve_sample_input_dir(fq_dir, record.name)
        if sample_root_dir is None:
            logger.error("%s: input directory not found under %s", record.name, fq_dir)
            results.append(
                TargetResult(
                    record.name,
                    MISSING,
                    None,
                    0.0,
                    str(out_dir / safe_dir_name(record.name)),
                    f"input directory not found under {fq_dir}",
                )
            )
            continue

        sample_fq_dir = sample_root_dir / input_subdir if input_subdir else sample_root_dir
        if not sample_fq_dir.is_dir():
            logger.error("%s: FASTQ subdirectory not found: %s", record.name, sample_fq_dir)
            results.append(
                TargetResult(
                    record.name,
                    MISSING,
                    None,
                    0.0,
                    str(out_dir / safe_dir_name(record.name)),
                    f"FASTQ subdirectory not found: {sample_fq_dir}",
                )
            )
            continue

        items.append((record, sample_fq_dir, out_dir / safe_dir_name(record.name)))

    results.extend(
        _execute_all(
            items,
            mode=mode,
            options=options,
            copy_fastq=copy_fastq,
            use_original_paths=use_original_paths,
            jobs=jobs,
            dry_run=dry_run,
        )
    )

    succeeded = [row.name for row in results if row.status in (SUCCEEDED, SKIPPED, PLANNED)]
    failed = [row.name for row in results if row.status in (FAILED, MISSING)]

    if not dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        write_summary_table(out_dir, results)
        write_run_manifest(
            out_dir,
            workflow=workflow,
            argv=argv,
            results=results,
            elapsed_s=time.time() - started_all,
            options=options,
        )
        skipped = sum(1 for row in results if row.status == SKIPPED)
        logger.info(
            "Done: %d succeeded, %d skipped, %d failed in %s",
            len(succeeded) - skipped,
            skipped,
            len(failed),
            human_duration(time.time() - started_all),
        )
        if failed:
            logger.error("Failed targets: %s", ", ".join(failed))
    else:
        logger.info("Dry run: %d command(s) printed", len(items))

    return succeeded, failed