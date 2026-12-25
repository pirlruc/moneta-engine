"""Every package with property tests uses a repeatable Hypothesis profile (PY-TEST-004)."""

from pathlib import Path

from hypothesis import settings

_ROOT = Path(__file__).resolve().parents[2]
_LINES = ('settings.register_profile("ci", derandomize=True', 'settings.load_profile("ci")')


def _uses_hypothesis(folder: Path) -> bool:
    """Say whether a test module of the folder imports Hypothesis.

    Returns:
        True when one of them does.
    """
    return any(
        line.startswith(("from hypothesis", "import hypothesis"))
        for path in folder.glob("test_*.py")
        for line in path.read_text(encoding="utf-8").splitlines()
    )


def test_each_package_with_property_tests_loads_the_profile() -> None:
    """A property that fails in CI has to fail the same way on the next run."""
    folders = [folder for folder in sorted(_ROOT.glob("[!.]*/tests")) if _uses_hypothesis(folder)]
    assert [folder.parent.name for folder in folders] == ["api", "classify", "contracts", "ingest"]
    for folder in folders:
        text = (folder / "conftest.py").read_text(encoding="utf-8")
        assert all(line in text for line in _LINES), folder
    assert settings().derandomize
