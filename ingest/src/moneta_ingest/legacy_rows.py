"""Turn a header-aligned cell tuple into one legacy row."""

from datetime import date, datetime

from moneta_contracts.legacy import (
    LegacyAdjustment,
    LegacyAnomaly,
    LegacyCashbackRow,
    LegacyContaRow,
    LegacySpendRow,
)
from moneta_ingest.amounts import minor_from_number, parse_minor
from moneta_ingest.days import parse_day, serial_day

_DAY = "%d-%m-%Y"
_TEXT = 500


def read_day(value: object, table: str, row: int) -> date | LegacyAnomaly:
    """Read a legacy date cell.

    Returns:
        The day, or an anomaly when the cell is not a day in range.
    """
    parsed = _as_day(value)
    if parsed is None or not 2000 <= parsed.year <= 2100:
        return LegacyAnomaly(table=table, row=row, code="bad_date")
    return parsed


def read_money(value: object, table: str, row: int) -> int | LegacyAnomaly:
    """Read a float or a PT-formatted amount.

    Returns:
        Minor units, or an anomaly when the cell is not an amount.
    """
    if isinstance(value, str):
        return _text_money(value, table, row)
    try:
        return minor_from_number(value)
    except ValueError:
        return LegacyAnomaly(table=table, row=row, code="bad_amount")


def required_text(value: object, table: str, row: int) -> str | LegacyAnomaly:
    """Read a text cell that must be present.

    Returns:
        The text, or an anomaly when it is empty or too long.
    """
    text = _chars(value)
    if text == "" or len(text) > _TEXT:
        return LegacyAnomaly(table=table, row=row, code="incomplete")
    return text


def optional_text(value: object, table: str, row: int) -> str | None | LegacyAnomaly:
    """Read a text cell that may be empty.

    Returns:
        The text, None when empty, or an anomaly when it is too long.
    """
    text = _chars(value)
    if text == "":
        return None
    if len(text) > _TEXT:
        return LegacyAnomaly(table=table, row=row, code="incomplete")
    return text


def conta_row(cells: tuple[object, ...], row: int) -> LegacyContaRow | LegacyAnomaly:
    """Build one bank-ledger row.

    Returns:
        The row, or the first anomaly.
    """
    try:
        return LegacyContaRow(
            row_no=row,
            booking_date=_take_day(read_day(cells[0], "conta", row)),
            value_date=_take_day(read_day(cells[1], "conta", row)),
            description=_take_text(required_text(cells[2], "conta", row)),
            amount_minor=_take_money(read_money(cells[3], "conta", row)),
            scope=_take_text(required_text(cells[4], "conta", row)),
            category=_take_text(required_text(cells[5], "conta", row)),
            detail=_take_optional(optional_text(cells[6], "conta", row)),
        )
    except _Skip as skipped:
        return skipped.anomaly


def spend_row(
    cells: tuple[object, ...],
    row: int,
    table: str,
    *,
    with_settlement: bool,
) -> LegacySpendRow | LegacyAnomaly:
    """Build one cash or card row.

    Returns:
        The row, or the first anomaly.
    """
    booking = read_day(cells[0], table, row)
    if isinstance(booking, LegacyAnomaly):
        return booking
    description = required_text(cells[1], table, row)
    if isinstance(description, LegacyAnomaly):
        return description
    amount = read_money(cells[2], table, row)
    if isinstance(amount, LegacyAnomaly):
        return amount
    category, settlement = _spend_extra(cells, row, table, with_settlement=with_settlement)
    if isinstance(category, LegacyAnomaly):
        return category
    if isinstance(settlement, LegacyAnomaly):
        return settlement
    return LegacySpendRow(
        row_no=row,
        booking_date=booking,
        description=description,
        amount_minor=amount,
        category=category,
        settlement_date=settlement,
    )


def cashback_row(cells: tuple[object, ...], row: int) -> LegacyCashbackRow | LegacyAnomaly:
    """Build one cashback line.

    Returns:
        The row, or the first anomaly.
    """
    booking = read_day(cells[0], "cashback", row)
    if isinstance(booking, LegacyAnomaly):
        return booking
    description = required_text(cells[1], "cashback", row)
    if isinstance(description, LegacyAnomaly):
        return description
    amount = read_money(cells[2], "cashback", row)
    if isinstance(amount, LegacyAnomaly):
        return amount
    cashback = read_money(cells[3], "cashback", row)
    if isinstance(cashback, LegacyAnomaly):
        return cashback
    programme = required_text(cells[4], "cashback", row)
    if isinstance(programme, LegacyAnomaly):
        return programme
    return LegacyCashbackRow(
        row_no=row,
        booking_date=booking,
        description=description,
        amount_minor=amount,
        cashback_minor=cashback,
        programme=programme,
    )


def adjustment_row(cells: tuple[object, ...], row: int) -> LegacyAdjustment | LegacyAnomaly:
    """Build one settlement adjustment.

    Returns:
        The row, or the first anomaly.
    """
    label = required_text(cells[0], "adjustment", row)
    if isinstance(label, LegacyAnomaly):
        return label
    amount = read_money(cells[1], "adjustment", row)
    if isinstance(amount, LegacyAnomaly):
        return amount
    booking = _optional_day(cells[2], row)
    if isinstance(booking, LegacyAnomaly):
        return booking
    return LegacyAdjustment(
        row_no=row,
        label=label,
        amount_minor=amount,
        booking_date=booking,
    )


def _as_day(value: object) -> date | None:
    """Interpret one cell as a day.

    Returns:
        The day, or None when the cell is empty or unreadable.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return _text_day(value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return _serial(float(value))


def _text_day(value: str) -> date | None:
    """Read a `DD-MM-YYYY` cell.

    Returns:
        The day, or None when the text is empty or unreadable.
    """
    if value.strip() == "":
        return None
    try:
        return parse_day(value, _DAY)
    except ValueError:
        return None


def _serial(value: float) -> date | None:
    """Read a serial, mapping an overflow to an absent day.

    Returns:
        The day, or None.
    """
    try:
        return serial_day(value)
    except ValueError:
        return None


def _text_money(value: str, table: str, row: int) -> int | LegacyAnomaly:
    """Read a PT-formatted amount.

    Returns:
        Minor units, or an anomaly.
    """
    try:
        return parse_minor(value, decimal=",", thousands=".")
    except ValueError:
        return LegacyAnomaly(table=table, row=row, code="bad_amount")


def _optional_day(value: object, row: int) -> date | None | LegacyAnomaly:
    """Read a date that may be blank.

    Returns:
        The day, None when blank, or an anomaly.
    """
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    return read_day(value, "adjustment", row)


def _spend_extra(
    cells: tuple[object, ...],
    row: int,
    table: str,
    *,
    with_settlement: bool,
) -> tuple[str | None | LegacyAnomaly, date | None | LegacyAnomaly]:
    """Read the category and, for a card row, the settlement date.

    Returns:
        The category and the settlement date.
    """
    category = optional_text(cells[3], table, row)
    if not with_settlement:
        return category, None
    if cells[4] is None or (isinstance(cells[4], str) and cells[4].strip() == ""):
        return category, None
    return category, read_day(cells[4], table, row)


class _Skip(Exception):
    """A cell was an anomaly. The message is the code only."""

    def __init__(self, anomaly: LegacyAnomaly) -> None:
        super().__init__(anomaly.code)
        self.anomaly = anomaly


def _take_day(value: date | LegacyAnomaly) -> date:
    """Return a day or skip the row.

    Returns:
        The day.

    Raises:
        _Skip: The cell is an anomaly.
    """
    if isinstance(value, LegacyAnomaly):
        raise _Skip(value)
    return value


def _take_money(value: int | LegacyAnomaly) -> int:
    """Return minor units or skip the row.

    Returns:
        The minor units.

    Raises:
        _Skip: The cell is an anomaly.
    """
    if isinstance(value, LegacyAnomaly):
        raise _Skip(value)
    return value


def _take_text(value: str | LegacyAnomaly) -> str:
    """Return text or skip the row.

    Returns:
        The text.

    Raises:
        _Skip: The cell is an anomaly.
    """
    if isinstance(value, LegacyAnomaly):
        raise _Skip(value)
    return value


def _take_optional(value: str | None | LegacyAnomaly) -> str | None:
    """Return optional text or skip the row.

    Returns:
        The text, or None.

    Raises:
        _Skip: The cell is an anomaly.
    """
    if isinstance(value, LegacyAnomaly):
        raise _Skip(value)
    return value


def _chars(value: object) -> str:
    """Return the trimmed text of a cell.

    Returns:
        The text, or an empty string for a number or a blank cell.
    """
    if value is None or isinstance(value, float):
        return ""
    return str(value).replace("\xa0", " ").strip()
