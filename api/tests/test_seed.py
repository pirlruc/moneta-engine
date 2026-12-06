"""Seeded category labels are bilingual."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from auth_support import database_url
from moneta.http import label_text
from moneta.models import Category
from moneta.seed import incomplete_labels


def test_label_text_skips_non_strings() -> None:
    """A stored label keeps only string entries."""
    assert label_text({"pt-PT": "Casa", "en": 1}) == {"pt-PT": "Casa"}


def test_incomplete_labels_names_the_code() -> None:
    """A missing English label is reported by code."""
    rows: list[tuple[str, dict[str, object]]] = [("casa", {"pt-PT": "Casa"})]
    assert incomplete_labels(rows) == ["casa"]


def test_seeded_categories_have_both_languages() -> None:
    """Every category the migration inserts has pt-PT and en."""
    engine = create_engine(database_url())
    with Session(engine) as db:
        stored = list(db.scalars(select(Category)))
    pairs = [(row.code, row.label) for row in stored]
    assert incomplete_labels(pairs) == []
    assert len(pairs) >= 15
    engine.dispose()
