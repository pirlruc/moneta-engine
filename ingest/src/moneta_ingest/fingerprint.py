"""Stable row fingerprints. Identical lines in one file get a rising rank."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, replace

from moneta_contracts.statements import ParsedLine
from moneta_ingest.normalize import Alias, classify_type, description_norm, merchant_key


@dataclass(frozen=True)
class NormalizedLine:
    """One source line after normalization. Nothing here is registered."""

    description_norm: str
    txn_type: str
    merchant_key: str
    external_ref: str | None
    fingerprint: bytes
    occurrence: int


def row_fingerprint(account_id: str, line: ParsedLine, norm: str) -> bytes:
    """Hash the fields that identify a source line.

    Returns:
        The SHA-256 digest.
    """
    balance = "" if line.balance_after_minor is None else str(line.balance_after_minor)
    payload = "|".join((
        account_id,
        line.booking_date.isoformat(),
        line.value_date.isoformat(),
        str(line.amount_minor),
        line.currency,
        norm,
        balance,
    ))
    return hashlib.sha256(payload.encode()).digest()


def occurrences(prints: Sequence[bytes]) -> list[int]:
    """Rank each digest by how many identical digests came earlier.

    Returns:
        A 0-based rank for each digest, in the same order.
    """
    seen: dict[bytes, int] = {}
    ranks: list[int] = []
    for item in prints:
        rank = seen.get(item, 0)
        ranks.append(rank)
        seen[item] = rank + 1
    return ranks


def normalize_lines(
    account_id: str,
    lines: Sequence[ParsedLine],
    aliases: Sequence[Alias] | None = None,
) -> list[NormalizedLine]:
    """Normalize a file. The ledger is not written.

    Returns:
        One record per line, in the same order.
    """
    chosen = () if aliases is None else tuple(aliases)
    prepared = [_one(account_id, line, chosen) for line in lines]
    ranks = occurrences([item.fingerprint for item in prepared])
    return [replace(item, occurrence=rank) for item, rank in zip(prepared, ranks, strict=True)]


def _one(account_id: str, line: ParsedLine, aliases: tuple[Alias, ...]) -> NormalizedLine:
    """Normalize one line. The occurrence is filled in later.

    Returns:
        The line with occurrence 0.
    """
    norm = description_norm(line.description)
    kind = classify_type(norm, line.amount_minor)
    key, reference = merchant_key(norm, kind, line.amount_minor, aliases)
    return NormalizedLine(
        description_norm=norm,
        txn_type=kind.value,
        merchant_key=key,
        external_ref=reference if reference is not None else line.external_ref,
        fingerprint=row_fingerprint(account_id, line, norm),
        occurrence=0,
    )
