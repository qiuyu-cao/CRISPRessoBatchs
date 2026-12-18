"""Shared helpers: naming, guide parsing, platform detection, provenance."""

from __future__ import annotations

import logging
import platform
import re
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

# Characters that break directory names across tooling (shell, Excel exports).
_SANITIZE_PATTERN = re.compile(r"[() （）#]")

# Separators accepted in a guide cell: ASCII/CJK comma, semicolon, enumeration
# comma, whitespace. CRISPResso2 itself splits on ASCII commas only, so every
# accepted separator is normalized to that before being passed on.
_GUIDE_SEPARATOR = re.compile(r"[,;，、\s]+")

# Values that mean "no guide given" rather than a sequence.
_EMPTY_GUIDE_TOKENS = {"", "NA", "NONE", "NAN"}

_RC_MAP = str.maketrans({"A": "T", "C": "G", "G": "C", "T": "A", "N": "N", "-": "-"})


def safe_dir_name(name: str) -> str:
    """Strip characters that are unsafe in directory names.

    Args:
        name: Raw name.

    Returns:
        Name without parentheses (ASCII/CJK), spaces before CJK parentheses, or
        hash signs.
    """
    return _SANITIZE_PATTERN.sub("", name)


def split_guides(sgRNA: str | None) -> list[str]:
    """Split a guide cell into individual sequences.

    Accepts one or several guides separated by comma, semicolon, CJK comma,
    enumeration comma, or whitespace. Empty tokens and duplicates are dropped
    while the original order is preserved.

    Args:
        sgRNA: Raw guide cell.

    Returns:
        Guide sequences; empty when no guide is given.
    """
    if sgRNA is None:
        return []

    text = str(sgRNA).strip()
    if not text:
        return []

    guides: list[str] = []
    seen: set[str] = set()
    for token in _GUIDE_SEPARATOR.split(text):
        token = token.strip()
        if token.upper() in _EMPTY_GUIDE_TOKENS:
            continue
        key = token.upper()
        if key in seen:
            continue
        seen.add(key)
        guides.append(token)

    return guides


def normalize_guide_string(sgRNA: str | None) -> str | None:
    """Return the comma-joined guide string CRISPResso2 expects.

    Args:
        sgRNA: Raw guide cell, possibly holding several guides.

    Returns:
        ``"guide1,guide2"``-style string, or None when no guide is given.
    """
    guides = split_guides(sgRNA)
    return ",".join(guides) if guides else None


def reverse_complement(seq: str) -> str:
    """Return the reverse complement of a DNA sequence.

    Supports A, C, G, T, N, U (treated as T), and '-' (gap). Lowercase input is
    uppercased.

    Args:
        seq: DNA sequence.

    Returns:
        Reverse complement.
    """
    return seq.upper().replace("U", "T").translate(_RC_MAP)[::-1]


def is_wsl() -> bool:
    """True when running inside Windows Subsystem for Linux."""
    if sys.platform != "linux":
        return False
    try:
        return "microsoft" in Path("/proc/version").read_text().lower()
    except OSError:
        return False


def platform_info() -> dict[str, str]:
    """Return a small, JSON-serializable description of the runtime."""
    return {
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "wsl": "yes" if is_wsl() else "no",
    }


def platform_label() -> str:
    """Human-readable platform label, e.g. ``macOS 15.2 (arm64)``."""
    info = platform_info()
    system = info["system"]
    if info["wsl"] == "yes":
        system = f"WSL ({info['release']})"
    elif system == "Darwin":
        system = f"macOS {info['release']}"
    return f"{system} ({info['machine']}), Python {info['python']}"


def git_commit(start: Path | None = None) -> str | None:
    """Return the short git commit of the installed checkout, if any."""
    root = start or Path(__file__).resolve().parents[2]
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def human_duration(seconds: float) -> str:
    """Format a duration as ``1h02m03s`` / ``12m03s`` / ``4.2s``."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, secs = divmod(int(round(seconds)), 60)
    if minutes < 60:
        return f"{minutes}m{secs:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m{secs:02d}s"