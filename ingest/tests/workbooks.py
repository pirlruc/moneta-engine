"""In-memory workbooks for the checking-account parser tests."""

import io

import xlwt

from moneta_ingest.bankinter_xls import column_titles


def _workbook(rows: list[list[object]], *, marker: str = "Bankinter") -> bytes:
    """Build an OLE2 workbook in memory."""
    book = xlwt.Workbook()
    sheet = book.add_sheet("Movimentos")
    sheet.write(0, 0, "SYNTHETIC-FIXTURE")
    sheet.write(1, 0, marker)
    sheet.write(2, 0, "99-99-2024 a 01-01-2024")
    sheet.write(3, 0, "02-01-2024 a 31-01-2024")
    sheet.write(4, 0, "Conta à Ordem: 0000 000000000")
    for column, title in enumerate(column_titles()):
        sheet.write(5, column, title)
    for offset, row in enumerate(rows):
        for column, value in enumerate(row):
            sheet.write(6 + offset, column, value)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _one(
    amount: object,
    *,
    description: object = "COMPRA LOJA TESTE",
    currency: str = "EUR",
    original: str = "",
    booking: str = "02-01-2024",
) -> bytes:
    """Build a workbook with one movement."""
    row = [booking, "02-01-2024", description, original, amount, currency, "", "", ""]
    return _workbook([row])


def _sample() -> bytes:
    """Three synthetic movements, the last with a balance that does not continue."""
    return _workbook([
        ["02-01-2024", "02-01-2024", "COMPRA LOJA TESTE", "", "-10,50", "EUR", "89,50", "", ""],
        [
            "03-01-2024",
            "03-01-2024",
            "COMPRA OUTRA LOJA",
            "-5,00USD",
            "-5,00",
            "EUR",
            "84,50",
            "1,10 (USD/EUR)",
            "03-01-2024",
        ],
        ["04-01-2024", "04-01-2024", "COMPRA LOJA TESTE", "", "-1,00", "EUR", "80,00", "", ""],
        ["", "", "IGNORE", "", "", "", "", "", ""],
        ["05-01-2024", "05-01-2024", "COMPRA DEPOIS", "", "-1,00", "EUR", "79,00", "", ""],
    ])
