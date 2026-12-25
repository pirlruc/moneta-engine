"""The type table and the merchant key."""

import pytest

from moneta_contracts.enums import TxnType
from moneta_ingest.normalize import Alias, classify_type, description_norm, merchant_key

_CASES = (
    ("DEV. COMPRA LOJA", -1, TxnType.REFUND),
    ("DEV COMPRA LOJA", -1, TxnType.REFUND),
    ("ANUL. COMPRA LOJA", -1, TxnType.REFUND),
    ("COMPRA LOJA", -1, TxnType.PURCHASE),
    ("DD 123", -1, TxnType.DIRECT_DEBIT),
    ("COBRANCA DD-X", -1, TxnType.DIRECT_DEBIT),
    ("LEV ATM", -1, TxnType.WITHDRAWAL),
    ("TRF. ATM 1", -1, TxnType.WITHDRAWAL),
    ("TAXA DE CONVERSAO", -1, TxnType.FX_FEE),
    ("IMPOSTO DO SELO SOBRE TAXA DE CONVERSAO", -1, TxnType.FX_FEE),
    ("TAXA PROCESSAMENTO INTERNACIONAL EXTRA", -1, TxnType.FX_FEE),
    ("TAXA MANUTENCAO", -1, TxnType.FEE),
    ("COMISSAO CONTA", -1, TxnType.FEE),
    ("PAG. IMPOSTOS IRS", -1, TxnType.TAX),
    ("X PAG-ESTADO Y", -1, TxnType.TAX),
    ("PAGAM.SEG.SOCIAL", -1, TxnType.SOCIAL_SECURITY),
    ("PAG. SERV EDP", -1, TxnType.BILL_PAYMENT),
    ("PAGSERV EDP", -1, TxnType.BILL_PAYMENT),
    ("NET-SUB.FUNDOS", -1, TxnType.INVESTMENT),
    ("TRF IMEDIATA P/ JOAO", -1, TxnType.TRANSFER_OUT),
    ("TRF A CREDITO SEPA+ JOAO", -1, TxnType.TRANSFER_OUT),
    ("TRANSF IMED DE JOAO", 1, TxnType.TRANSFER_IN),
    ("TRF SEPA DE JOAO", 1, TxnType.TRANSFER_IN),
    ("TRF A CREDITO SEPA+ JOAO", 1, TxnType.TRANSFER_IN),
    ("TRF A CREDITO SEPA+ JOAO", 0, TxnType.OTHER),
    ("MERCADO", -1, TxnType.OTHER),
)


@pytest.mark.parametrize(("raw", "amount", "kind"), _CASES)
def test_type_table(raw: str, amount: int, kind: TxnType) -> None:
    """The first matching prefix wins, and a transfer also checks the sign."""
    assert classify_type(description_norm(raw), amount) is kind


def test_accents_and_nbsp_fold() -> None:
    """Accents and a non-breaking space disappear, and folding again is stable."""
    folded = description_norm("Café\xa0São")
    assert folded == "CAFE SAO"
    assert description_norm(folded) == folded


def test_purchase_keeps_three_merchant_tokens() -> None:
    """A card token and the city are dropped from the merchant key."""
    key, reference = merchant_key(
        description_norm("COMPRA 1234567.04 LOJA TESTE A LISB"),
        TxnType.PURCHASE,
        -1,
    )
    assert key == "LOJA TESTE A"
    assert reference is None


def test_alias_replaces_the_merchant() -> None:
    """A glob alias replaces the cleaned text before the three-token cut."""
    alias = Alias("loja teste*", is_regex=False, canonical="Loja Teste", priority=1)
    key, _reference = merchant_key(
        description_norm("COMPRA 1234567.04 LOJA TESTE A LISB"),
        TxnType.PURCHASE,
        -1,
        (alias,),
    )
    assert key == "LOJA TESTE"


def test_higher_priority_alias_wins() -> None:
    """The larger priority replaces the merchant."""
    low = Alias("LOJA*", is_regex=False, canonical="LOW", priority=1)
    high = Alias("LOJA*", is_regex=False, canonical="HIGH", priority=5)
    key, _reference = merchant_key("LOJA TESTE", TxnType.OTHER, -1, (low, high))
    assert key == "HIGH"


def test_regex_alias_and_a_bad_pattern() -> None:
    """A short regex can rename a merchant, and a bad one is ignored."""
    good = Alias(r"LOJA \w+", is_regex=True, canonical="Canon", priority=2)
    bad = Alias("[", is_regex=True, canonical="NO", priority=9)
    huge = Alias("A" * 201, is_regex=True, canonical="NO", priority=8)
    key, _reference = merchant_key("LOJA TESTE", TxnType.OTHER, -1, (bad, huge, good))
    assert key == "CANON"


def test_bank_tokens_drop_out_of_the_key() -> None:
    """A mandate, a mixed token, and a company suffix are not the merchant."""
    key, reference = merchant_key(
        "COMPRA LOJA NW1LG7HF UNIPESSOAL LDA-123456",
        TxnType.PURCHASE,
        -1,
    )
    assert key == "LOJA"
    assert reference is None


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("LOJA S.A.", "LOJA"),
        ("LOJA SA LDA", "LOJA"),
        ("LOJA UNIPESSOAL RESTO DA LINHA", "LOJA"),
        ("LOJA LDA NORTE", "LOJA LDA NORTE"),
        ("LOJA SAL", "LOJA SAL"),
        ("LDA", "LDA"),
        ("LOJA" + " UNIPESSOAL" * 5000, "LOJA"),
    ],
)
def test_only_a_legal_form_at_the_end_is_dropped(text: str, key: str) -> None:
    """The first token is a name, and a legal form in the middle belongs to the name."""
    assert merchant_key(text, TxnType.OTHER, -1) == (key, None)


def test_a_later_prefix_of_the_same_type_is_removed() -> None:
    """A refund matched by the second prefix still drops that prefix."""
    key, reference = merchant_key("ANUL. LOJA", TxnType.REFUND, -1)
    assert key == "LOJA"
    assert reference is None


def test_sepa_reference_is_kept_apart() -> None:
    """The text after the SEPA separator is a reference, not part of the key."""
    key, reference = merchant_key(
        description_norm("TRF SEPA DE LOJA - REF12345"),
        TxnType.TRANSFER_IN,
        1,
    )
    assert key == "LOJA"
    assert reference == "REF12345"
