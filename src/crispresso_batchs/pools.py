"""96-well plate workflow: stage FASTQ per target, then run the batch workflow."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from .organize import materialize
from .types import CrispressoRunOptions, FastqMode
from .utils import human_duration, safe_dir_name
from .workflows import run_batch_workflow

logger = logging.getLogger(__name__)

# Header cells of the plate table may be plain numbers ("1".."12") or Excel-style
# labels ("A1".."F12"); both are reduced to the column number used in file names.
_COLUMN_LABEL = re.compile(r"^[A-Za-z]+(\d+)$")


def _column_number(col_name: object, index: int) -> str:
    """Return the column number used in ``...-F<col>`` file names."""
    text = str(col_name).strip()
    if text.isdigit():
        return str(int(text))

    match = _COLUMN_LABEL.match(text)
    if match:
        return str(int(match.group(1)))

    return str(index + 1)


def _parse_array_table(table_lines: List[str]) -> pd.DataFrame:
    """Parse the TSV block of one plate into a row x column DataFrame."""
    rows = [line.split("\t") for line in table_lines if line.strip()]
    if not rows:
        raise ValueError("Empty plate table block")

    header = [cell.strip() for cell in rows[0][1:]]
    row_names: List[str] = []
    values: List[List[str]] = []

    for row in rows[1:]:
        if not row:
            continue
        row_name = row[0].strip()
        if not row_name:
            continue

        cells = [cell.strip() for cell in row[1:]]
        if len(cells) < len(header):
            cells.extend([""] * (len(header) - len(cells)))
        values.append(cells[: len(header)])
        row_names.append(row_name)

    return pd.DataFrame(values, index=row_names, columns=header)


def parse_batch_arrays(batch_arrays_path: str | Path) -> Dict[Path, pd.DataFrame]:
    """Parse ``batch_arrays.txt`` into ``{FASTQ directory: plate table}``.

    The file alternates ``#`` comment lines naming a FASTQ directory and one TSV
    block describing a plate. Several ``#`` lines in a row share the block, which
    is how one plate layout is applied to several sequencing directories.

    Args:
        batch_arrays_path: Path to the plate mapping file.

    Returns:
        Mapping of absolute FASTQ directory to its plate table.

    Raises:
        FileNotFoundError: If the mapping file does not exist.
        ValueError: If a block cannot be parsed.
    """
    path = Path(batch_arrays_path)
    if not path.exists():
        raise FileNotFoundError(f"Plate mapping file not found: {path}")

    with open(path, "r") as handle:
        lines = [line.rstrip("\n") for line in handle]

    blocks: List[Tuple[List[str], List[str]]] = []
    current_paths: List[str] = []
    current_table: List[str] = []

    for line in lines:
        if not line.strip():
            continue

        if line.startswith("#"):
            if current_paths and current_table:
                blocks.append((current_paths, current_table))
                current_paths = []
                current_table = []
            current_paths.append(line.lstrip("#").strip())
        else:
            current_table.append(line)

    if current_paths and current_table:
        blocks.append((current_paths, current_table))

    if not blocks:
        raise ValueError(f"No plate block (lines starting with '#') found in {path}")

    out: Dict[Path, pd.DataFrame] = {}
    for fq_paths, table_lines in blocks:
        array_df = _parse_array_table(table_lines)
        for fq_path in fq_paths:
            out[Path(fq_path).expanduser().absolute()] = array_df.copy()

    return out


def create_rawdata_dir(
    fq_dir_array_dict: Dict[Path, pd.DataFrame],
    out_dir: str | Path,
    copy_files: bool = True,
    dry_run: bool = False,
) -> Dict[Path, Dict[str, int]]:
    """Stage FASTQ files into ``<out>/<target>/rawdata/`` and report per well status.

    Args:
        fq_dir_array_dict: Output of :func:`parse_batch_arrays`.
        out_dir: Output directory.
        copy_files: Copy instead of symlink.
        dry_run: Only report what would be staged.

    Returns:
        Per plate counts of ``yes`` / ``no`` / ``na`` wells.
    """
    out_dir = Path(out_dir).absolute()
    stats: Dict[Path, Dict[str, int]] = {}
    exists_lines: List[str] = []

    for fq_dir, array_df in fq_dir_array_dict.items():
        fq_dir = Path(fq_dir).absolute()
        fq_name_prefix = fq_dir.name
        counts = {"yes": 0, "no": 0, "na": 0}
        guarded_cells = 0

        if not fq_dir.is_dir():
            logger.error("FASTQ directory not found: %s", fq_dir)

        exists_lines.append(f"# {fq_dir}")
        for row_name in array_df.index:
            status_line = [str(row_name)]
            for col_index, col_name in enumerate(array_df.columns):
                col_num = _column_number(col_name, col_index)
                cell = str(array_df.loc[row_name, col_name]).strip()

                if not cell or cell.lower() == "nan" or "|" not in cell:
                    status_line.append("NA")
                    counts["na"] += 1
                    continue

                if cell.count("|") > 1:
                    guarded_cells += 1

                sample, target = [piece.strip() for piece in cell.split("|", 1)]
                if not sample or not target:
                    status_line.append("NA")
                    counts["na"] += 1
                    continue

                sample_name = f"{sample}--{fq_name_prefix}--{row_name}{col_num}"
                target_rawdata = out_dir / safe_dir_name(target) / "rawdata"

                fastq_r1 = None
                fastq_r2 = None
                for ext in (".fq.gz", ".fastq.gz"):
                    r1_candidate = fq_dir / f"{fq_name_prefix}-R{row_name}-F{col_num}.R1{ext}"
                    r2_candidate = fq_dir / f"{fq_name_prefix}-R{row_name}-F{col_num}.R2{ext}"
                    if r1_candidate.exists() and r2_candidate.exists():
                        fastq_r1, fastq_r2 = r1_candidate, r2_candidate
                        break

                if fastq_r1 is None or fastq_r2 is None:
                    logger.warning(
                        "missing FASTQ for plate %s well %s%s (%s)",
                        fq_name_prefix,
                        row_name,
                        col_num,
                        fq_dir,
                    )
                    status_line.append("No")
                    counts["no"] += 1
                    continue

                if not dry_run:
                    materialize(fastq_r1, target_rawdata / f"{sample_name}.R1.fq.gz", copy_files)
                    materialize(fastq_r2, target_rawdata / f"{sample_name}.R2.fq.gz", copy_files)
                status_line.append("Yes")
                counts["yes"] += 1

            exists_lines.append("\t".join(status_line))

        if guarded_cells:
            logger.warning(
                "plate %s: %d cell(s) contain more than one '|'; only the first is used as "
                "the target name",
                fq_name_prefix,
                guarded_cells,
            )
        stats[fq_dir] = counts
        logger.info(
            "plate %s: %d well(s) staged, %d missing, %d empty",
            fq_name_prefix,
            counts["yes"],
            counts["no"],
            counts["na"],
        )

    if not dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "fq_is_exists.txt").write_text("\n".join(exists_lines) + "\n")

    return stats


def run_pools_workflow(
    batch_arrays: str | Path,
    batch_amp: str | Path,
    out_dir: str | Path,
    options: CrispressoRunOptions,
    copy_fastq: bool = True,
    jobs: int = 1,
    dry_run: bool = False,
    argv: Optional[Sequence[str]] = None,
) -> Tuple[List[str], List[str]]:
    """Stage plate reads per target, then run the batch workflow on them.

    Args:
        batch_arrays: Plate mapping file.
        batch_amp: Amplicon table.
        out_dir: Output directory.
        options: Shared run options.
        copy_fastq: Copy FASTQ instead of symlinking.
        jobs: Number of targets processed concurrently.
        dry_run: Stage nothing, print the commands that would run.
        argv: Original command line, recorded in the run manifest.

    Returns:
        ``(succeeded_targets, failed_targets)``.
    """
    out_dir = Path(out_dir).absolute()

    started = time.time()
    fq_dir_array_dict = parse_batch_arrays(batch_arrays)
    create_rawdata_dir(fq_dir_array_dict, out_dir, copy_files=copy_fastq, dry_run=dry_run)
    if dry_run:
        logger.info("Dry run: staged nothing, %s", human_duration(time.time() - started))

    return run_batch_workflow(
        fq_dir=out_dir,
        batch_amp=batch_amp,
        out_dir=out_dir,
        mode=FastqMode.PAIRED,
        options=options,
        copy_fastq=False,
        input_subdir="rawdata",
        jobs=jobs,
        dry_run=dry_run,
        workflow="pools",
        argv=argv,
    )