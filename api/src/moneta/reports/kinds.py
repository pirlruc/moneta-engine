"""Legacy category names the monthly columns understand."""

from dataclasses import dataclass

from moneta_contracts.fold import fold_label


@dataclass(frozen=True)
class Kind:
    """How one legacy category name enters a report."""

    code: str
    kind: str
    budget: str
    legacy: bool


_COLUMNS: dict[str, Kind] = {
    "Despesas Casa": Kind("casa", "expense", "fixed", True),
    "Despesas Carro": Kind("carro", "expense", "fixed", True),
    "Despesas Transportes": Kind("transportes", "expense", "fixed", True),
    "Despesas Alimentação": Kind("alimentacao", "expense", "fixed", True),
    "Despesas Saúde": Kind("saude", "expense", "fixed", False),
    "Despesas Entretenimento": Kind("entretenimento", "expense", "discretionary", True),
    "Despesas Informática": Kind("informatica", "expense", "discretionary", True),
    "Despesas Várias": Kind("varias", "expense", "discretionary", True),
    "Receitas": Kind("receitas", "income", "none", False),
    "Transferências": Kind("transferencias", "transfer", "none", False),
    "Investimentos": Kind("investimentos", "investment", "none", False),
    "Despesas Cartão Crédito": Kind("cartao", "settlement", "none", False),
    "Despesas Levantamento": Kind("levantamento", "withdrawal", "none", False),
}
_DROPPED = frozenset({"settlement", "withdrawal"})
_BY_FOLD = {fold_label(name): kind for name, kind in _COLUMNS.items()}
_SHORT = {
    "casa": "despesas casa",
    "carro": "despesas carro",
    "transportes": "despesas transportes",
    "alimentacao": "despesas alimentacao",
    "saude": "despesas saude",
    "entretenimento": "despesas entretenimento",
    "informatica": "despesas informatica",
    "varias": "despesas varias",
}


def column_code(name: str) -> str | None:
    """Return the report code for a cached column header.

    A short Portuguese label and the full legacy name name the same column.
    `Total` is the legacy joint total.

    Returns:
        The code, or None when the header is not a column.
    """
    folded = fold_label(name)
    if folded == "total":
        return "total"
    kind = _BY_FOLD.get(_SHORT.get(folded, folded))
    if kind is not None:
        if kind.kind in _DROPPED:
            return None
        return kind.code
    if folded.startswith("despesas "):
        return "extra"
    return None


def standard(name: str) -> bool:
    """Return whether the seeded taxonomy has this legacy category name.

    Returns:
        True for a seeded name.
    """
    return name in _COLUMNS


def classify(name: str) -> Kind | None:
    """Return the column for a legacy category name.

    A name the old sheets never totalled stays out of legacy mode. Settlement
    and withdrawal names are not spending.

    Returns:
        The column, or None when the name is not a report column.
    """
    found = _COLUMNS.get(name)
    if found is not None:
        if found.kind in _DROPPED:
            return None
        return found
    if name.startswith("Despesas "):
        return Kind("extra", "expense", "fixed", False)
    return None
