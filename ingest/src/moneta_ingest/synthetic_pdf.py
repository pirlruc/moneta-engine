"""Synthetic card statements built in the test process. No statement file is stored."""

from collections.abc import Sequence

_Row = tuple[float, tuple[tuple[float, str], ...]]
_SAMPLE: tuple[_Row, ...] = (
    (800, ((72, "SYNTHETIC-FIXTURE"),)),
    (784, ((72, "CETELEM"),)),
    (768, ((72, "Data do extrato: 31-01-2024"),)),
    (752, ((72, "Período: 01-01-2024 a 31-01-2024"),)),
    (736, ((72, "Cartão: 0000"),)),
    (720, ((72, "Saldo anterior: 100,00"),)),
    (704, ((72, "Data"), (180, "Descrição"), (360, "Montante"), (470, "Cashback"))),
    (688, ((72, "02-01-2024"), (180, "COMPRA LOJA TESTE"), (360, "-10,50"), (470, "0,32"))),
    (672, ((72, "03-01-2024"), (180, "DEVOLUCAO LOJA TESTE"), (360, "5,00"))),
    (656, ((72, "Compras: -10,50"),)),
    (640, ((72, "Pagamentos: 5,00"),)),
    (624, ((72, "Novo saldo: 94,50"),)),
    (608, ((72, "Total cashback: 0,32"),)),
    (592, ((72, "Montante a debitar: 94,50"),)),
    (576, ((72, "Data limite de pagamento: 15-02-2024"),)),
)


def sample_statement(*, dx: float = 0) -> bytes:
    """Return a one-page synthetic statement.

    Returns:
        The PDF bytes.
    """
    return render(_SAMPLE, dx=dx)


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
    return render(())


def statement_replacing(old: str, new: str) -> bytes:
    """Return the sample with one exact cell replaced.

    Returns:
        The PDF bytes.
    """
    rows = tuple(
        (y_pos, tuple((x_pos, new if text == old else text) for x_pos, text in cells))
        for y_pos, cells in _SAMPLE
    )
    return render(rows)


def statement_without(text: str) -> bytes:
    """Return the sample without cells whose text is `text`.

    Returns:
        The PDF bytes.
    """
    rows: list[_Row] = []
    for y_pos, cells in _SAMPLE:
        kept = tuple((x_pos, cell) for x_pos, cell in cells if cell != text)
        if kept:
            rows.append((y_pos, kept))
    return render(tuple(rows))


def prose_statement() -> bytes:
    """Return a PDF whose words are not a card statement.

    Returns:
        The PDF bytes.
    """
    return render(((800, ((72, "Hello page"),)),))


def render(
    rows: Sequence[_Row],
    *,
    dx: float = 0,
    locked: bool = False,
) -> bytes:
    """Draw rows of text on one A4 page. The subject marks the file as a fixture.

    A locked file names an owner and a user key that no password matches.

    Returns:
        The PDF bytes.
    """
    drawn = "\n".join(
        f"BT /F1 10 Tf {x_pos + dx:g} {y_pos:g} Td ({_escaped(text)}) Tj ET"
        for y_pos, cells in rows
        for x_pos, text in cells
    )
    content = drawn.encode("cp1252")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%b\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Subject (SYNTHETIC-FIXTURE) >>",
    ]
    if locked:
        key = b"00" * 32
        objects.append(
            b"<< /Filter /Standard /V 1 /R 2 /Length 40 /P -4 /O <%b> /U <%b> >>" % (key, key)
        )
    return _document(objects, locked)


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
    identifier = b" /ID [<00> <00>] /Encrypt 7 0 R" if locked else b""
    body += b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R%b >>\n" % (size, identifier)
    body += b"startxref\n%d\n%%%%EOF\n" % start
    return bytes(body)
