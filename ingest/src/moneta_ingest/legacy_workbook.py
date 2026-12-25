"""Legacy workbook reader. Tables are found by sheet name and header words."""

from pathlib import Path

from moneta_contracts.legacy import LegacyWorkbook
from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_cashback import read_cashback
from moneta_ingest.legacy_grid import load_grids
from moneta_ingest.legacy_layout import CARTAO, CONTA, LEVANTAMENTO
from moneta_ingest.legacy_rows import cartao_row, conta_row, levantamento_row
from moneta_ingest.legacy_side import read_reference, read_scopes
from moneta_ingest.legacy_tables import Report, read_table


def read(source: bytes | Path) -> LegacyWorkbook:
    """Read a legacy workbook whose present sheets all gave rows. The ledger is not written.

    Returns:
        The recognized tables and the rows that were skipped.

    Raises:
        ParseError: The bytes are not a workbook or contain none of the tables,
            or a present sheet cannot be read or gives no row. The column is
            `sheet.column`. `survey` tells the two apart.
    """
    book = survey(source)
    if book.faults:
        first = book.faults[0]
        raise ParseError("layout_unrecognized", column=f"{first.table}.{first.column}")
    return book


def survey(source: bytes | Path) -> LegacyWorkbook:
    """Read a legacy workbook and keep every fault, so that all can be counted.

    Returns:
        The recognized tables, the skipped rows, and the sheets that failed.

    Raises:
        ParseError: The bytes are not a workbook or contain none of the tables.
    """
    grids = load_grids(_bytes(source))
    report = Report()
    conta = read_table(grids, CONTA, conta_row, report)
    levantamento = read_table(grids, LEVANTAMENTO, levantamento_row, report)
    cartao = read_table(grids, CARTAO, cartao_row, report)
    cashback = read_cashback(grids, report)
    adjustments = read_reference(grids, report)
    scopes, start = read_scopes(grids, report)
    if not report.seen and not report.faults:
        raise ParseError("layout_unrecognized")
    return LegacyWorkbook(
        conta=conta,
        levantamento=levantamento,
        cartao=cartao,
        cashback=cashback,
        adjustments=adjustments,
        scopes=scopes,
        start_date=start,
        anomalies=report.anomalies,
        notes=report.notes,
        faults=report.faults,
    )


def _bytes(source: bytes | Path) -> bytes:
    """Read a path, or return bytes unchanged.

    Returns:
        The workbook bytes.
    """
    if isinstance(source, bytes):
        return source
    return Path(source).read_bytes()
