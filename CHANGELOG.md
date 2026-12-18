# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [2.1.0] - 2026-12-18

First public release of the curated v2 project (GitHub-ready).

### Added

- `crispressobatchs --version` / `crispressobatchs version`: package version,
  Python, platform and the CRISPRessoBatch version found on `PATH`.
- `crispressobatchs doctor`: preflight for Python, pandas/openpyxl,
  CRISPRessoBatch, output-directory writability and the Matplotlib cache,
  each failure carrying a fix hint.
- Version management: `src/crispresso_batchs/_version.py` is the single source
  of truth, `pyproject.toml` reads it at build time, and every run writes
  `crispressobatchs_run.json` (version, git commit, argv, options, per-target
  status) plus `summary.tsv` into the output directory.
- `--jobs N`: run several targets concurrently (each target keeps `--threads`).
- `--dry-run`: print the exact CRISPRessoBatch commands without running them.
- `--force` on `baseconvert`, plus automatic skip when `ACtN_stat.xlsx` is newer
  than its allele tables.
- Fail-fast checks: an empty FASTQ staging directory, a target directory that
  does not exist, or a guide missing from its amplicon is reported by name
  instead of failing later inside CRISPResso2.
- Plate-table headers accept both `1..12` and Excel-style `A1..F12`.
- `tests/` (stdlib `unittest`, no extra dependency), `examples/make_demo_data.py`
  for a self-contained end-to-end demo, and a GitHub Actions matrix.
- README rewritten with a standard structure (features, requirements,
  installation, quick start, usage, inputs, outputs, troubleshooting,
  development); the legacy-script mapping table was dropped.

### Fixed

- Skip-existing now works: CRISPResso2's `CRISPRessoBatch_status.json` is not
  always valid JSON (its completion message contains ASCII art with `\_`
  escapes), which made `json.load` fail and every target re-run. The percentage
  is now read leniently, with the JSON parse as fallback.
- `doctor` treats the Matplotlib cache as advisory (`WARN`, never a failure):
  a read-only home only slows CRISPResso2 down, it does not break a run.
- `doctor` / `version` read the CRISPResso2 version from stdout only, so
  Matplotlib cache warnings on stderr no longer hide it.

### Changed

- Output logs are named: `CRISPRessoBatch.command.txt` (exact command) and
  `CRISPRessoBatch.stdout.log` (subprocess output) inside each target directory.
- Report conversion steps are isolated: a failing conversion warns instead of
  aborting after a successful alignment.
- Symlink staging falls back to copy on filesystems that refuse symlinks, and
  WSL copies by default.

### Removed

- `plotting.py` and the Matplotlib dependency; the heatmap figures are gone.
- `--plot-window-size`: it only affected figures, which are no longer produced.
- CRISPResso2 plot generation is disabled with `--suppress_plots
  --suppress_batch_summary_plots`, so a run writes no PNG/PDF at all.
- The legacy single-file scripts (`CRISPRessoBatchs*.py`, `CRISPRessoPools.py`,
  `BaseConvert_stat.py`) are not part of this repository; they are kept in the
  `_bak` directory next to the project.

## [2.0.0] - 2026-12-14

Modular v2 framework (`src/crispresso_batchs`) with a unified CLI covering the
former `CRISPRessoBatchs*.py`, `CRISPRessoPools.py` and `BaseConvert_stat.py`
scripts, including multi-guide amplicons (one quantification window per guide).