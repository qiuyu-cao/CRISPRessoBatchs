"""Core data structures shared by all workflows."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from .utils import split_guides


class FastqMode(str, Enum):
    """How FASTQ files are prepared before CRISPRessoBatch runs."""

    PAIRED = "paired"
    SINGLE = "single"
    CONCAT = "concat"


@dataclass(frozen=True)
class BatchAmpRecord:
    """One target row of the amplicon table.

    Attributes:
        name: Target name, also used as the per-target result directory name.
        amplicon_seq: Amplicon sequence of the target.
        sgRNA: One or several guide sequences. Several guides are written in one
            cell separated by comma / semicolon / CJK comma / whitespace and are
            passed to CRISPResso2 as a single comma-joined ``--guide_seq`` value,
            which gives each guide its own quantification window.
        quantification_window_coordinates: Amplicon-level window (``"10-30"``).
            It overrides the per-guide windows, so multi-guide rows normally
            leave it empty.
    """

    name: str
    amplicon_seq: str
    sgRNA: Optional[str] = None
    quantification_window_coordinates: Optional[str] = None

    @property
    def guides(self) -> tuple[str, ...]:
        """Individual guide sequences parsed from ``sgRNA``."""
        return tuple(split_guides(self.sgRNA))

    @property
    def is_multi_guide(self) -> bool:
        """True when this target carries more than one guide."""
        return len(self.guides) > 1


@dataclass(frozen=True)
class CrispressoRunOptions:
    """Runtime parameters shared by the workflows."""

    min_aln_score: int = 60
    window_center: int = -10
    window_size: int = 20
    min_paired_end_reads_overlap: int = 10
    threads: int = 12
    skip_existing: bool = True
    exclude_bp_from_left: Optional[int] = None
    exclude_bp_from_right: Optional[int] = None