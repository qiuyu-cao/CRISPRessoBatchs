"""Prepare FASTQ files and the per-target CRISPRessoBatch settings file.

The three input modes differ only in how the ``name/r1/r2`` settings file is
built; everything downstream is shared. Pairing rules and sample naming are kept
byte-compatible with the legacy scripts so old and new results stay comparable.
"""

from __future__ import annotations

import errno
import logging
import shutil
from pathlib import Path
from typing import Callable, Iterable, Tuple

from .types import FastqMode
from .utils import is_wsl, safe_dir_name

logger = logging.getLogger(__name__)

# Extensions stripped when turning a FASTQ file name into a sample name.
FASTQ_SUFFIXES = (".fastq.gz", ".fq.gz", ".fastq", ".fq")

# Patterns used to discover reads.  R1 files drive paired/concat discovery.
PAIRED_GLOBS = ("*R1.fq.gz", "*R1.fastq.gz", "*_R1_001.fastq.gz")
SINGLE_GLOBS = ("*.fastq", "*.fq", "*.fastq.gz", "*.fq.gz")


def sanitize_rel_path(path_like: str) -> str:
    """Sanitize the path components of a relative path."""
    return safe_dir_name(path_like)


def strip_fastq_suffix(file_name: str) -> str:
    """Remove the FASTQ extension from a file name.

    Args:
        file_name: File name with or without a FASTQ extension.

    Returns:
        File name without the extension; falls back to stripping the last suffix.
    """
    for suffix in FASTQ_SUFFIXES:
        if file_name.endswith(suffix):
            return file_name[: -len(suffix)]
    return Path(file_name).stem


def _strip_paired_read_suffix(name: str) -> str:
    """Drop the paired-end read token at the end of a sample name.

    Only matches tokens with an explicit separator (``.``, ``_``, ``-``) or the
    ``_001`` Illumina tail, so ``Sample_AR1`` is not mangled into ``Sample_A``.
    """
    read_suffixes = (
        ".R1_001",
        "_R1_001",
        "-R1_001",
        "R1_001",
        ".R1",
        "_R1",
        "-R1",
    )

    upper_name = name.upper()
    for suffix in read_suffixes:
        if upper_name.endswith(suffix.upper()):
            trimmed = name[: -len(suffix)]
            if trimmed:
                return trimmed
    return name


def _paired_sample_name_from_r1(rel_r1: str) -> str:
    """Build the sample name recorded in ``batch.txt`` from an R1 relative path."""
    sample_base = strip_fastq_suffix(rel_r1)
    sample_path = Path(sample_base)
    sample_leaf = _strip_paired_read_suffix(sample_path.name)
    return str(sample_path.with_name(sample_leaf)).replace("/", "-")


def iter_unique_files(base_dir: Path, patterns: Iterable[str]) -> Iterable[Path]:
    """Yield files matching any pattern once, sorted by path later by callers."""
    seen = set()
    for pattern in patterns:
        for file_path in base_dir.rglob(pattern):
            if file_path.is_file() and file_path not in seen:
                seen.add(file_path)
                yield file_path


def find_r2_for_r1(r1_file: Path) -> Path | None:
    """Return the R2 mate of an R1 file, or None when it is missing."""
    name = r1_file.name
    replacement_pairs = [
        ("R1.fastq.gz", "R2.fastq.gz"),
        ("R1.fq.gz", "R2.fq.gz"),
        ("R1.fastq", "R2.fastq"),
        ("R1.fq", "R2.fq"),
        ("_R1_001.fastq.gz", "_R2_001.fastq.gz"),
        ("_R1.fastq.gz", "_R2.fastq.gz"),
    ]

    for old, new in replacement_pairs:
        if old in name:
            candidate = r1_file.with_name(name.replace(old, new))
            if candidate.exists():
                return candidate

    if "R1" in name:
        candidate = r1_file.with_name(name.replace("R1", "R2", 1))
        if candidate.exists():
            return candidate

    return None


def materialize(src: Path, dst: Path, copy_files: bool = False) -> None:
    """Make ``dst`` refer to ``src`` by symlink, falling back to a copy.

    Some filesystems refuse symlinks (WSL drvfs mounts, SMB shares, FAT). In that
    case the file is copied instead of failing the whole run.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        return

    if copy_files:
        shutil.copyfile(src, dst)
        return

    try:
        dst.symlink_to(src)
    except OSError as err:
        if err.errno in (errno.EPERM, errno.EACCES, errno.EOPNOTSUPP, errno.ENOSYS):
            logger.debug("symlink unsupported for %s, copying instead", dst)
            shutil.copyfile(src, dst)
        else:
            raise


def _prepare_link_dir(to_dir: Path) -> Path:
    link_dir = to_dir / "rawdata"
    link_dir.mkdir(parents=True, exist_ok=True)
    return link_dir


def create_batch_for_paired(
    from_dir: str | Path,
    to_dir: str | Path,
    copy_files: bool = False,
    use_original_paths: bool = False,
) -> Tuple[Path, Path]:
    """Write a paired-end ``batch.txt`` (``name/r1/r2``).

    Args:
        from_dir: Directory tree holding the FASTQ files.
        to_dir: Per-target working directory.
        copy_files: Copy instead of symlink.
        use_original_paths: Reference the original files, staging nothing.

    Returns:
        ``(batch_file, link_dir)``.
    """
    from_dir = Path(from_dir).absolute()
    to_dir = Path(to_dir).absolute()
    link_dir = _prepare_link_dir(to_dir)

    r1_files = sorted(iter_unique_files(from_dir, PAIRED_GLOBS))

    batch_file = to_dir / "batch.txt"
    with open(batch_file, "w") as out:
        out.write("name\tr1\tr2\n")
        for r1_file in r1_files:
            r2_file = find_r2_for_r1(r1_file)
            if r2_file is None:
                logger.warning("no R2 mate for %s, skipping", r1_file.name)
                continue

            if use_original_paths:
                sample_name = _paired_sample_name_from_r1(
                    sanitize_rel_path(str(r1_file.relative_to(from_dir)))
                )
                out.write(f"{sample_name}\t{r1_file}\t{r2_file}\n")
                continue

            rel_r1 = sanitize_rel_path(str(r1_file.relative_to(from_dir)))
            rel_r2 = sanitize_rel_path(str(r2_file.relative_to(from_dir)))
            r1_link = link_dir / rel_r1
            r2_link = link_dir / rel_r2

            materialize(r1_file, r1_link, copy_files=copy_files)
            materialize(r2_file, r2_link, copy_files=copy_files)

            sample_name = _paired_sample_name_from_r1(rel_r1)
            out.write(f"{sample_name}\t{r1_link.relative_to(to_dir)}\t{r2_link.relative_to(to_dir)}\n")

    return batch_file, link_dir


def create_batch_for_single(
    from_dir: str | Path,
    to_dir: str | Path,
    copy_files: bool = False,
    use_original_paths: bool = False,
) -> Tuple[Path, Path]:
    """Write a single-end ``batch.txt`` (``name/fastq_r1``)."""
    from_dir = Path(from_dir).absolute()
    to_dir = Path(to_dir).absolute()
    link_dir = _prepare_link_dir(to_dir)

    fastq_files = sorted(iter_unique_files(from_dir, SINGLE_GLOBS))

    batch_file = to_dir / "batch.txt"
    with open(batch_file, "w") as out:
        out.write("name\tfastq_r1\n")
        for fastq_file in fastq_files:
            rel_path = sanitize_rel_path(str(fastq_file.relative_to(from_dir)))

            if use_original_paths:
                sample_name = strip_fastq_suffix(rel_path).replace("/", "-")
                out.write(f"{sample_name}\t{fastq_file}\n")
                continue

            link_path = link_dir / rel_path
            materialize(fastq_file, link_path, copy_files=copy_files)

            sample_name = strip_fastq_suffix(rel_path).replace("/", "-")
            out.write(f"{sample_name}\t{link_path.relative_to(to_dir)}\n")

    return batch_file, link_dir


def _merged_name_from_r1(r1_name: str) -> str:
    """Name the concatenated R1+R2 file after its R1 file."""
    replacement_pairs = [
        ("R1.fastq.gz", "fastq.gz"),
        ("R1.fq.gz", "fq.gz"),
        ("R1.fastq", "fastq"),
        ("R1.fq", "fq"),
    ]
    for old, new in replacement_pairs:
        if old in r1_name:
            return r1_name.replace(old, new)
    if "R1" in r1_name:
        return r1_name.replace("R1", "merged", 1)
    return f"{Path(r1_name).stem}.merged.fq"


def concatenate_fastq(r1_file: Path, r2_file: Path, merged_file: Path) -> None:
    """Concatenate R1 and R2 into one file, skipping work already done."""
    merged_file.parent.mkdir(parents=True, exist_ok=True)
    if merged_file.exists():
        return

    with open(merged_file, "wb") as out:
        with open(r1_file, "rb") as f1:
            shutil.copyfileobj(f1, out)
        with open(r2_file, "rb") as f2:
            shutil.copyfileobj(f2, out)


def create_batch_for_concat(from_dir: str | Path, to_dir: str | Path) -> Tuple[Path, Path]:
    """Merge each R1/R2 pair into one FASTQ and write a single-end ``batch.txt``."""
    from_dir = Path(from_dir).absolute()
    to_dir = Path(to_dir).absolute()
    link_dir = _prepare_link_dir(to_dir)

    r1_files = sorted(iter_unique_files(from_dir, PAIRED_GLOBS))

    batch_file = to_dir / "batch.txt"
    with open(batch_file, "w") as out:
        out.write("name\tfastq_r1\n")
        for r1_file in r1_files:
            r2_file = find_r2_for_r1(r1_file)
            if r2_file is None:
                logger.warning("no R2 mate for %s, skipping", r1_file.name)
                continue

            rel_r1 = Path(sanitize_rel_path(str(r1_file.relative_to(from_dir))))
            merged_rel = rel_r1.parent / _merged_name_from_r1(rel_r1.name)
            merged_path = link_dir / merged_rel
            concatenate_fastq(r1_file, r2_file, merged_path)

            sample_name = strip_fastq_suffix(str(merged_rel)).replace("/", "-")
            out.write(f"{sample_name}\t{merged_path.relative_to(to_dir)}\n")

    return batch_file, link_dir


def build_batch_file(
    from_dir: str | Path,
    to_dir: str | Path,
    mode: FastqMode,
    copy_files: bool = False,
    use_original_paths: bool = False,
) -> Tuple[Path, Path]:
    """Build the settings file for the requested input mode.

    On WSL the default switches to copying: symlinks into ``/mnt/*`` are refused
    by drvfs on many setups, and a silent fallback per file is slower and harder
    to debug than deciding once. ``--copy-fastq`` is therefore implicit there.

    Args:
        from_dir: Directory holding the FASTQ files.
        to_dir: Per-target working directory.
        mode: Input mode (paired / single / concat).
        copy_files: Copy FASTQ instead of symlinking.
        use_original_paths: Reference original paths, staging nothing.

    Returns:
        ``(batch_file, staged_dir)``.
    """
    if is_wsl() and not copy_files and not use_original_paths:
        logger.info("WSL detected: staging FASTQ by copy (symlinks into /mnt are unreliable)")
        copy_files = True

    dispatch: dict[FastqMode, Callable[..., Tuple[Path, Path]]] = {
        FastqMode.PAIRED: create_batch_for_paired,
        FastqMode.SINGLE: create_batch_for_single,
        FastqMode.CONCAT: create_batch_for_concat,
    }

    builder = dispatch[mode]
    if mode is FastqMode.CONCAT:
        return builder(from_dir, to_dir)
    return builder(
        from_dir,
        to_dir,
        copy_files=copy_files,
        use_original_paths=use_original_paths,
    )