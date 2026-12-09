"""Label proposals from legacy details. Nothing is stored."""

from datetime import date

from moneta.migration.curate import (
    category_names,
    held_back,
    missing_categories,
    plan_labels,
    scope_role,
    subcategory_code,
    unknown_scopes,
)
from moneta_contracts.legacy import LegacyContaRow, LegacySpendRow, LegacyWorkbook


def test_scope_labels_are_joint_or_personal() -> None:
    """A joint label, a personal label, a blank suffix, and another word."""
    assert scope_role("Conjunta") == "joint"
    assert scope_role("Isolada - Fixturea") == "personal"
    assert scope_role("Isolada - ") is None
    assert scope_role("Ambito teste") is None


def test_a_code_is_folded_and_bounded() -> None:
    """Spaces, a leading digit, an empty token, and a long name."""
    assert subcategory_code("TIPO TESTE") == "tipo_teste"
    assert subcategory_code("1 nota") == "s1_nota"
    assert subcategory_code("€") == "s"
    assert len(subcategory_code("a" * 80)) == 64


def test_five_uses_become_a_subcategory() -> None:
    """A detail used five times is its own subcategory and has no tag."""
    plans = plan_labels(tuple(("Despesas Casa", "TIPO TESTE") for _step in range(5)))
    assert len(plans) == 1
    assert plans[0].subcategory == "TIPO TESTE"
    assert plans[0].tag is None


def test_a_rare_detail_uses_outros_and_a_tag() -> None:
    """Fewer than five uses stay under Outros."""
    plans = plan_labels((("Despesas Casa", "RARO TESTE"),))
    assert plans[0].subcategory == "Outros"
    assert plans[0].tag == "RARO TESTE"
    assert plans[0].kind == "other"


def test_a_repeated_place_uses_the_frequent_detail() -> None:
    """Three place prefixes and a frequent detail become a trip tag."""
    frequent = tuple(("Despesas Casa", "TIPO TESTE") for _step in range(5))
    places = tuple(("Despesas Casa", "GRUPO TESTE - TIPO TESTE") for _step in range(3))
    plans = {item.label: item for item in plan_labels((*frequent, *places))}
    trip = plans["GRUPO TESTE - TIPO TESTE"]
    assert trip.subcategory == "TIPO TESTE"
    assert trip.tag == "GRUPO TESTE"
    assert trip.kind == "trip"


def test_two_place_rows_stay_rare() -> None:
    """Two prefixes are not a trip, so the whole detail is the tag."""
    frequent = tuple(("Despesas Casa", "TIPO TESTE") for _step in range(5))
    places = tuple(("Despesas Casa", "GRUPO TESTE - TIPO TESTE") for _step in range(2))
    plans = {item.label: item for item in plan_labels((*frequent, *places))}
    rare = plans["GRUPO TESTE - TIPO TESTE"]
    assert rare.subcategory == "Outros"
    assert rare.tag == "GRUPO TESTE - TIPO TESTE"


def test_a_frequent_place_without_a_known_detail_stays_whole() -> None:
    """Five split rows whose right side is not a subcategory stay one label."""
    plans = plan_labels(tuple(("Despesas Casa", "LUGAR - RARO") for _step in range(5)))
    assert plans[0].subcategory == "LUGAR - RARO"
    assert plans[0].tag is None


def test_categories_are_planned_independently() -> None:
    """The same detail in another category is its own proposal."""
    pairs = (
        ("Despesas Casa", "RARO TESTE"),
        ("Despesas Carro", "RARO TESTE"),
    )
    plans = plan_labels(pairs)
    assert len(plans) == 2
    assert plans[0].category == "Despesas Carro"
    assert plans[1].category == "Despesas Casa"


def test_no_details_propose_nothing() -> None:
    """An empty list has no proposals."""
    assert not plan_labels(())


def test_category_names_skip_a_blank_spend_category() -> None:
    """Cash and card rows contribute a category only when they have one."""
    book = _book(
        levantamento=(
            _spend("Despesas Casa"),
            _spend(None),
        ),
        cartao=(_spend("Despesas Carro"),),
    )
    assert category_names(book) == ("Despesas Carro", "Despesas Casa")


def test_an_account_route_is_not_a_category() -> None:
    """A Cetelem or Plutus cash label routes an account and is not a taxonomy name."""
    book = _book(
        levantamento=(
            _spend("Cetelem - 01"),
            _spend("Plutus - 01"),
            _spend("Despesas Casa"),
        ),
        cartao=(),
    )
    assert category_names(book) == ("Despesas Casa",)


def test_empty_spend_tables_add_no_category() -> None:
    """A bank row is enough when the other tables are empty."""
    book = _book(levantamento=(), cartao=())
    assert category_names(book) == ("Despesas Casa",)


def test_missing_categories_are_sorted() -> None:
    """A seeded name is kept and an unknown name is returned."""
    missing = missing_categories({"Despesas Casa"}, ("Despesas Casa", "Despesas Fantasma"))
    assert missing == ("Despesas Fantasma",)


def test_unknown_scopes_keep_their_order() -> None:
    """Joint and personal labels are known. Another label is not."""
    assert unknown_scopes(("Conjunta", "Ambito teste")) == ("Ambito teste",)


def test_held_back_counts_days_after_the_cutoff() -> None:
    """Days on the cutoff stay. Later days count. No cutoff counts nothing."""
    days = (date(2024, 1, 1), date(2024, 1, 2))
    assert held_back(days, None) == 0
    assert held_back(days, date(2024, 1, 1)) == 1
    assert held_back(days, date(2024, 1, 2)) == 0


def _book(
    levantamento: tuple[LegacySpendRow, ...],
    cartao: tuple[LegacySpendRow, ...],
) -> LegacyWorkbook:
    """Return a workbook with one bank row and the given spend rows.

    Returns:
        The workbook.
    """
    return LegacyWorkbook(
        conta=[_conta()],
        levantamento=list(levantamento),
        cartao=list(cartao),
        cashback=[],
        adjustments=[],
        scopes=[],
        anomalies=[],
    )


def _conta() -> LegacyContaRow:
    """Return one bank row.

    Returns:
        The row.
    """
    return LegacyContaRow(
        description="COMPRA LOJA TESTE",
        scope="Conjunta",
        category="Despesas Casa",
        detail="TIPO TESTE",
        booking_date=date(2024, 1, 2),
        value_date=date(2024, 1, 3),
        amount_minor=-150,
        row_no=1,
    )


def _spend(category: str | None) -> LegacySpendRow:
    """Return one cash or card row.

    Returns:
        The row.
    """
    return LegacySpendRow(
        row_no=1,
        booking_date=date(2024, 1, 5),
        description="COMPRA LOJA TESTE",
        amount_minor=-150,
        category=category,
    )
