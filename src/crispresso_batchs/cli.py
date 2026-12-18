"""Command line interface for crispressobatchs."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Optional, Sequence

from ._version import __version__
from .baseconvert import run_baseconvert_batch
from .doctor import crispresso_batch_version, print_report, run_checks
from .pools import run_pools_workflow
from .types import CrispressoRunOptions, FastqMode
from .utils import platform_label
from .workflows import run_batch_workflow

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_TARGET_FAILURES = 1
EXIT_USAGE = 2

EPILOG = """\
examples:
  # 96-well plate run (most common)
  crispressobatchs pools --batch-arrays inputs/batch_arrays.txt \\
      --batch-amp inputs/batch_amp.xlsx --out-dir results --threads 16

  # cloned amplicons, single-end reads
  crispressobatchs batch --mode single --fq-dir rawdata \\
      --batch-amp batch_amp.xlsx --out-dir results

  # ACtN statistics from a finished run
  crispressobatchs baseconvert --batch-amp batch_amp.xlsx --batch-results-dir results

  # check the environment, then print commands without running them
  crispressobatchs doctor
  crispressobatchs batch --dry-run --mode paired --fq-dir rawdata \\
      --batch-amp batch_amp.xlsx --out-dir results
"""


def _add_common_run_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--min-aln-score",
        type=int,
        default=60,
        help="CRISPResso2 --default_min_aln_score (default: 60)",
    )
    parser.add_argument(
        "--window-center",
        type=int,
        default=-10,
        help="quantification window center, bp from the cut site (default: -10)",
    )
    parser.add_argument(
        "--window-size",
        type=int,
        default=20,
        help="quantification window size in bp (default: 20)",
    )
    parser.add_argument(
        "--min-paired-end-reads-overlap",
        type=int,
        default=10,
        help="minimum R1/R2 overlap for paired-end merging (default: 10)",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=12,
        help="threads passed to CRISPRessoBatch (default: 12)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="targets processed concurrently; each still uses --threads (default: 1)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-run targets whose previous run already completed",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the CRISPRessoBatch commands without running them",
    )
    parser.add_argument(
        "--exclude-bp-from-left",
        type=int,
        default=None,
        help="bp excluded on the left (default: 0 with a guide, 10 without)",
    )
    parser.add_argument(
        "--exclude-bp-from-right",
        type=int,
        default=None,
        help="bp excluded on the right (default: 0 with a guide, 10 without)",
    )
    runtime = parser.add_mutually_exclusive_group()
    runtime.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    runtime.add_argument("-q", "--quiet", action="store_true", help="warnings only")


def _options_from_args(args: argparse.Namespace) -> CrispressoRunOptions:
    return CrispressoRunOptions(
        min_aln_score=args.min_aln_score,
        window_center=args.window_center,
        window_size=args.window_size,
        min_paired_end_reads_overlap=args.min_paired_end_reads_overlap,
        threads=args.threads,
        skip_existing=not args.force,
        exclude_bp_from_left=args.exclude_bp_from_left,
        exclude_bp_from_right=args.exclude_bp_from_right,
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser (also used by the tests)."""
    parser = argparse.ArgumentParser(
        prog="crispressobatchs",
        description="Curated CRISPResso2 batch workflows: batch, pools, baseconvert.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EPILOG,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    batch_parser = subparsers.add_parser(
        "batch",
        help="run CRISPRessoBatch from an amplicon table",
        description="Run CRISPRessoBatch for every target, one subdirectory each.",
    )
    batch_parser.add_argument(
        "--fq-dir",
        required=True,
        help="directory holding one subdirectory per target name",
    )
    batch_parser.add_argument(
        "--batch-amp",
        required=True,
        help=(
            "amplicon table (xlsx/xls/csv/tsv). Required columns: name, amplicon_seq. "
            "Optional: sgRNA (or guide_seq), quantification_window_coordinates, "
            "window_start/window_end. Several guides in one sgRNA cell are allowed."
        ),
    )
    batch_parser.add_argument("--out-dir", required=True, help="output directory")
    batch_parser.add_argument(
        "--mode",
        choices=[mode.value for mode in FastqMode],
        default=FastqMode.PAIRED.value,
        help="FASTQ layout (default: paired)",
    )
    batch_parser.add_argument(
        "--copy-fastq",
        action="store_true",
        help="copy FASTQ into the working directory instead of symlinking",
    )
    batch_parser.add_argument(
        "--use-original-paths",
        action="store_true",
        help="reference original FASTQ paths and stage nothing",
    )
    _add_common_run_args(batch_parser)

    pools_parser = subparsers.add_parser(
        "pools",
        help="stage 96-well plate reads per target, then run batch",
        description="Arrange plate FASTQ by batch_arrays, then run the batch workflow.",
    )
    pools_parser.add_argument("--batch-arrays", required=True, help="plate mapping file")
    pools_parser.add_argument("--batch-amp", required=True, help="amplicon table")
    pools_parser.add_argument("--out-dir", required=True, help="output directory")
    pools_parser.add_argument(
        "--symlink-fastq",
        action="store_true",
        help="symlink instead of copy when staging reads",
    )
    _add_common_run_args(pools_parser)

    baseconvert_parser = subparsers.add_parser(
        "baseconvert",
        help="ACtN statistics from Alleles_frequency_table.zip",
        description="Cut allele tables to guide windows and sum substitution classes.",
    )
    baseconvert_parser.add_argument(
        "--batch-amp",
        required=True,
        help="amplicon table with name/amplicon_seq and sgRNA (or guide_seq)",
    )
    baseconvert_parser.add_argument(
        "--batch-results-dir",
        required=True,
        help="directory holding the per-target result directories",
    )
    baseconvert_parser.add_argument("--threads", type=int, default=12, help="worker count")
    baseconvert_parser.add_argument(
        "--force",
        action="store_true",
        help="recompute even when ACtN_stat.xlsx is already current",
    )
    runtime = baseconvert_parser.add_mutually_exclusive_group()
    runtime.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    runtime.add_argument("-q", "--quiet", action="store_true", help="warnings only")

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="check the environment (CRISPResso2, dependencies, output directory)",
    )
    doctor_parser.add_argument(
        "--out-dir",
        default=None,
        help="directory to test for writability (default: current directory)",
    )

    subparsers.add_parser("version", help="print version and runtime details")

    return parser


def _setup_logging(args: argparse.Namespace) -> None:
    """Configure console logging from ``-v`` / ``-q``."""
    if getattr(args, "verbose", False):
        level = logging.DEBUG
    elif getattr(args, "quiet", False):
        level = logging.WARNING
    else:
        level = logging.INFO

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("matplotlib").setLevel(logging.WARNING)


def _validate_numbers(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject nonsensical worker counts before any work starts."""
    if hasattr(args, "threads") and args.threads < 1:
        parser.error("--threads must be >= 1")
    if hasattr(args, "jobs") and args.jobs < 1:
        parser.error("--jobs must be >= 1")


def _log_outcome(succeeded: list, failed: list, dry_run: bool) -> None:
    if dry_run:
        logger.info("Dry run finished: nothing was executed or written")
        return
    logger.info("Succeeded: %d, Failed: %d", len(succeeded), len(failed))
    if failed:
        logger.error("Failed targets: %s", ", ".join(failed))


def _dispatch(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    """Run the requested subcommand and return its exit code."""
    if args.command == "version":
        executable, version_text = crispresso_batch_version()
        print(f"crispressobatchs {__version__}")
        print(f"platform: {platform_label()}")
        if executable and version_text:
            print(f"CRISPRessoBatch {version_text}: {executable}")
        elif executable:
            print(f"CRISPRessoBatch: {executable} (version unknown)")
        else:
            print("CRISPRessoBatch: not found on PATH")
        return EXIT_OK

    if args.command == "doctor":
        return print_report(run_checks(args.out_dir))

    if args.command == "batch":
        options = _options_from_args(args)
        succeeded, failed = run_batch_workflow(
            fq_dir=args.fq_dir,
            batch_amp=args.batch_amp,
            out_dir=args.out_dir,
            mode=FastqMode(args.mode),
            options=options,
            copy_fastq=args.copy_fastq,
            use_original_paths=args.use_original_paths,
            jobs=args.jobs,
            dry_run=args.dry_run,
            workflow="batch",
            argv=sys.argv[1:],
        )
        _log_outcome(succeeded, failed, args.dry_run)
        return EXIT_OK if not failed else EXIT_TARGET_FAILURES

    if args.command == "pools":
        options = _options_from_args(args)
        succeeded, failed = run_pools_workflow(
            batch_arrays=args.batch_arrays,
            batch_amp=args.batch_amp,
            out_dir=args.out_dir,
            options=options,
            copy_fastq=not args.symlink_fastq,
            jobs=args.jobs,
            dry_run=args.dry_run,
            argv=sys.argv[1:],
        )
        _log_outcome(succeeded, failed, args.dry_run)
        return EXIT_OK if not failed else EXIT_TARGET_FAILURES

    if args.command == "baseconvert":
        processed = run_baseconvert_batch(
            batch_amp=args.batch_amp,
            batch_results_dir=args.batch_results_dir,
            threads=args.threads,
            force=args.force,
        )
        logger.info("ACtN statistics written for %d target(s)", processed)
        return EXIT_OK

    parser.error(f"unknown command: {args.command}")
    return EXIT_USAGE


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entry point; returns a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args)
    _validate_numbers(parser, args)

    try:
        return _dispatch(args, parser)
    except FileNotFoundError as err:
        logger.error("%s", err)
        return EXIT_USAGE
    except ValueError as err:
        logger.error("%s", err)
        return EXIT_USAGE
    except KeyboardInterrupt:
        logger.error("interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())