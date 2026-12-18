"""ACtN statistics from CRISPRessoBatch allele tables (``baseconvert``).

For each target the allele table of every sample is cut to the quantification
window of its guide(s), then substitution classes are summed per sample.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import zipfile
from collections import OrderedDict, defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

from .table import GUIDE_COLUMNS, read_table
from .utils import reverse_complement, split_guides

logger = logging.getLogger(__name__)

# Substitution classes reported by stat_cutted_alleles, in output order.
SUBSTITUTION_METRICS = ("A>G", "C>T/G/A", "A>G|C>T")

ALLELES_DIR_NAME = "CRISPRessoBatch_on_batch"


def search_alleles_files(batch_dir: str | Path) -> Tuple[List[str], List[Path]]:
    """Collect ``Alleles_frequency_table.zip`` of every sample of one target.

    Args:
        batch_dir: Per-target result directory.

    Returns:
        ``(sample_names, zip_paths)``; samples without an allele table are dropped.
    """
    batch_dir = Path(batch_dir) / ALLELES_DIR_NAME
    if not batch_dir.exists():
        return [], []

    sample_dirs = sorted([directory for directory in batch_dir.iterdir() if directory.is_dir()])
    sample_names = [
        directory.name[len("CRISPResso_on_") :]
        if directory.name.startswith("CRISPResso_on_")
        else directory.name
        for directory in sample_dirs
    ]
    sample_alleles = [directory / "Alleles_frequency_table.zip" for directory in sample_dirs]

    checked_names: List[str] = []
    checked_alleles: List[Path] = []
    for sample_name, alleles_zip in zip(sample_names, sample_alleles):
        if not alleles_zip.exists():
            logger.warning("Alleles_frequency_table.zip not found for sample %s", sample_name)
            continue
        checked_names.append(sample_name)
        checked_alleles.append(alleles_zip)

    return checked_names, checked_alleles


def sgrna_positions_in_amplicon(sgrnas: List[str], amplicon: str) -> List[Tuple[int, int]]:
    """Locate guides in the amplicon, one 1-based inclusive window each.

    Each guide is searched on the forward strand first, then as its reverse
    complement, matching how CRISPResso2 builds quantification windows.

    Args:
        sgrnas: Guide sequences, in reporting order.
        amplicon: Amplicon sequence.

    Returns:
        One ``(start, end)`` pair per guide.

    Raises:
        ValueError: If a guide is found on neither strand.
    """
    amplicon_upper = amplicon.upper()
    positions: List[Tuple[int, int]] = []
    for guide in sgrnas:
        probe = guide.upper().replace("U", "T")
        pos = amplicon_upper.find(probe)
        if pos == -1:
            pos = amplicon_upper.find(reverse_complement(probe))
        if pos == -1:
            raise ValueError(f"guide {guide} not found in amplicon")
        positions.append((pos + 1, pos + len(probe)))
    return positions


def sgrna_position_in_amplicon(sgrna: str, amplicon: str) -> Tuple[int, int]:
    """Locate exactly one guide in the amplicon.

    Raises:
        ValueError: If the cell holds zero or several guides, or the guide is absent.
    """
    guides = split_guides(sgrna)
    if len(guides) != 1:
        raise ValueError(f"Expected exactly one sgRNA, got {len(guides)}: {sgrna!r}")
    return sgrna_positions_in_amplicon(guides, amplicon)[0]


def unzip_file(zip_path: str | Path, extract_to: str | Path | None = None) -> Path:
    """Extract an allele zip once, atomically, so workers cannot race."""
    zip_path = Path(zip_path)
    if extract_to is None:
        extract_to = zip_path.with_suffix("")
    extract_to = Path(extract_to)

    if extract_to.exists():
        return extract_to

    temp_dir = Path(tempfile.mkdtemp(prefix="crispresso_unzip_", dir=extract_to.parent))
    try:
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(temp_dir)

        try:
            shutil.move(str(temp_dir), str(extract_to))
        except shutil.Error:
            pass  # another worker finished first
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)

    return extract_to


def cut_aligned_pair(
    aligned_sequence: str,
    reference_sequence: str,
    window_start: int,
    window_end: int,
) -> Tuple[str, str]:
    """Cut an aligned pair by reference coordinates (1-based inclusive)."""
    ref_index_map: List[int] = []
    for idx, base in enumerate(reference_sequence):
        if base != "-":
            ref_index_map.append(idx)

    if window_start < 1:
        window_start = 1
    if window_end > len(ref_index_map):
        window_end = len(ref_index_map)
    if window_end < window_start:
        return "", ""

    left_idx = ref_index_map[window_start - 1]
    right_idx = ref_index_map[window_end - 1] + 1
    return aligned_sequence[left_idx:right_idx], reference_sequence[left_idx:right_idx]


def cut_alleles_file(
    alleles_file: str | Path,
    window_start: int,
    window_end: int,
    output_file: str | Path,
) -> None:
    """Write the allele table cut to ``[window_start, window_end]``.

    Output columns: aligned window, reference window, read count, percentage.
    """
    out_dict: Dict[str, int] = defaultdict(int)

    with open(alleles_file) as handle:
        _ = handle.readline()
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue

            aligned_seq = parts[0]
            reference_seq = parts[1]
            try:
                count = int(parts[7])
            except ValueError:
                continue

            cut_aligned, cut_reference = cut_aligned_pair(
                aligned_seq, reference_seq, window_start, window_end
            )
            if not cut_aligned or not cut_reference:
                continue

            out_dict[f"{cut_aligned}|{cut_reference}"] += count

    out_list = sorted(out_dict.items(), key=lambda item: item[1], reverse=True)
    total_reads = sum(count for _, count in out_list)

    with open(output_file, "w") as out_handle:
        for sequences, count in out_list:
            cut_aligned, cut_reference = sequences.split("|", 1)
            pct = (count / total_reads * 100) if total_reads else 0
            out_handle.write(
                "\t".join([cut_aligned, cut_reference, str(count), f"{pct:.2f}"]) + "\n"
            )


def stat_cutted_alleles(alleles_file: str | Path) -> dict:
    """Sum substitution classes of a cut allele table.

    Rows carrying indels or below 0.1% are ignored, so the metrics describe
    clean, whole-window substitution alleles only.
    """
    substitution_dict = {metric: 0.0 for metric in SUBSTITUTION_METRICS}

    with open(alleles_file) as handle:
        for line in handle:
            aligned_seq, reference_seq, _count, pct = line.strip().split("\t")
            pct_value = float(pct)

            if "-" in aligned_seq or "-" in reference_seq:
                continue
            if pct_value < 0.1:
                continue

            substitutions = [
                f"{reference_seq[idx]}>{aligned_seq[idx]}"
                for idx in range(len(aligned_seq))
                if aligned_seq[idx] != reference_seq[idx]
            ]
            if not substitutions:
                continue

            substitutions_set = set(substitutions)
            if substitutions_set == {"A>G"}:
                substitution_dict["A>G"] += pct_value
            elif len({"C>T", "C>G", "C>A"} & substitutions_set) == len(substitutions_set):
                substitution_dict["C>T/G/A"] += pct_value
            elif substitutions_set == {"A>G", "C>T"}:
                substitution_dict["A>G|C>T"] += pct_value

    return substitution_dict


def _write_substitution_stats(
    out_stat: str | Path,
    per_sample_stats: "OrderedDict[str, List[dict]]",
    guides: List[str],
    windows: List[Tuple[int, int]],
) -> None:
    """Write per-sample substitution statistics to one Excel file.

    A single guide keeps the flat layout (one column per substitution class) so
    old and new outputs stay comparable. Several guides get one column block per
    guide plus a ``guides`` sheet recording where each guide sits in the amplicon.
    """
    out_stat = Path(out_stat)

    if len(guides) <= 1:
        flat = {name: stats[0] for name, stats in per_sample_stats.items() if stats}
        pd.DataFrame(flat).T.to_excel(out_stat)
        return

    labels = [f"sgRNA_{idx}" for idx in range(1, len(guides) + 1)]
    columns = pd.MultiIndex.from_product([labels, list(SUBSTITUTION_METRICS)])

    rows: "OrderedDict[str, dict]" = OrderedDict()
    for name, stats in per_sample_stats.items():
        row = {}
        for label, metrics in zip(labels, stats):
            for metric in SUBSTITUTION_METRICS:
                row[(label, metric)] = metrics.get(metric, 0.0)
        rows[name] = row

    stats_df = pd.DataFrame(rows).T.reindex(columns=columns)

    guide_table = pd.DataFrame(
        {
            "guide": labels,
            "sequence": guides,
            "amplicon_start": [window[0] for window in windows],
            "amplicon_end": [window[1] for window in windows],
            "length": [len(guide) for guide in guides],
        }
    )

    with pd.ExcelWriter(out_stat) as writer:
        stats_df.to_excel(writer, sheet_name="ACtN_stat")
        guide_table.to_excel(writer, sheet_name="guides", index=False)


def run_baseconvert_for_target(
    batch_dir: str | Path,
    sgrna: str,
    amplicon: str,
    out_stat: str | Path,
) -> None:
    """Collect ACtN statistics for one target, one window per guide."""
    guides = split_guides(sgrna)
    if not guides:
        raise ValueError("No sgRNA given for baseconvert")
    windows = sgrna_positions_in_amplicon(guides, amplicon)
    multi_guide = len(guides) > 1

    sample_names, sample_allele_zips = search_alleles_files(batch_dir)

    sample_alleles_txts: List[Path] = []
    for alleles_zip in sample_allele_zips:
        extract_to = unzip_file(alleles_zip)
        sample_alleles_txts.append(extract_to / "Alleles_frequency_table.txt")

    per_sample_stats: "OrderedDict[str, List[dict]]" = OrderedDict()
    for sample_name, alleles_txt in zip(sample_names, sample_alleles_txts):
        guide_stats: List[dict] = []
        for guide_idx, (window_start, window_end) in enumerate(windows, start=1):
            if multi_guide:
                cutted = alleles_txt.parent / f"{alleles_txt.stem}_cutted_sgRNA_{guide_idx}.txt"
            else:
                cutted = alleles_txt.parent / f"{alleles_txt.stem}_cutted.txt"
            cut_alleles_file(alleles_txt, window_start, window_end, cutted)
            guide_stats.append(stat_cutted_alleles(cutted))
        per_sample_stats[sample_name] = guide_stats

    _write_substitution_stats(out_stat, per_sample_stats, guides, windows)


def _run_one(params) -> None:
    batch_dir, sgrna, amplicon, out_stat = params
    run_baseconvert_for_target(batch_dir, sgrna, amplicon, out_stat)


def _is_up_to_date(out_stat: Path, sample_dir: Path) -> bool:
    """True when ``ACtN_stat.xlsx`` is newer than every allele table it uses."""
    if not out_stat.exists():
        return False
    out_mtime = out_stat.stat().st_mtime
    for alleles_zip in sample_dir.glob(f"{ALLELES_DIR_NAME}/CRISPResso_on_*/Alleles_frequency_table.zip"):
        if alleles_zip.stat().st_mtime > out_mtime:
            return False
    return True


def run_baseconvert_batch(
    batch_amp: str | Path,
    batch_results_dir: str | Path,
    threads: int = 12,
    force: bool = False,
) -> int:
    """Run ACtN statistics for every target of a batch run.

    Args:
        batch_amp: Amplicon table with ``name``/``amplicon_seq`` and a guide column.
        batch_results_dir: Directory holding the per-target result directories.
        threads: Worker count for multiprocessing.
        force: Recompute even when ``ACtN_stat.xlsx`` is already current.

    Returns:
        Number of targets processed.

    Raises:
        ValueError: If required columns are missing or a guide is absent from its
            amplicon (reported before any worker starts).
    """
    batch_results_dir = Path(batch_results_dir)
    batch_df = read_table(batch_amp)

    required = {"name", "amplicon_seq"}
    missing = required.difference(batch_df.columns)
    if missing:
        raise ValueError(f"Missing required columns for baseconvert: {sorted(missing)}")
    if not any(column in batch_df.columns for column in GUIDE_COLUMNS):
        raise ValueError(
            f"Missing guide column for baseconvert: expected one of {list(GUIDE_COLUMNS)}"
        )

    params_list = []
    for _, row in batch_df.iterrows():
        name = str(row["name"]).strip()
        amplicon = str(row["amplicon_seq"]).strip()
        if not name or name.lower() == "nan":
            continue
        if not amplicon or amplicon.lower() == "nan":
            continue

        guides: List[str] = []
        sgrna = ""
        for column in GUIDE_COLUMNS:
            if column not in row.index or pd.isna(row[column]):
                continue
            candidate = str(row[column]).strip()
            if not candidate or candidate.lower() == "nan":
                continue
            guides = split_guides(candidate)
            sgrna = candidate
            break
        if not guides:
            logger.warning("%s: no guide in table, skipped", name)
            continue

        try:
            sgrna_positions_in_amplicon(guides, amplicon)
        except ValueError as err:
            raise ValueError(f"{name}: {err}") from err

        sample_dir = batch_results_dir / name
        out_stat = sample_dir / "ACtN_stat.xlsx"
        if not force and _is_up_to_date(out_stat, sample_dir):
            logger.info("%s: ACtN_stat.xlsx is up to date, skipped", name)
            continue
        params_list.append((sample_dir, sgrna, amplicon, out_stat))

    if not params_list:
        return 0

    if threads > 1:
        with Pool(threads) as pool:
            pool.map(_run_one, params_list)
    else:
        for params in params_list:
            _run_one(params)

    return len(params_list)