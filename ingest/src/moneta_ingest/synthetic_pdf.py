"""Synthetic card statements built in the test process. No statement file is stored."""

from collections.abc import Sequence
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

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
    """Draw rows. The subject marks the file as a fixture.

    Returns:
        The PDF bytes.
    """
    buffer = BytesIO()
    canvas = _canvas(buffer, locked)
    canvas.setFont("Helvetica", 10)
    for y_pos, cells in rows:
        for x_pos, text in cells:
            canvas.drawString(x_pos + dx, y_pos, text)
    canvas.save()
    return buffer.getvalue()


def _canvas(buffer: BytesIO, locked: bool) -> Canvas:
    """Open a canvas. A locked canvas cannot be read back without a password.

    Returns:
        The canvas.
    """
    if locked:
        canvas = Canvas(buffer, pagesize=A4, encrypt="fixture-pass")
    else:
        canvas = Canvas(buffer, pagesize=A4)
    canvas.setSubject("SYNTHETIC-FIXTURE")
    return canvas
