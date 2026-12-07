"""CSV parser driven by a saved column mapping."""

import csv
import io
import unicodedata
from datetime import date
from decimal import Decimal

from moneta_contracts.statements import CsvProfile, ParsedLine, ParsedStatement
from moneta_ingest.amounts import parse_fx, parse_minor, parse_or_none, parse_original
from moneta_ingest.balances import balance_notes
from moneta_ingest.days import parse_day
from moneta_ingest.errors import ParseError


def bankinter_csv_profile() -> CsvProfile:
    """Return the semicolon, comma-decimal mapping for the checking export.

    Returns:
        The profile.
    """
    return CsvProfile(
        delimiter=";",
        encoding="utf-8",
        skip_rows=0,
        header_row=True,
        columns={
            "booking_date": "Data Movimento",
            "value_date": "Data Valor",
            "description": "Descrição",
            "amount": "Montante",
            "currency": "Moeda",
            "balance": "Saldo",
            "original_amount": "Transacção",
            "fx_rate": "Taxa Câmbio",
        },
        date_format="%d-%m-%Y",
        decimal_separator=",",
        thousands_separator=".",
        amount_sign="as_is",
        default_currency="EUR",
    )


def parse_bankinter_csv(data: bytes) -> ParsedStatement:
    """Parse the checking-account CSV layout. The ledger is not written.

    Returns:
        The statement.
    """
    statement = parse_csv(data, bankinter_csv_profile())
    return statement.model_copy(update={"parser": "bankinter_csv", "institution": "Bankinter"})


def parse_csv(data: bytes, profile: CsvProfile) -> ParsedStatement:
    """Parse a CSV with a saved mapping. The ledger is not written.

    Returns:
        The statement, including balance warnings.
    """
    rows = _rows(data, profile)
    mapping, records, origin = _table(rows, profile)
    lines = _lines(records, mapping, profile, origin)
    return ParsedStatement(
        parser="generic_csv",
        institution="CSV",
        lines=lines,
        notes=balance_notes(lines),
    )


def _rows(data: bytes, profile: CsvProfile) -> list[list[str]]:
    """Decode and split the file.

    Returns:
        The rows after the skipped prefix.

    Raises:
        ParseError: The encoding does not match the profile.
    """
    encoding = "utf-8-sig" if profile.encoding == "utf-8" else "cp1252"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        raise ParseError("unsupported_type") from None
    parsed = list(csv.reader(io.StringIO(text), delimiter=profile.delimiter))
    return parsed[profile.skip_rows :]


def _table(
    rows: list[list[str]],
    profile: CsvProfile,
) -> tuple[dict[str, int], list[list[str]], int]:
    """Locate the columns and the first data row.

    Returns:
        The column indexes, the data rows, and the 1-based number of the first data row.

    Raises:
        ParseError: The header does not contain the mapped columns.
    """
    if not rows:
        raise ParseError("header_missing")
    if profile.header_row:
        return _by_name(rows[0], profile), rows[1:], profile.skip_rows + 2
    return _by_index(profile), rows, profile.skip_rows + 1


def _by_name(header: list[str], profile: CsvProfile) -> dict[str, int]:
    """Map profile fields onto header cells.

    Returns:
        The column index of each field.

    Raises:
        ParseError: A mapped title is absent.
    """
    labels = {_fold(cell): index for index, cell in enumerate(header)}
    mapping: dict[str, int] = {}
    for key, label in profile.columns.items():
        index = labels.get(_fold(label))
        if index is None:
            raise ParseError("header_missing", column=key)
        mapping[key] = index
    return mapping


def _by_index(profile: CsvProfile) -> dict[str, int]:
    """Map profile fields onto zero-based column numbers.

    Returns:
        The column index of each field.

    Raises:
        ParseError: A mapped value is not a column number.
    """
    mapping: dict[str, int] = {}
    for key, value in profile.columns.items():
        if not value.isdigit():
            raise ParseError("header_missing", column=key)
        mapping[key] = int(value)
    return mapping


def _lines(
    records: list[list[str]],
    mapping: dict[str, int],
    profile: CsvProfile,
    origin: int,
) -> list[ParsedLine]:
    """Read rows until the booking-date cell is empty.

    Returns:
        The lines in file order.
    """
    lines: list[ParsedLine] = []
    for offset, record in enumerate(records):
        if _cell(record, mapping["booking_date"]) == "":
            break
        lines.append(_line(origin + offset, record, mapping, profile))
    return lines


def _line(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
    profile: CsvProfile,
) -> ParsedLine:
    """Read one data row.

    Returns:
        The parsed line.
    """
    original, original_currency = _original(row_no, record, mapping)
    return ParsedLine(
        row_no=row_no,
        booking_date=_dated(row_no, record, mapping, profile, "booking_date"),
        value_date=_dated(row_no, record, mapping, profile, "value_date"),
        description=_description(row_no, record, mapping),
        amount_minor=_amount(row_no, record, mapping, profile),
        currency=_currency(row_no, record, mapping, profile),
        original_amount_minor=original,
        original_currency=original_currency,
        fx_rate=_rate(row_no, record, mapping),
        balance_after_minor=_money(row_no, record, mapping, profile, "balance"),
    )


def _dated(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
    profile: CsvProfile,
    key: str,
) -> date:
    """Read one date column.

    Returns:
        The day.

    Raises:
        ParseError: The cell is not a date in range.
    """
    try:
        return parse_day(_cell(record, mapping[key]), profile.date_format)
    except ValueError:
        raise ParseError("bad_date", row_no, key) from None


def _description(row_no: int, record: list[str], mapping: dict[str, int]) -> str:
    """Read a non-empty description.

    Returns:
        The description.

    Raises:
        ParseError: The cell is empty or longer than the line allows.
    """
    text = _cell(record, mapping["description"])
    if text == "" or len(text) > 500:
        raise ParseError("layout_unrecognized", row_no, "description")
    return text


def _amount(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
    profile: CsvProfile,
) -> int:
    """Read the signed amount.

    Returns:
        The minor units.
    """
    if "amount" in mapping:
        minor = _required_money(row_no, record, mapping, profile, "amount")
    else:
        debit = _money(row_no, record, mapping, profile, "debit") or 0
        credit = _money(row_no, record, mapping, profile, "credit") or 0
        minor = credit - debit
    if profile.amount_sign == "invert":
        return -minor
    return minor


def _required_money(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
    profile: CsvProfile,
    key: str,
) -> int:
    """Read an amount that must be present.

    Returns:
        The minor units.

    Raises:
        ParseError: The cell is empty.
    """
    minor = _money(row_no, record, mapping, profile, key)
    if minor is None:
        raise ParseError("bad_amount", row_no, key)
    return minor


def _money(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
    profile: CsvProfile,
    key: str,
) -> int | None:
    """Read an optional amount column.

    Returns:
        The minor units, or None when the column is absent or empty.

    Raises:
        ParseError: The cell is present and not an amount.
    """
    if key not in mapping:
        return None
    text = _cell(record, mapping[key])
    if text == "":
        return None
    try:
        return parse_minor(
            text,
            decimal=profile.decimal_separator,
            thousands=profile.thousands_separator,
        )
    except ValueError:
        raise ParseError("bad_amount", row_no, key) from None


def _currency(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
    profile: CsvProfile,
) -> str:
    """Read the currency, falling back to the profile default.

    Returns:
        The currency code.

    Raises:
        ParseError: The cell is not a currency code.
    """
    if "currency" not in mapping:
        return profile.default_currency
    text = _cell(record, mapping["currency"])
    if text == "":
        return profile.default_currency
    if len(text) == 3 and text.isalpha() and text == text.upper():
        return text
    raise ParseError("bad_amount", row_no, "currency")


def _original(
    row_no: int,
    record: list[str],
    mapping: dict[str, int],
) -> tuple[int | None, str | None]:
    """Read an optional original amount.

    Returns:
        The minor units and the currency, or a pair of None.
    """
    if "original_amount" not in mapping:
        return None, None
    found = parse_or_none(
        _cell(record, mapping["original_amount"]),
        parse_original,
        row_no,
        "original_amount",
    )
    if found is None:
        return None, None
    return found


def _rate(row_no: int, record: list[str], mapping: dict[str, int]) -> Decimal | None:
    """Read an optional exchange rate.

    Returns:
        The rate, or None.
    """
    if "fx_rate" not in mapping:
        return None
    return parse_or_none(_cell(record, mapping["fx_rate"]), parse_fx, row_no, "fx_rate")


def _cell(record: list[str], index: int) -> str:
    """Return one trimmed cell.

    Returns:
        The text, or an empty string.
    """
    if index >= len(record):
        return ""
    return record[index].replace("\xa0", " ").strip()


def _fold(text: str) -> str:
    """Fold a title for a header comparison.

    Returns:
        The folded title.
    """
    folded = unicodedata.normalize("NFKD", text).replace("\xa0", " ")
    return " ".join(folded.casefold().split())
