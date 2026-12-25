"""Deterministic description, type, and merchant normalization."""

import fnmatch
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

import re2

from moneta_contracts.enums import TxnType

_Rule = tuple[str, TxnType, str]
_RULES: tuple[_Rule, ...] = (
    (r"^DEV\.? COMPRA ", TxnType.REFUND, ""),
    (r"^ANUL\.", TxnType.REFUND, ""),
    (r"^COMPRA ", TxnType.PURCHASE, ""),
    (r"^(COBRANCA )?DD[ -]", TxnType.DIRECT_DEBIT, ""),
    (r"^LEV ", TxnType.WITHDRAWAL, ""),
    (r"^TRF\. ATM", TxnType.WITHDRAWAL, ""),
    (r"^TAXA DE CONVERSAO$", TxnType.FX_FEE, ""),
    (r"^IMPOSTO DO SELO SOBRE TAXA DE CONVERSAO$", TxnType.FX_FEE, ""),
    (r"^TAXA PROCESSAMENTO INTERNACIONAL", TxnType.FX_FEE, ""),
    (r"^(TAXA|IMPOSTO|COMISSAO)", TxnType.FEE, ""),
    (r"^PAG\.? IMPOSTOS", TxnType.TAX, ""),
    ("PAG-ESTADO", TxnType.TAX, ""),
    (r"^PAGAM\.SEG\.SOCIAL", TxnType.SOCIAL_SECURITY, ""),
    (r"^PAG\.? ?SERV", TxnType.BILL_PAYMENT, ""),
    (r"^NET-SUB\.FUNDOS", TxnType.INVESTMENT, ""),
    (r"^(TRF IMEDIATA P/|TRF A CREDITO SEPA\+)", TxnType.TRANSFER_OUT, "neg"),
    (r"^(TRANSF IMED DE|TRF SEPA DE|TRF A CREDITO SEPA\+)", TxnType.TRANSFER_IN, "pos"),
)
_CARD = re.compile(r"^\d{6,8}(\.\d{1,3})? ")
_MANDATE = re.compile(r"-\d{6,}$")
_SEPA = re.compile(r" - (.*)$")
_COMPANY_FORMS = frozenset({"SA", "S.A", "SA.", "S.A.", "LDA"})
_SOLE_OWNER = "UNIPESSOAL"
_REGEX_LIMIT = 200
_REGEX_MEMORY = 1 << 20


@dataclass(frozen=True)
class Alias:
    """One caller-supplied merchant alias. The engine does not load these."""

    pattern: str
    is_regex: bool
    canonical: str
    priority: int


def description_norm(text: str) -> str:
    """Fold accents and case, and collapse whitespace.

    Returns:
        The normalized description.
    """
    folded = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(plain.replace("\xa0", " ").upper().split())


def classify_type(norm: str, amount_minor: int) -> TxnType:
    """Return the first matching type. Amount sign breaks the shared transfer prefix.

    Returns:
        The type, or `other` when nothing matches.
    """
    for pattern, kind, sign in _RULES:
        if _sign_ok(sign, amount_minor) and _hits(pattern, norm):
            return kind
    return TxnType.OTHER


def merchant_key(
    norm: str,
    kind: TxnType,
    amount_minor: int,
    aliases: Sequence[Alias] = (),
) -> tuple[str, str | None]:
    """Drop the type prefix and bank tokens, then keep three tokens.

    Returns:
        The key and a SEPA reference taken off the end, when one was present.
    """
    cleaned, reference = _clean(norm, kind, amount_minor)
    return _three(_apply_alias(cleaned, aliases)), reference


def _sign_ok(sign: str, amount_minor: int) -> bool:
    """Return whether this rule's sign constraint matches the amount.

    Returns:
        True when the rule applies to this amount.
    """
    if sign == "neg":
        return amount_minor < 0
    if sign == "pos":
        return amount_minor > 0
    return True


def _hits(pattern: str, text: str) -> re.Match[str] | None:
    """Match a prefix at the start, and any other pattern anywhere.

    Returns:
        The match, or None.
    """
    if pattern.startswith("^"):
        return re.match(pattern, text)
    return re.search(pattern, text)


def _strip_type(norm: str, kind: TxnType, amount_minor: int) -> str:
    """Remove the prefix that classified the line.

    Returns:
        The description without that prefix.
    """
    for pattern, rule_kind, sign in _RULES:
        if rule_kind is not kind or not _sign_ok(sign, amount_minor):
            continue
        found = _hits(pattern, norm)
        if found is not None:
            return (norm[: found.start()] + norm[found.end() :]).strip()
    return norm


def _strip_card(text: str) -> str:
    """Remove one leading card or sequence token.

    Returns:
        The remaining text.
    """
    return _CARD.sub("", text, count=1)


def _sepa(text: str) -> tuple[str, str | None]:
    """Split a trailing SEPA reference off the description.

    Returns:
        The description and the reference, when one was present.
    """
    found = _SEPA.search(text)
    if found is None:
        return text, None
    return text[: found.start()].strip(), found.group(1).strip()


def _mixed(token: str) -> bool:
    """Return whether a token looks like a generated bank reference.

    Returns:
        True for a token of at least six characters that mixes letters and digits.
    """
    return (
        len(token) >= 6
        and any(char.isalpha() for char in token)
        and any(char.isdigit() for char in token)
    )


def _clean(norm: str, kind: TxnType, amount_minor: int) -> tuple[str, str | None]:
    """Apply the merchant cleanup steps before aliases.

    Returns:
        The cleaned text and a SEPA reference.
    """
    text = _strip_card(_strip_type(norm, kind, amount_minor))
    text = _MANDATE.sub("", text).strip()
    text, reference = _sepa(text)
    kept = [token for token in text.split() if not _mixed(token)]
    return " ".join(_without_company(kept)), reference


def _without_company(tokens: list[str]) -> list[str]:
    """Drop the legal form at the end. The first token is a name and always stays.

    Returns:
        The tokens before the legal form.
    """
    owners = (at for at, token in enumerate(tokens) if at and token.startswith(_SOLE_OWNER))
    end = next(owners, len(tokens))
    while end > 1 and tokens[end - 1] in _COMPANY_FORMS:
        end -= 1
    return tokens[:end]


def _apply_alias(text: str, aliases: Sequence[Alias]) -> str:
    """Replace the text with the highest-priority matching alias.

    Returns:
        The canonical text, or the original text when nothing matches.
    """
    for alias in sorted(aliases, key=lambda item: item.priority, reverse=True):
        if _alias_hits(alias, text):
            return alias.canonical.upper()
    return text


def _alias_hits(alias: Alias, text: str) -> bool:
    """Return whether an alias matches the cleaned merchant text.

    Returns:
        True when the glob or the regex matches.
    """
    if alias.is_regex:
        return _regex_hits(alias.pattern, text)
    return fnmatch.fnmatchcase(text, alias.pattern.upper())


def _regex_hits(pattern: str, text: str) -> bool:
    """Search with a short caller regex in RE2, which does not backtrack.

    An unusable pattern does not match.

    Returns:
        True when the pattern finds the text.
    """
    if len(pattern) > _REGEX_LIMIT:
        return False
    try:
        return re2.compile(pattern, _quiet()).search(text) is not None
    except re2.error:
        return False


def _quiet() -> re2.Options:
    """Limit memory and keep the pattern out of the process log.

    Returns:
        The options.
    """
    options = re2.Options()
    options.max_mem = _REGEX_MEMORY
    options.log_errors = False
    return options


def _three(text: str) -> str:
    """Keep the first three tokens.

    Returns:
        Those tokens joined by a space.
    """
    return " ".join(text.split()[:3])
