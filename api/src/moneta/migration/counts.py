"""Counts printed after a legacy apply."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ApplyCounts:
    """How many lines were registered, staged, skipped, or left unlinked."""

    registered: int
    overlap: int
    skipped: int
    unlinked: int = 0
