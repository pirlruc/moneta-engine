"""The local inspector prints words and writes nothing."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from moneta_ingest.inspect_pdf import format_inspect, main
from moneta_ingest.synthetic_pdf import blank_statement, locked_statement, sample_statement


def test_inspect_lists_pages_and_words() -> None:
    """The report names the page count and the synthetic marker."""
    report = format_inspect(sample_statement())
    assert report.startswith("pages: 2\n")
    assert "SYNTHETIC-FIXTURE" in report
    assert "Cashback" in report


def test_inspect_of_a_blank_page_reports_no_words() -> None:
    """A page with no text layer still reports its page count."""
    assert format_inspect(blank_statement()) == "pages: 1\nwords: 0\n"


def test_main_prints_the_report_and_a_code_on_failure(tmp_path: Path) -> None:
    """A local path is read and not copied into the repository."""
    path = tmp_path / "statement.pdf"
    path.write_bytes(sample_statement())
    out = StringIO()
    with redirect_stdout(out):
        assert main(["inspect", str(path)]) == 0
    assert "SYNTHETIC-FIXTURE" in out.getvalue()
    locked = tmp_path / "locked.pdf"
    locked.write_bytes(locked_statement())
    err = StringIO()
    with redirect_stderr(err):
        assert main(["inspect", str(locked)]) == 1
    assert err.getvalue() == "encrypted_pdf\n"
    assert main(["inspect"]) == 2
