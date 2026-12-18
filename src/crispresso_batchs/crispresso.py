"""Build and run the CRISPRessoBatch command, then export the usual tables.

Plot generation is deliberately disabled (``--suppress_plots`` and
``--suppress_batch_summary_plots``): the toolkit produces tables only, so a run
does not need a plotting stack and result directories stay small. The batch HTML
report is still written by CRISPResso2 because it is a text report, not an image.
"""

from __future__ import annotations

import json
import logging
import shlex
import subprocess
from pathlib import Path
from typing import Callable, List

import pandas as pd

from .types import BatchAmpRecord, CrispressoRunOptions

logger = logging.getLogger(__name__)

# CRISPResso2 flags that suppress PNG/PDF production for the whole batch.
SUPPRESS_PLOT_ARGS = ("--suppress_plots", "--suppress_batch_summary_plots")

# Files CRISPRessoBatch writes its own stdout into (kept next to the results).
STDOUT_LOG_NAME = "CRISPRessoBatch.stdout.log"
COMMAND_FILE_NAME = "CRISPRessoBatch.command.txt"


def build_command(
    batch_file: Path,
    out_dir: Path,
    record: BatchAmpRecord,
    options: CrispressoRunOptions,
    expects_paired: bool,
) -> list[str]:
    """Build the CRISPRessoBatch argument list for one target.

    Several guides are passed as a single comma-joined ``--guide_seq`` value, for
    which CRISPResso2 creates one quantification window per guide (a single
    ``--quantification_window_center`` / ``--quantification_window_size`` value is
    broadcast to every guide).

    Args:
        batch_file: Per-target settings file, located inside ``out_dir``.
        out_dir: Per-target output directory.
        record: Target row of the amplicon table.
        options: Shared run options.
        expects_paired: Whether the input FASTQ is paired-end.

    Returns:
        The command as a list of arguments.
    """
    batch_rel = str(batch_file.relative_to(out_dir))
    guides = list(record.guides)

    if options.exclude_bp_from_left is not None:
        exclude_bp_left = str(options.exclude_bp_from_left)
    else:
        exclude_bp_left = "0" if guides else "10"

    if options.exclude_bp_from_right is not None:
        exclude_bp_right = str(options.exclude_bp_from_right)
    else:
        exclude_bp_right = "0" if guides else "10"

    cmd = [
        "CRISPRessoBatch",
        "--amplicon_seq",
        record.amplicon_seq,
        "--skip_failed",
        "--default_min_aln_score",
        str(options.min_aln_score),
        "--batch_setting",
        batch_rel,
        "-p",
        str(options.threads),
        "--exclude_bp_from_left",
        exclude_bp_left,
        "--exclude_bp_from_right",
        exclude_bp_right,
        *SUPPRESS_PLOT_ARGS,
    ]

    if guides:
        cmd.extend(["--guide_seq", ",".join(guides)])

    if record.quantification_window_coordinates:
        if len(guides) > 1:
            logger.warning(
                "%s: quantification_window_coordinates is amplicon-level and overrides the "
                "per-guide windows of the %d guides; leave it empty to keep one window per guide",
                record.name,
                len(guides),
            )
        cmd.extend(
            [
                "--quantification_window_coordinates",
                record.quantification_window_coordinates,
            ]
        )
    elif guides:
        cmd.extend(
            [
                "--quantification_window_center",
                str(options.window_center),
                "--quantification_window_size",
                str(options.window_size),
            ]
        )

    if expects_paired:
        cmd.extend(
            [
                "--min_paired_end_reads_overlap",
                str(options.min_paired_end_reads_overlap),
            ]
        )

    return cmd


def format_command(cmd: list[str]) -> str:
    """Render a command list as a copy-pasteable shell line."""
    return " ".join(shlex.quote(part) for part in cmd)


def run_crispresso_batch(
    batch_file: str | Path,
    out_dir: str | Path,
    record: BatchAmpRecord,
    options: CrispressoRunOptions,
    expects_paired: bool,
) -> int:
    """Run CRISPRessoBatch for one target and export the summary tables.

    Args:
        batch_file: Per-target settings file.
        out_dir: Per-target output directory.
        record: Target row of the amplicon table.
        options: Shared run options.
        expects_paired: Whether the input FASTQ is paired-end.

    Returns:
        The CRISPRessoBatch exit code.
    """
    out_dir = Path(out_dir).absolute()
    batch_file = Path(batch_file).absolute()

    cmd = build_command(batch_file, out_dir, record, options, expects_paired=expects_paired)
    text = format_command(cmd)
    logger.debug("CRISPRessoBatch command: %s", text)
    (out_dir / COMMAND_FILE_NAME).write_text(text + "\n")

    with open(out_dir / STDOUT_LOG_NAME, "w") as log_open:
        completed = subprocess.run(
            cmd,
            cwd=out_dir,
            stdout=log_open,
            stderr=log_open,
            check=False,
        )

    export_standard_reports(out_dir)
    return completed.returncode


# --------------------------------------------------------------------------
# Report conversion
# --------------------------------------------------------------------------


def convert_nucleotide_percentage_summary(input_txt: str | Path, output_xlsx: str | Path) -> None:
    """Convert ``Nucleotide_percentage_summary*.txt`` into a normalized xlsx."""
    input_txt = Path(input_txt)
    if not input_txt.exists() or input_txt.stat().st_size == 0:
        return
    input_df = pd.read_csv(input_txt, sep="\t", header=None, dtype=str)
    output_df = input_df[input_df[1].isin(["A", "T", "C", "G", "Nucleotide"])].copy().astype(object)

    samples = input_df[0][1:].drop_duplicates()
    for sample in samples:
        sample_df = input_df[(input_df[0] == sample) & (input_df[1].isin(["A", "T", "C", "G"]))]
        if sample_df.empty:
            continue

        numeric_sample = sample_df.iloc[:, 2:].apply(pd.to_numeric, errors="coerce")
        column_sums = numeric_sample.sum(axis=0).replace(0, pd.NA)
        normalized = numeric_sample.div(column_sums, axis=1)

        row_mask = output_df[0] == sample
        output_df.loc[row_mask, output_df.columns[2:]] = normalized.astype(object).values

    output_df.to_excel(output_xlsx, index=False, header=False)


def convert_editing_frequency(input_txt: str | Path, output_xlsx: str | Path) -> None:
    """Add Indel / Indel Rate columns and reorder the editing frequency table."""
    input_txt = Path(input_txt)
    if not input_txt.exists() or input_txt.stat().st_size == 0:
        return
    input_df = pd.read_csv(input_txt, sep="\t")

    required_columns = [
        "Only Insertions",
        "Only Deletions",
        "Insertions and Deletions",
        "Insertions and Substitutions",
        "Deletions and Substitutions",
        "Insertions Deletions and Substitutions",
        "Reads_aligned",
    ]
    missing_columns = [column for column in required_columns if column not in input_df.columns]
    if missing_columns:
        raise ValueError(
            f"convert_editing_frequency: missing columns in {input_txt}: {missing_columns}. "
            f"Available columns: {list(input_df.columns)}"
        )

    input_df["Indel"] = (
        input_df["Only Insertions"]
        + input_df["Only Deletions"]
        + input_df["Insertions and Deletions"]
        + input_df["Insertions and Substitutions"]
        + input_df["Deletions and Substitutions"]
        + input_df["Insertions Deletions and Substitutions"]
    )
    input_df["Indel Rate"] = input_df["Indel"] / input_df["Reads_aligned"]

    ordered_columns = (
        "Batch",
        "Amplicon",
        "Unmodified%",
        "Modified%",
        "Reads_in_input",
        "Reads_aligned_all_amplicons",
        "Reads_aligned",
        "Unmodified",
        "Modified",
        "Discarded",
        "Insertions",
        "Deletions",
        "Substitutions",
        "Indel",
        "Indel Rate",
    )
    input_df.loc[:, ordered_columns].to_excel(output_xlsx, index=False)


def _read_tsv_preserve_duplicate_headers(input_txt: str | Path) -> pd.DataFrame:
    """Read a TSV while keeping duplicate column names as they are."""
    rows: List[List[str]] = []
    with open(input_txt, "r") as handle:
        for line in handle:
            rows.append(line.rstrip("\n").split("\t"))

    if not rows:
        return pd.DataFrame()

    headers = rows[0]
    header_len = len(headers)

    normalized_rows: List[List[str]] = []
    for row in rows[1:]:
        if len(row) < header_len:
            row = row + [""] * (header_len - len(row))
        elif len(row) > header_len:
            row = row[:header_len]
        normalized_rows.append(row)

    return pd.DataFrame(normalized_rows, columns=headers)


def _make_unique_column_names(columns: list[object]) -> list[str]:
    """Suffix repeated column names with ``.1``, ``.2``, ..."""
    unique_names: list[str] = []
    seen: dict[str, int] = {}

    for raw_col in columns:
        col = str(raw_col)
        count = seen.get(col, 0)
        unique_names.append(col if count == 0 else f"{col}.{count}")
        seen[col] = count + 1

    return unique_names


def _extract_sgrna_sequence(sample_dir: Path) -> str | None:
    """Read the guide used for one sample from its CRISPResso2 info file."""
    info_path = sample_dir / "CRISPResso2_info.json"
    if not info_path.exists():
        return None

    try:
        with open(info_path, "r") as handle:
            info = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None

    guide_seq = (
        info.get("running_info", {}).get("args", {}).get("value", {}).get("guide_seq")
    )
    if guide_seq is None:
        return None

    normalized = str(guide_seq).strip()
    if not normalized or normalized.upper() in {"NONE", "NAN"}:
        return None
    return normalized


def aggregate_quantification_window_nucleotide_percentage_tables(
    report_dir: Path,
    out_dir: Path,
) -> None:
    """Stack every sample's quantification-window table into one xlsx."""
    sample_tables = sorted(
        report_dir.glob("CRISPResso_on_*/Quantification_window_nucleotide_percentage_table.txt")
    )
    if not sample_tables:
        return

    all_tables = []
    for table_path in sample_tables:
        table_df = _read_tsv_preserve_duplicate_headers(table_path)
        if table_df.empty:
            continue

        sample_name = table_path.parent.name
        if sample_name.startswith("CRISPResso_on_"):
            sample_name = sample_name[len("CRISPResso_on_") :]

        aggregate_df = table_df.copy()
        aggregate_df.columns = _make_unique_column_names(list(aggregate_df.columns))
        aggregate_df.insert(0, "Sample", sample_name)
        all_tables.append(aggregate_df)

    if all_tables:
        output_xlsx = out_dir / "Quantification_window_nucleotide_percentage_aggregated.xlsx"
        pd.concat(all_tables, ignore_index=True).to_excel(output_xlsx, index=False)


def aggregate_nucleotide_percentage_summary_tables(report_dir: Path, out_dir: Path) -> None:
    """Stack every ``Nucleotide_percentage_summary*.txt`` into one xlsx."""
    summary_tables = sorted(report_dir.glob("Nucleotide_percentage_summary*.txt"))
    if not summary_tables:
        return

    all_tables = []
    for table_path in summary_tables:
        table_df = _read_tsv_preserve_duplicate_headers(table_path)
        if table_df.empty:
            continue

        aggregate_df = table_df.copy()
        aggregate_df.columns = _make_unique_column_names(list(aggregate_df.columns))
        aggregate_df.insert(0, "SourceFile", table_path.name)
        all_tables.append(aggregate_df)

    if all_tables:
        output_xlsx = out_dir / "Nucleotide_percentage_summary_aggregated.xlsx"
        pd.concat(all_tables, ignore_index=True).to_excel(output_xlsx, index=False)


def convert_mapping_statistics(report_dir: Path, out_dir: Path) -> None:
    """Convert the batch mapping statistics table to xlsx."""
    mapping_txt = report_dir / "CRISPRessoBatch_mapping_statistics.txt"
    if not mapping_txt.exists() or mapping_txt.stat().st_size == 0:
        return

    mapping_df = pd.read_csv(mapping_txt, sep="\t")
    mapping_df.to_excel(out_dir / "CRISPRessoBatch_mapping_statistics.xlsx", index=False)


def export_standard_reports(out_dir: str | Path) -> None:
    """Run every report conversion, isolating failures from each other.

    A conversion failure (for example an incomplete run) must not hide a
    successful alignment, so each step is attempted independently and only warns.
    """
    out_dir = Path(out_dir)
    report_dir = out_dir / "CRISPRessoBatch_on_batch"
    if not report_dir.exists():
        return

    steps: list[tuple[str, Callable[[], None]]] = []

    for summary_txt in sorted(report_dir.glob("Nucleotide_percentage_summary*.txt")):
        steps.append(
            (
                f"nucleotide summary {summary_txt.name}",
                lambda path=summary_txt: convert_nucleotide_percentage_summary(
                    path, path.with_suffix(".xlsx")
                ),
            )
        )

    editing_txt = report_dir / "CRISPRessoBatch_quantification_of_editing_frequency.txt"
    if editing_txt.exists() and editing_txt.stat().st_size > 0:
        steps.append(
            (
                "editing frequency",
                lambda: convert_editing_frequency(editing_txt, editing_txt.with_suffix(".xlsx")),
            )
        )

    steps.extend(
        [
            (
                "quantification window aggregation",
                lambda: aggregate_quantification_window_nucleotide_percentage_tables(
                    report_dir, out_dir
                ),
            ),
            (
                "nucleotide summary aggregation",
                lambda: aggregate_nucleotide_percentage_summary_tables(report_dir, out_dir),
            ),
            ("mapping statistics", lambda: convert_mapping_statistics(report_dir, out_dir)),
        ]
    )

    for label, step in steps:
        try:
            step()
        except Exception as err:  # noqa: BLE001 - report conversion is best effort
            logger.warning("report export failed (%s): %s", label, err)