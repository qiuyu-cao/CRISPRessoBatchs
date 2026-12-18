"""Environment preflight checks behind ``crispressobatchs doctor``.

A failed check must explain itself: every result carries a one-line hint with the
command or setting that fixes it.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from ._version import __version__
from .utils import platform_label

logger = logging.getLogger(__name__)

MIN_PYTHON = (3, 9)
MIN_CRISPRESSO2 = (2, 3, 0)

_VERSION_RE = re.compile(r"(\d+\.\d+(?:\.\d+)?)")


@dataclass
class Check:
    """One preflight check.

    ``required`` checks gate the run; advisory checks (for example the Matplotlib
    cache, which only costs speed) are reported as WARN and never fail a run.
    """

    name: str
    ok: bool
    detail: str
    hint: str = ""
    required: bool = True


def crispresso_batch_version() -> Tuple[Optional[str], Optional[str]]:
    """Return ``(path, version)`` of the CRISPRessoBatch executable.

    CRISPResso2 prints Matplotlib cache warnings on stderr, so only stdout is
    parsed; a missing executable yields ``(None, None)``.
    """
    executable = shutil.which("CRISPRessoBatch")
    if executable is None:
        return None, None

    try:
        completed = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return executable, None

    match = _VERSION_RE.search(completed.stdout or "")
    return executable, match.group(1) if match else None


def _version_tuple(text: str) -> Tuple[int, ...]:
    """Parse ``2.3.3`` into a comparable tuple."""
    return tuple(int(part) for part in text.split("."))


def _matplotlib_cache_writable() -> Tuple[bool, str]:
    """Check that the Matplotlib cache directory can be written.

    CRISPResso2 imports Matplotlib even when plots are suppressed; a read-only
    home (containers, some mounted homes) makes every subprocess rebuild the font
    cache, which is slow and noisy.
    """
    configured = os.environ.get("MPLCONFIGDIR")
    cache_dir = Path(configured).expanduser() if configured else Path.home() / ".matplotlib"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        probe = cache_dir / ".crispressobatchs_write_test"
        probe.write_text("ok")
        probe.unlink()
    except OSError as err:
        return False, f"{cache_dir} not writable ({err.strerror or err})"
    return True, str(cache_dir)


def run_checks(out_dir: Optional[str | Path] = None) -> List[Check]:
    """Collect every preflight check.

    Args:
        out_dir: Output directory to test for writability (default: cwd).

    Returns:
        Checks in reporting order.
    """
    checks: List[Check] = []

    version = sys.version_info
    python_ok = version >= MIN_PYTHON
    checks.append(
        Check(
            "Python",
            python_ok,
            f"{version.major}.{version.minor}.{version.micro} ({sys.executable})",
            "" if python_ok else f"install Python >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]}",
        )
    )

    for package in ("pandas", "openpyxl"):
        try:
            module = __import__(package)
            checks.append(Check(package, True, getattr(module, "__version__", "unknown")))
        except ImportError:
            checks.append(
                Check(
                    package,
                    False,
                    "not installed",
                    "pip install -e . (installs runtime dependencies)",
                )
            )

    executable, version_text = crispresso_batch_version()
    if executable is None:
        checks.append(
            Check(
                "CRISPRessoBatch",
                False,
                "not on PATH",
                "conda activate crispresso2_env (see README install section) or add CRISPResso2 to PATH",
            )
        )
    elif version_text is None:
        checks.append(
            Check(
                "CRISPRessoBatch",
                False,
                f"{executable} (version not reported)",
                "run 'CRISPRessoBatch --version' manually to inspect the error",
            )
        )
    else:
        old = _version_tuple(version_text) < MIN_CRISPRESSO2
        checks.append(
            Check(
                "CRISPRessoBatch",
                not old,
                f"{version_text} ({executable})",
                "upgrade: conda install -c bioconda crispresso2=2.3.3",
            )
        )

    target_dir = Path(out_dir).expanduser() if out_dir else Path.cwd()
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        probe = target_dir / ".crispressobatchs_write_test"
        probe.write_text("ok")
        probe.unlink()
        checks.append(Check("Output directory", True, str(target_dir)))
    except OSError as err:
        checks.append(
            Check(
                "Output directory",
                False,
                f"{target_dir} not writable ({err.strerror or err})",
                "choose a different --out-dir",
            )
        )

    cache_ok, cache_detail = _matplotlib_cache_writable()
    checks.append(
        Check(
            "Matplotlib cache",
            cache_ok,
            cache_detail,
            "" if cache_ok else "export MPLCONFIGDIR=$HOME/.cache/matplotlib",
            required=False,
        )
    )

    return checks


def format_report(checks: List[Check]) -> str:
    """Render checks as an aligned text report."""
    width = max(len(check.name) for check in checks) if checks else 0
    lines = [f"crispressobatchs {__version__} on {platform_label()}", ""]
    for check in checks:
        if check.ok:
            status = "OK  "
        else:
            status = "FAIL" if check.required else "WARN"
        lines.append(f"[{status}] {check.name:<{width}}  {check.detail}")
        if not check.ok and check.hint:
            lines.append(f"       {' ' * width}  -> {check.hint}")

    failures = [check for check in checks if not check.ok and check.required]
    warnings = [check for check in checks if not check.ok and not check.required]
    lines.append("")
    if failures:
        lines.append(f"{len(failures)} check(s) failed.")
    elif warnings:
        lines.append(f"All required checks passed ({len(warnings)} warning(s)).")
    else:
        lines.append("All checks passed.")
    return "\n".join(lines)


def print_report(checks: List[Check]) -> int:
    """Print the report and return a process exit code (0 ok, 2 failed)."""
    print(format_report(checks))
    return 0 if all(check.ok or not check.required for check in checks) else 2