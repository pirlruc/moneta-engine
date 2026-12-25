"""Synthetic card statements built in the test process. No statement file is stored.

The layout is the one the parser reads, with invented names and figures. It keeps the traps of
that layout: the issuer is not named in the text, amounts have no sign, the value date touches the
description in most rows, absent values are dashes, and the table goes over a page break.
"""

from collections.abc import Mapping, Sequence

_Cells = tuple[tuple[float, str], ...]
_Row = tuple[float, _Cells]
_Page = tuple[_Row, ...]


def _euros(x_pos: float, amount: str) -> _Cells:
    """Return an amount followed by the euro sign as a word of its own."""
    return (x_pos, amount), (x_pos + 34, "€")


def movement(
    date: str,
    description: str,
    figures: tuple[str, str, str],
    *,
    apart: bool = False,
    foreign: tuple[str, str, str] = ("-", "-", "-"),
) -> _Cells:
    """Return the cells of one movement row. The figures are cashback, amount, and balance.

    Returns:
        The cells. The value date runs into the description unless they are set `apart`.
    """
    cashback, amount, balance = figures
    second = ((65, date), (105, description)) if apart else ((65, date + description),)
    # A printed rate is wider than a dash, and both end before the amount column.
    at = (417.0, 453.0, 484.0 if foreign[2] == "-" else 474.0)
    exchange = tuple(zip(at, foreign, strict=True))
    return (
        (24, date),
        *second,
        (355, cashback),
        *exchange,
        (505, amount),
        (550, balance),
    )


_HEADER: tuple[_Cells, ...] = (
    ((76, "Data"), (414, "Moeda"), (445, "Valor"), (477, "Taxa"), (514, "Valor"), (551, "Saldo")),
    (
        (35, "Data"),
        (74, "Valor"),
        (104, "Movimento"),
        (340, "Cashback"),
        (396, "Moeda"),
        (471, "Câmbio"),
        (504, "Movimento"),
        (552, "EUR"),
    ),
    ((35, "valores apresentados em euros"),),
)

_FACTS: tuple[_Cells, ...] = (
    ((24, "SYNTHETIC-FIXTURE"),),
    ((35, "Modalidade de pagamento: total"),),
    ((24, "Cartão black"),),
    ((24, "Data emissão extrato"), (127, "05/02/2024"), (250, "emitido em 01/01/2024")),
    (
        (24, "Período extrato atual"),
        (127, "05/01/2024"),
        (163, "a"),
        (172, "04/02/2024"),
        (250, "outra nota"),
    ),
    ((24, "Data extrato anterior"), (127, "04/01/2024"), (250, "outra nota")),
    ((268, "Limite de crédito"), (386, "Saldo disponível"), (503, "Saldo em dívida")),
    (*_euros(276, "2.000,00"), *_euros(401, "1.940,00"), *_euros(521, "60,00")),
    ((92, "Valor acumulado"), (249, "Modalidade de pagamento"), (390, "outra nota")),
    ((250, "total"), *_euros(540, "30,00")),
    _euros(187, "37,34"),
    ((261, "Data de pagamento"), (378, "Forma"), (499, "Valor total a pagar")),
    ((277, "20/02/2024"), (384, "Débito Direto"), *_euros(518, "30,00")),
)

_OPENING: _Cells = (
    (24, "05/01/2024"),
    (65, "05/01/2024Valor em dívida fecho extrato anterior"),
    (356, "-"),
    (417, "-"),
    (453, "-"),
    (484, "-"),
    (522, "-"),
    (550, "100,00"),
)

_FIRST_PAGE: tuple[_Cells, ...] = (
    movement("06/01/2024", "LOJA INVENTADA UM", ("37,04", "1.234,56", "1.334,56")),
    movement("07/01/2024", "PADARIAFICTICIA", ("0,30", "10,00", "1.344,56"), apart=True),
    movement("09/01/2024", "PAGAMENTO INVENTADO", ("-", "1.300,00", "44,56")),
)
_SECOND_PAGE: tuple[_Cells, ...] = (
    movement("10/01/2024", "DEVOLUCAO FICTICIA", ("-", "4,56", "40,00")),
    movement("12/01/2024", "MERCADO IMAGINARIO", ("-", "20,00", "60,00")),
)


def _page(rows: Sequence[_Cells]) -> _Page:
    """Place rows one under the other.

    Returns:
        The rows with their heights.
    """
    return tuple((800 - 14 * number, cells) for number, cells in enumerate(rows))


_SAMPLE: tuple[_Page, ...] = (
    _page((*_FACTS, *_HEADER, _OPENING, *_FIRST_PAGE)),
    _page((*_HEADER, *_SECOND_PAGE)),
)


def sample_statement() -> bytes:
    """Return a two-page synthetic statement.

    Returns:
        The PDF bytes.
    """
    return render(_SAMPLE)


def locked_statement() -> bytes:
    """Return the same statement encrypted so it cannot be read without a password.

    Returns:
        The PDF bytes.
    """
    return render(_SAMPLE, locked=True)


def blank_statement() -> bytes:
    """Return a PDF with a page and no words.

    Returns:
        The PDF bytes.
    """
    return render(((),))


def statement_replacing(changes: Mapping[str, str]) -> bytes:
    """Return the sample with exact cells replaced, everywhere they occur.

    Returns:
        The PDF bytes.
    """
    return render(
        tuple(
            tuple(
                (y_pos, tuple((x_pos, changes.get(text, text)) for x_pos, text in cells))
                for y_pos, cells in page
            )
            for page in _SAMPLE
        )
    )


def statement_of(movements: Sequence[_Cells], debt: str, cashback: str) -> bytes:
    """Return a one-page statement with these movements and printed totals.

    Returns:
        The PDF bytes.
    """
    printed = {"60,00": debt, "37,34": cashback}
    facts = tuple(
        tuple((x_pos, printed.get(text, text)) for x_pos, text in cells) for cells in _FACTS
    )
    return render((_page((*facts, *_HEADER, _OPENING, *movements)),))


def prose_statement() -> bytes:
    """Return a PDF whose words are not a card statement.

    Returns:
        The PDF bytes.
    """
    return render((((800, ((72, "Hello page"),)),),))


def render(pages: Sequence[_Page], *, locked: bool = False) -> bytes:
    """Draw each page as A4 text. The subject marks the file as a fixture.

    A locked file names an owner and a user key that no password matches.

    Returns:
        The PDF bytes.
    """
    # Objects 1 to 4 are fixed. Each page then takes two: the page and its content.
    numbers = [5 + 2 * index for index in range(len(pages))]
    kids = " ".join(f"{number} 0 R" for number in numbers).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%b] /Count %d >>" % (kids, len(pages)),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Subject (SYNTHETIC-FIXTURE) >>",
    ]
    for number, page in zip(numbers, pages, strict=True):
        content = _content(page)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Contents %d 0 R"
            b" /Resources << /Font << /F1 3 0 R >> >> >>" % (number + 1)
        )
        objects.append(b"<< /Length %d >>\nstream\n%b\nendstream" % (len(content), content))
    if locked:
        key = b"00" * 32
        objects.append(
            b"<< /Filter /Standard /V 1 /R 2 /Length 40 /P -4 /O <%b> /U <%b> >>" % (key, key)
        )
    return _document(objects, locked)


def _content(page: _Page) -> bytes:
    """Return the drawing operators of one page."""
    return "\n".join(
        f"BT /F1 6 Tf {x_pos:g} {y_pos:g} Td ({_escaped(text)}) Tj ET"
        for y_pos, cells in page
        for x_pos, text in cells
    ).encode("cp1252")


def _escaped(text: str) -> str:
    """Escape the characters that end or continue a PDF string.

    Returns:
        The text between the parentheses.
    """
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _document(objects: Sequence[bytes], locked: bool) -> bytes:
    """Number the objects and write the table of their offsets.

    Returns:
        The PDF bytes.
    """
    body = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, value in enumerate(objects, start=1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%b\nendobj\n" % (number, value)
    start = len(body)
    size = len(objects) + 1
    body += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for offset in offsets:
        body += b"%010d 00000 n \n" % offset
    identifier = b" /ID [<00> <00>] /Encrypt %d 0 R" % len(objects) if locked else b""
    body += b"trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R%b >>\n" % (size, identifier)
    body += b"startxref\n%d\n%%%%EOF\n" % start
    return bytes(body)
