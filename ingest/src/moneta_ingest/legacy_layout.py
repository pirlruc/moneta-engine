"""Where the household workbook keeps its tables: sheet names, header words, positions.

`table` ids are the names counts and errors use. They are never cell text.
A position that has a `None` label is read by position, because its header word differs.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Table:
    """One movement table: its sheet names and the labels its header row must carry."""

    table: str
    sheets: tuple[str, ...]
    titles: tuple[str, ...]
    matched: tuple[int, ...]


CONTA = Table(
    "tbConta",
    ("Detalhe Conta", "tbConta"),
    (
        "Data Movimento",
        "Data Valor",
        "Descritivo",
        "Montante",
        "Tipo Despesa",
        "Despesas/Receitas",
        "Sub Categoria",
        "Ano",
        "Ano-Mês",
        "Detalhe Movimento",
        "Com Cashback",
        "Com Mov. Cashback",
    ),
    (0, 1, 2, 3, 7),
)
LEVANTAMENTO = Table(
    "tbLevantamento",
    ("Detalhe Levantamentos", "tbLevantamento"),
    (
        "Data de Movimento",
        "Descritivo",
        "Montante",
        "Tipo",
        "Categoria",
        "Detalhe",
        "Ano",
        "Ano-Mês",
    ),
    (0, 1, 2, 3, 4, 5, 6, 7),
)
CARTAO = Table(
    "tbCartão",
    ("Detalhe Cartão Crédito", "tbCartão"),
    (
        "Data de Movimento",
        "Data de Valor",
        "Número",
        "Descritivo",
        "Montante",
        "Tipo",
        "Categoria",
        "Detalhe",
        "Ano",
        "Ano-Mês",
        "Movimento Conta",
    ),
    (0, 3, 4, 5, 6, 7, 10),
)

CASHBACK_SHEET = "Cashback"
# First column of each programme block, as the first row names it.
PROGRAMMES = (("Cetelem", 0), ("Curve", 6), ("Plutus", 11))
SUMMARY = ("Pluton", 20)
# Offsets inside a block, on the second row: date, description, amount, cashback.
BLOCK_COLUMNS: dict[str, tuple[int, int, int, int]] = {
    "Cetelem": (0, 1, 2, 3),
    "Curve": (0, 1, 2, 3),
    "Plutus": (0, 1, 2, 4),
}
BLOCK_TITLES = ("Data", "Descritivo", "Valor", "Cashback")

JOINT_SHEET = "Conjunta"
REFERENCE_LABEL = "Ordenado Mensal Conjunto"
SCOPE_SHEET = "Ajuda"
SCOPE_TITLES = ("Tipo", "Data Início")
