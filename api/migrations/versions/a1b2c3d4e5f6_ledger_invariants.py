"""Add the allocation sum trigger, the ruleset counter, and the empty-install taxonomy.

Revision ID: a1b2c3d4e5f6
Revises: 6f7309e2473b
Create Date: 2026-12-06 18:20:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "6f7309e2473b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SUM = """
CREATE FUNCTION allocation_sum_matches() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  target uuid;
  total bigint;
  expected bigint;
  n int;
BEGIN
  target := COALESCE(NEW.txn_id, OLD.txn_id);
  SELECT count(*), COALESCE(sum(amount_minor), 0) INTO n, total
  FROM allocation WHERE txn_id = target;
  IF n = 0 THEN
    RETURN NULL;
  END IF;
  SELECT amount_minor INTO expected FROM txn WHERE id = target;
  IF total IS DISTINCT FROM expected THEN
    RAISE EXCEPTION 'allocation_sum_mismatch' USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END;
$$
"""

_BUMP = """
CREATE FUNCTION bump_ruleset_version() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  UPDATE setting
  SET value = to_jsonb((value #>> '{}')::int + 1)
  WHERE key = 'ruleset_version';
  RETURN NULL;
END;
$$
"""

_SEED = """
INSERT INTO scope (code, label, kind) VALUES
  ('joint', '{"pt-PT": "Conjunta", "en": "Joint"}'::jsonb, 'joint');

INSERT INTO category (code, label, kind, budget_class, sort, legacy_name) VALUES
  ('casa', '{"pt-PT": "Casa", "en": "Home"}', 'expense', 'fixed', 10, 'Despesas Casa'),
  ('carro', '{"pt-PT": "Carro", "en": "Car"}', 'expense', 'fixed', 20, 'Despesas Carro'),
  ('transportes', '{"pt-PT": "Transportes", "en": "Transport"}', 'expense', 'fixed', 30, 'Despesas Transportes'),
  ('alimentacao', '{"pt-PT": "Alimentação", "en": "Food"}', 'expense', 'fixed', 40, 'Despesas Alimentação'),
  ('saude', '{"pt-PT": "Saúde", "en": "Health"}', 'expense', 'fixed', 50, 'Despesas Saúde'),
  ('child_1', '{"pt-PT": "Filho 1", "en": "Child 1"}', 'expense', 'fixed', 60, NULL),
  ('child_2', '{"pt-PT": "Filho 2", "en": "Child 2"}', 'expense', 'fixed', 70, NULL),
  ('entretenimento', '{"pt-PT": "Entretenimento", "en": "Entertainment"}', 'expense', 'discretionary', 80, 'Despesas Entretenimento'),
  ('informatica', '{"pt-PT": "Informática", "en": "Computing"}', 'expense', 'discretionary', 90, 'Despesas Informática'),
  ('varias', '{"pt-PT": "Várias", "en": "Miscellaneous"}', 'expense', 'discretionary', 100, 'Despesas Várias'),
  ('receitas', '{"pt-PT": "Receitas", "en": "Income"}', 'income', 'none', 110, 'Receitas'),
  ('transferencias', '{"pt-PT": "Transferências", "en": "Transfers"}', 'transfer', 'none', 120, 'Transferências'),
  ('investimentos', '{"pt-PT": "Investimentos", "en": "Investments"}', 'investment', 'none', 130, 'Investimentos'),
  ('cartao_credito', '{"pt-PT": "Cartão de crédito", "en": "Credit card"}', 'settlement', 'none', 140, 'Despesas Cartão Crédito'),
  ('levantamento', '{"pt-PT": "Levantamento", "en": "Cash withdrawal"}', 'withdrawal', 'none', 150, 'Despesas Levantamento');

INSERT INTO setting (key, value) VALUES ('ruleset_version', '0'::jsonb);
"""


def upgrade() -> None:
    """Install the deferred sum check, the ruleset counter, and the seed taxonomy."""
    op.execute(_SUM)
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER allocation_sum_matches
        AFTER INSERT OR UPDATE OR DELETE ON allocation
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION allocation_sum_matches()
        """
    )
    op.execute(_BUMP)
    for table in ("rule", "rule_group", "split_template", "merchant_alias"):
        op.execute(
            f"CREATE TRIGGER {table}_bumps_ruleset "
            f"AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION bump_ruleset_version()"
        )
    op.execute(_SEED)


def downgrade() -> None:
    """Remove the seed, the counter, and the sum check."""
    op.execute(
        "DELETE FROM category WHERE code IN ("
        "'casa', 'carro', 'transportes', 'alimentacao', 'saude', 'child_1', 'child_2', "
        "'entretenimento', 'informatica', 'varias', 'receitas', 'transferencias', "
        "'investimentos', 'cartao_credito', 'levantamento')"
    )
    op.execute("DELETE FROM scope WHERE code = 'joint'")
    op.execute("DELETE FROM setting WHERE key = 'ruleset_version'")
    for table in ("merchant_alias", "split_template", "rule_group", "rule"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_bumps_ruleset ON {table}")
    op.execute("DROP FUNCTION IF EXISTS bump_ruleset_version()")
    op.execute("DROP TRIGGER IF EXISTS allocation_sum_matches ON allocation")
    op.execute("DROP FUNCTION IF EXISTS allocation_sum_matches()")
