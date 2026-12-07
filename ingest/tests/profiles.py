"""Small CSV profiles shared by the parser tests."""

from moneta_contracts.statements import CsvProfile


def european(columns: dict[str, str], **update: object) -> CsvProfile:
    """Return a semicolon profile with a comma decimal mark.

    Returns:
        The profile, with `update` applied when it is not empty.
    """
    profile = CsvProfile(
        delimiter=";",
        encoding="utf-8",
        skip_rows=0,
        header_row=True,
        columns=columns,
        date_format="%d-%m-%Y",
        decimal_separator=",",
        thousands_separator="",
        amount_sign="as_is",
        default_currency="EUR",
    )
    if not update:
        return profile
    return profile.model_copy(update=update)
