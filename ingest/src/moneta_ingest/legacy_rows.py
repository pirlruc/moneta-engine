"""Turn the cells of one legacy row into a typed row, or into a code and a column name."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from moneta_contracts.legacy import (
    LegacyAnomaly,
    LegacyContaRow,
    LegacySpendRow,
)
from moneta_ingest.amounts import parse_minor
from moneta_ingest.days import parse_day, serial_day

_DAY = "%d-%m-%Y"
_TEXT = 500
_LABEL = 80
# A sum in a sheet can carry this much binary noise, in cents.
_NOISE = Decimal("0.000001")


class Skip(Exception):
    """A cell cannot be read. The anomaly holds the code and the column."""

    def __init__(self, anomaly: LegacyAnomaly) -> None:
        super().__init__(anomaly.code)
        self.anomaly = anomaly


@dataclass(frozen=True)
class Cells:
    """The cells of one row, the table they stand in, and the header labels.

    `notes` holds readings the person should know of. They count when the row is kept.
    """

    table: str
    row: int
    values: tuple[object, ...]
    titles: tuple[str, ...]
    notes: list[LegacyAnomaly] = field(default_factory=list)

    def refusal(self, code: str, index: int) -> LegacyAnomaly:
        """Name the refusal of one cell.

        Returns:
            The anomaly.
        """
        return LegacyAnomaly(table=self.table, row=self.row, code=code, column=self.titles[index])

    def value(self, index: int) -> object:
        """Return one cell, or None past the end of the row.

        Returns:
            The cell.
        """
        return self.values[index] if index < len(self.values) else None

    def day(self, index: int) -> date:
        """Read a day.

        Returns:
            The day.

        Raises:
            Skip: The cell is not a day in range.
        """
        found = as_day(self.value(index))
        if found is None or not 2000 <= found.year <= 2100:
            raise Skip(self.refusal("bad_date", index))
        return found

    def optional_day(self, index: int) -> date | None:
        """Read a day that may be blank.

        Returns:
            The day, or None.
        """
        if blank(self.value(index)):
            return None
        return self.day(index)

    def money(self, index: int) -> int:
        """Read a number or a PT-formatted amount. A longer fraction is rounded and noted.

        Returns:
            Minor units.

        Raises:
            Skip: The cell is not an amount.
        """
        found = as_money(self.value(index))
        if found is not None:
            return found
        cents = exact_cents(self.value(index))
        if cents is None:
            raise Skip(self.refusal("bad_amount", index))
        self.note("rounded_amount", index)
        return rounded(cents)

    def note(self, code: str, index: int) -> None:
        """Keep a reading of one cell that changed what it says."""
        self.notes.append(self.refusal(code, index))

    def text(self, index: int, limit: int = _LABEL) -> str:
        """Read a text cell that must be present.

        Returns:
            The text.

        Raises:
            Skip: The cell is empty or too long.
        """
        found = self.optional_text(index, limit)
        if found is None:
            raise Skip(self.refusal("incomplete", index))
        return found

    def optional_text(self, index: int, limit: int = _LABEL) -> str | None:
        """Read a text cell that may be empty.

        Returns:
            The text, or None.

        Raises:
            Skip: The text is too long.
        """
        found = chars(self.value(index))
        if len(found) > limit:
            raise Skip(self.refusal("incomplete", index))
        return found or None

    def description(self, index: int) -> str:
        """Read a description. A few are typed as numbers.

        Returns:
            The text.
        """
        value = self.value(index)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return _digits(value)
        return self.text(index, _TEXT)


def conta_row(cells: Cells) -> LegacyContaRow:
    """Build one bank row. Scope, category, and label are read by position.

    Returns:
        The row.
    """
    return LegacyContaRow(
        row_no=cells.row,
        booking_date=cells.day(0),
        value_date=cells.day(1),
        description=cells.description(2),
        amount_minor=cells.money(3),
        scope=cells.text(4),
        category=cells.text(5),
        detail=cells.optional_text(6),
    )


def levantamento_row(cells: Cells) -> LegacySpendRow:
    """Build one withdrawal row. Spending is positive, and money back is negative.

    Returns:
        The row.
    """
    return LegacySpendRow(
        row_no=cells.row,
        booking_date=cells.day(0),
        value_date=cells.day(0),
        description=cells.description(1),
        amount_minor=cells.money(2),
        scope=_scope(cells, 3),
        category=cells.text(4),
        detail=cells.optional_text(5),
    )


def cartao_row(cells: Cells) -> LegacySpendRow:
    """Build one closed-card row. Spending is positive, and money back is negative.

    Returns:
        The row.
    """
    return LegacySpendRow(
        row_no=cells.row,
        booking_date=cells.day(0),
        value_date=cells.day(1),
        description=cells.description(3),
        amount_minor=cells.money(4),
        scope=_scope(cells, 5),
        category=cells.text(6),
        detail=cells.optional_text(7),
        settlement_date=cells.optional_day(10),
    )


def as_day(value: object) -> date | None:
    """Interpret one cell as a day: `DD-MM-YYYY` text, an Excel serial, or a date.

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


def as_money(value: object) -> int | None:
    """Interpret one cell as a whole number of cents.

    Returns:
        Minor units, or None when the cell is not such an amount.
    """
    if isinstance(value, str):
        return _text_money(value)
    cents = exact_cents(value)
    if cents is None or abs(cents - cents.to_integral_value()) > _NOISE:
        return None
    return int(cents.to_integral_value())


def exact_cents(value: object) -> Decimal | None:
    """Return a number cell in cents, without rounding.

    Returns:
        The cents, or None when the cell is not a number.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return Decimal(str(value)).scaleb(2)


def rounded(cents: Decimal) -> int:
    """Round cents half up, as the workbook shows them.

    Returns:
        Minor units.
    """
    return int(cents.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def chars(value: object) -> str:
    """Return the trimmed text of a cell.

    Returns:
        The text, or an empty string for a number or a blank cell.
    """
    if value is None or isinstance(value, float):
        return ""
    return str(value).replace("\xa0", " ").strip()


def blank(value: object) -> bool:
    """Return whether a cell is empty.

    Returns:
        True for no value and for white space.
    """
    if isinstance(value, str):
        return chars(value) == ""
    return value is None


def _scope(cells: Cells, index: int) -> str:
    """Read the scope of a spend row.

    Returns:
        The label.

    Raises:
        Skip: The label is neither joint nor personal.
    """
    label = cells.text(index)
    if label != "Conjunta" and not label.startswith("Isolada - "):
        raise Skip(cells.refusal("unknown_scope", index))
    return label


def _digits(value: float) -> str:
    """Write a number cell as a description.

    Returns:
        The digits, without a decimal point for a whole number.
    """
    if value == int(value):
        return str(int(value))
    return str(value)


def _text_day(value: str) -> date | None:
    """Read a `DD-MM-YYYY` cell.

    Returns:
        The day, or None when the text is empty or unreadable.
    """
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


def _text_money(value: str) -> int | None:
    """Read a PT-formatted amount, with or without a euro sign.

    Returns:
        Minor units, or None.
    """
    try:
        return parse_minor(value.replace("€", ""), decimal=",", thousands=".")
    except ValueError:
        return None
