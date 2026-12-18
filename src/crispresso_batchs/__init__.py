"""crispressobatchs: curated CRISPResso2 batch workflows.

Public entry points live in :mod:`crispresso_batchs.cli`; the workflow functions
are importable for scripted use.
"""

from ._version import __version__
from .types import BatchAmpRecord, CrispressoRunOptions, FastqMode

__all__ = [
    "__version__",
    "BatchAmpRecord",
    "CrispressoRunOptions",
    "FastqMode",
]