"""Per-scope summaries for a change that moves money between scopes."""

from uuid import UUID

from moneta_contracts.api import Attestation, ScopeAttestation, attestations_match


def moved(before: list[tuple[UUID, int]], after: list[tuple[UUID, int]]) -> bool:
    """Whether the money in each scope changed.

    Returns:
        True when a scope total differs.
    """
    return _summed(before) != _summed(after)


def accept(
    sent: Attestation | None,
    lines: list[list[tuple[UUID, int]]],
    totals: list[int],
) -> str | None:
    """Require the attestation to match the resulting scopes.

    Returns:
        `attestation_mismatch`, or None.
    """
    if sent is not None and attestations_match(sent, summarize(lines, totals)):
        return None
    return "attestation_mismatch"


def summarize(lines: list[list[tuple[UUID, int]]], totals: list[int]) -> Attestation:
    """Build the summary a person has to confirm.

    Returns:
        One row per scope, plus the line count and the signed total.
    """
    buckets: dict[UUID, list[int]] = {}
    signed = 0
    for parts, total in zip(lines, totals, strict=True):
        signed += total
        _add(parts, buckets)
    by_scope = [
        ScopeAttestation(scope_id=scope, count=found[0], total_minor=found[1])
        for scope, found in buckets.items()
    ]
    return Attestation(by_scope=by_scope, total_count=len(lines), total_minor=signed)


def _add(parts: list[tuple[UUID, int]], buckets: dict[UUID, list[int]]) -> None:
    """Add one line. A line counts once in each scope it touches."""
    seen: set[UUID] = set()
    for scope, amount in parts:
        bucket = buckets.setdefault(scope, [0, 0])
        bucket[1] += amount
        if scope not in seen:
            bucket[0] += 1
            seen.add(scope)


def _summed(parts: list[tuple[UUID, int]]) -> tuple[tuple[UUID, int], ...]:
    """Collapse parts to one total per scope.

    Returns:
        The sorted scope totals.
    """
    totals: dict[UUID, int] = {}
    for scope, amount in parts:
        totals[scope] = totals.get(scope, 0) + amount
    return tuple(sorted(totals.items()))
