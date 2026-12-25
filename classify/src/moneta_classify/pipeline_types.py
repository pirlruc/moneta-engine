"""What the pipeline proposes. Nothing here is registered."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from moneta_classify.history_types import PastLine
from moneta_classify.link_model import LinkLine, ParentPart, StatementView
from moneta_classify.model import MemoryModel
from moneta_classify.rule_eval import CompiledRuleset, RuleTrace
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import ConfidenceBand, LinkType
from moneta_contracts.templates import TemplatePart


@dataclass(frozen=True)
class PipelineLine:
    """One staged line and the account facts the later steps need."""

    link: LinkLine
    sign: str
    account_kind: str
    default_scope: str


@dataclass(frozen=True)
class LinkContext:
    """Facts the linkers read. They do not write a row.

    `parent_parts` holds the parts of registered candidates, and of batch lines whose parts
    a person already chose. Those win over the proposal of the batch. `candidates` are
    registered purchases. They can only be parents and are never scored.
    """

    statements: tuple[StatementView, ...]
    settlement_merchants: frozenset[str]
    parent_parts: Mapping[str, Sequence[ParentPart]]
    candidates: tuple[LinkLine, ...] = ()


@dataclass(frozen=True)
class PipelineInput:
    """A batch and the decisions the caller already prepared."""

    lines: tuple[PipelineLine, ...]
    rules: CompiledRuleset
    past: tuple[PastLine, ...]
    model: MemoryModel | None
    templates: Mapping[str, Sequence[TemplatePart]]
    links: LinkContext
    threshold: Decimal


@dataclass(frozen=True)
class RuleExplain:
    """The rule step, present when an explanation was requested."""

    rule_id: str | None
    version: int | None
    tag_rules: tuple[str, ...]
    tags: tuple[str, ...]
    trace: tuple[RuleTrace, ...] | None
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class HistoryExplain:
    """How many confirmed lines voted, and the winning share."""

    count: int
    share: Decimal


@dataclass(frozen=True)
class ModelExplain:
    """The leading classes of each head."""

    scopes: tuple[tuple[str, Decimal], ...]
    labels: tuple[tuple[str, Decimal], ...]


@dataclass(frozen=True)
class Explanation:
    """Why a proposal looks the way it does. It does not confirm the line."""

    step: str
    band: ConfidenceBand
    default_scope: bool
    linker: str | None = None
    rule: RuleExplain | None = None
    history: HistoryExplain | None = None
    model: ModelExplain | None = None


@dataclass(frozen=True)
class LinkRef:
    """The other end of a link: a parent line or a statement. Nothing is written."""

    link_type: LinkType
    parent_id: str | None = None
    statement_id: str | None = None


@dataclass(frozen=True)
class PipelineProposal:
    """The allocations a person would be asked to confirm."""

    line_id: str
    source: str
    parts: tuple[AllocationDraft, ...]
    scope_confidence: Decimal
    label_confidence: Decimal
    explanation: Explanation | None
    link: LinkRef | None = None
