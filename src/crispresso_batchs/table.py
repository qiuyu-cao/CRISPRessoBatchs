"""Read and normalize the amplicon table (``batch_amp``)."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List, Optional, Sequence

import pandas as pd

from .types import BatchAmpRecord
from .utils import normalize_guide_string, reverse_complement

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = {"name", "amplicon_seq"}

# Column names accepted for the guide field, in priority order.
GUIDE_COLUMNS = ("sgRNA", "guide_seq")


def read_table(table_path: str | Path) -> pd.DataFrame:
    """Read an xlsx/xls/csv/tsv table with stripped column names.

    Args:
        table_path: Path to the table file.

    Returns:
        DataFrame whose column names have surrounding whitespace removed.

    Raises:
        FileNotFoundError: If ``table_path`` does not exist.
        ValueError: If the file cannot be parsed as a supported table.
    """
    path = Path(table_path)
    if not path.exists():
        raise FileNotFoundError(f"Amplicon table not found: {path}")

    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        df = pd.read_excel(path)
    elif suffix == ".csv":
        df = pd.read_csv(path)
    elif suffix in {".tsv", ".txt"}:
        df = pd.read_csv(path, sep="\t")
    else:
        try:
            df = pd.read_excel(path)
        except Exception:  # noqa: BLE001 - fall back to text parsing
            df = pd.read_csv(path)

    df.columns = [str(column).strip() for column in df.columns]
    return df


def _coerce_int_str(value: object) -> Optional[str]:
    """Return ``value`` as a plain integer string, or None when not numeric."""
    if pd.isna(value):
        return None

    text = str(value).strip()
    if not text:
        return None

    text = re.sub(r"\.0+$", "", text)
    try:
        return str(int(float(text)))
    except ValueError:
        return None


def normalize_window_coordinates(row: pd.Series) -> Optional[str]:
    """Return ``start-end`` from either coordinate column or start/end columns."""
    if "quantification_window_coordinates" in row.index:
        raw = row["quantification_window_coordinates"]
        if not pd.isna(raw):
            text = str(raw).strip()
            if text:
                text = re.sub(r"[;,，\s]+", "_", text)
                text = re.sub(r"_+", "_", text).strip("_")
                return text

    start = _coerce_int_str(row.get("window_start"))
    end = _coerce_int_str(row.get("window_end"))
    if start is not None and end is not None:
        return f"{start}-{end}"

    return None


def _read_guide_field(row: pd.Series) -> Optional[str]:
    """Read the guide cell of one row, normalized for CRISPResso2."""
    for column in GUIDE_COLUMNS:
        if column not in row.index:
            continue
        if pd.isna(row[column]):
            continue
        normalized = normalize_guide_string(row[column])
        if normalized:
            return normalized
    return None


def load_batch_amp_records(table_path: str | Path) -> List[BatchAmpRecord]:
    """Load all usable target rows of an amplicon table.

    Rows without ``name`` or ``amplicon_seq`` are skipped.

    Args:
        table_path: Path to the table file.

    Returns:
        Parsed records in table order.

    Raises:
        ValueError: If required columns are missing or no usable row is left.
    """
    df = read_table(table_path)
    missing = REQUIRED_COLUMNS.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in amplicon table: {sorted(missing)}")

    records: List[BatchAmpRecord] = []
    for _, row in df.iterrows():
        name = str(row["name"]).strip()
        amplicon_seq = str(row["amplicon_seq"]).strip()

        if not name or name.lower() == "nan":
            continue
        if not amplicon_seq or amplicon_seq.lower() == "nan":
            continue

        records.append(
            BatchAmpRecord(
                name=name,
                amplicon_seq=amplicon_seq,
                sgRNA=_read_guide_field(row),
                quantification_window_coordinates=normalize_window_coordinates(row),
            )
        )

    if not records:
        raise ValueError(f"No usable target rows found in {table_path}")
    return records


def missing_guides(record: BatchAmpRecord) -> List[str]:
    """Return guides that cannot be located on either strand of the amplicon.

    CRISPResso2 silently produces a poor alignment when a guide does not match,
    which looks like "no editing". Checking up front turns that silent failure
    into a clear message.

    Args:
        record: One target row.

    Returns:
        Guide sequences absent from the amplicon (forward or reverse complement).
    """
    amplicon = record.amplicon_seq.upper().replace("U", "T")
    missing: List[str] = []
    for guide in record.guides:
        probe = guide.upper().replace("U", "T")
        if probe in amplicon or reverse_complement(probe) in amplicon:
            continue
        missing.append(guide)
    return missing


def report_missing_guides(records: Sequence[BatchAmpRecord]) -> None:
    """Log a warning for every target whose guide is not in its amplicon."""
    for record in records:
        absent = missing_guides(record)
        if absent:
            logger.warning(
                "%s: guide(s) not found in amplicon_seq: %s",
                record.name,
                ", ".join(absent),
            )