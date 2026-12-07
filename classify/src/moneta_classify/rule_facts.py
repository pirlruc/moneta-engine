"""Inputs the lint and suggestion functions read. Nothing here is registered."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from moneta_classify.rule_line import RuleLine


@dataclass(frozen=True)
class ObservedLine:
    """One confirmed line and the allocation shape the person kept."""

    line: RuleLine
    structure_key: str


@dataclass(frozen=True)
class LintWindow:
    """The dates a diagnostic uses. The caller chooses the month boundaries."""

    as_of: date
    since_12: date
    since_24: date


@dataclass(frozen=True)
class LintFacts:
    """Counts and archived codes supplied by the caller. The ledger is not opened."""

    window: LintWindow
    created_on: Mapping[str, date]
    hits: Mapping[str, int]
    overridden: Mapping[str, int]
    archived: frozenset[str]


@dataclass(frozen=True)
class LintFinding:
    """One diagnostic. `detail` names other rules or archived codes, never line text."""

    code: str
    rule_id: str
    detail: tuple[str, ...]


@dataclass(frozen=True)
class SuggestFacts:
    """Which merchant and sign pairs the person has dismissed or snoozed."""

    since: date
    as_of: date
    dismissed: frozenset[tuple[str, str]]
    snoozed: Mapping[tuple[str, str], date]


@dataclass(frozen=True)
class Suggestion:
    """A proposal the person may edit and save. Accepting it does not create a rule."""

    merchant_key: str
    sign: str
    structure_key: str
    support: int
    share_bp: int
