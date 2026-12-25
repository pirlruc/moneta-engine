"""Seed, count, and name the revision of a database for the migration round trip.

The workflow `common-migration` upgrades a database that holds rows from the last release.
It cannot know the tables, so this script reads them from the database itself:

* `seed` writes one row in every table, parents first. A column that must have a value gets one
  that fits its type, or the first value that its CHECK constraint allows.
* `counts` prints the number of rows of every table as JSON.
* `revision` prints the Alembic revision, or nothing when the database is empty.
* `reset` drops and creates the database that DATABASE_URL names.

It runs with the environment of the current tree, whatever tree the migrations come from.
"""

import json
import os
import re
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from graphlib import TopologicalSorter

import psycopg
from psycopg import conninfo, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

# A nullable column that a CHECK constraint needs, and a value that the first allowed one breaks.
FILLED = {("rule", "priority"), ("scope", "member_id")}
_LABEL = {"pt-PT": "Linha", "en": "Row"}
VALUES: dict[tuple[str, str], object] = {
    ("category", "label"): Jsonb(_LABEL),
    ("scope", "kind"): "personal",
    ("scope", "label"): Jsonb(_LABEL),
    ("subcategory", "label"): Jsonb(_LABEL),
}
_ANY = re.compile(r"\((\w+) = ANY \(\(?ARRAY\[\(?'([^']+)'")
_ROOT = uuid.UUID(int=0)
EMPTY = object()
Db = psycopg.Connection[tuple[object, ...]]
_PLAIN: dict[str, object] = {
    "bool": False,
    "bpchar": "EUR",
    "int2": 1,
    "int4": 1,
    "int8": 1,
    "float8": 1.0,
    "bytea": b"\x01",
    "date": date(2026, 1, 1),
    "timestamptz": datetime(2026, 1, 1, tzinfo=UTC),
}


@dataclass(frozen=True)
class Column:
    """A column of the public schema."""

    table: str
    name: str
    kind: str
    required: bool


def address() -> str:
    """Return DATABASE_URL as a libpq address."""
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)


def allowed(definitions: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """Return the first allowed text of each column that a CHECK lists.

    Args:
        definitions: Table and `pg_get_constraintdef` text of every CHECK.

    Returns:
        The text, by table and column.
    """
    found: dict[tuple[str, str], str] = {}
    for table, text in definitions:
        match = _ANY.search(text)
        if match:
            found.setdefault((table, match.group(1)), match.group(2))
    return found


def plain(column: Column) -> object:
    """Return a value that fits the type of the column.

    Args:
        column: The column to fill.

    Returns:
        The value.
    """
    if column.kind in _PLAIN:
        return _PLAIN[column.kind]
    if column.kind == "uuid":
        return uuid.uuid5(_ROOT, f"{column.table}.{column.name}")
    if column.kind == "jsonb":
        return Jsonb({})
    if column.kind.startswith("_"):
        return []
    return f"{column.table}.{column.name}"


def choose(
    column: Column,
    parent: tuple[str, str] | None,
    done: dict[tuple[str, str], object],
    checks: dict[tuple[str, str], str],
) -> object:
    """Return the value of a column, or `EMPTY` when it stays empty.

    Args:
        column: The column to fill.
        parent: Table and column that the column points to, or None.
        done: Values written so far, by table and column.
        checks: First allowed text of each column that a CHECK lists.

    Returns:
        The value, or `EMPTY`.
    """
    key = (column.table, column.name)
    if not (column.required or key in FILLED or key in VALUES):
        return EMPTY
    if parent is not None:
        return done[parent]
    return VALUES[key] if key in VALUES else checks.get(key, plain(column))


def fill(
    table: str,
    columns: list[Column],
    parents: dict[tuple[str, str], tuple[str, str]],
    done: dict[tuple[str, str], object],
    checks: dict[tuple[str, str], str],
) -> dict[str, object]:
    """Return the values of one row.

    Args:
        table: Table to write.
        columns: Every column of the schema.
        parents: Table and column that each foreign key column points to.
        done: Values written so far, by table and column.
        checks: First allowed text of each column that a CHECK lists.

    Returns:
        The value of each column that the row sets.
    """
    row = {}
    for column in columns:
        if column.table != table:
            continue
        value = choose(column, parents.get((table, column.name)), done, checks)
        if value is not EMPTY:
            row[column.name] = value
    return row


def read_columns(connection: Db) -> list[Column]:
    """List the columns of the schema, except the revision table.

    Args:
        connection: Open connection.

    Returns:
        The columns in the order of each table.
    """
    rows = connection.execute(
        "SELECT table_name, column_name, udt_name, is_nullable = 'NO' AND column_default IS NULL "
        "FROM information_schema.columns WHERE table_schema = 'public' "
        "AND table_name <> 'alembic_version' ORDER BY table_name, ordinal_position"
    )
    return [Column(str(r[0]), str(r[1]), str(r[2]), bool(r[3])) for r in rows]


def read_links(connection: Db) -> dict[tuple[str, str], tuple[str, str]]:
    """Map each foreign key column to the column that it points to.

    Args:
        connection: Open connection.

    Returns:
        Table and column of the parent, by table and column of the child.
    """
    rows = connection.execute(
        "SELECT c.conrelid::regclass::text, a.attname, c.confrelid::regclass::text, p.attname "
        "FROM pg_constraint c "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
        "JOIN pg_attribute p ON p.attrelid = c.confrelid AND p.attnum = c.confkey[1] "
        "WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace"
    )
    return {(str(t), str(n)): (str(p), str(k)) for t, n, p, k in rows}


def read_checks(connection: Db) -> dict[tuple[str, str], str]:
    """Return the first allowed text of each column that a CHECK lists."""
    rows = connection.execute(
        "SELECT conrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE contype = 'c' AND connamespace = 'public'::regnamespace"
    )
    return allowed([(str(table), str(text)) for table, text in rows])


def order(parents: dict[tuple[str, str], tuple[str, str]], tables: set[str]) -> list[str]:
    """Return the tables with every parent before its children.

    Args:
        parents: Table and column that each foreign key column points to.
        tables: Every table.

    Returns:
        The tables in the order of writing.
    """
    graph: dict[str, set[str]] = {table: set() for table in tables}
    for (table, _), (parent, _) in parents.items():
        if parent in tables and parent != table:
            graph[table].add(parent)
    return list(TopologicalSorter(graph).static_order())


def insert(connection: Db, table: str, row: dict[str, object]) -> dict[str, object]:
    """Write one row.

    Args:
        connection: Open connection.
        table: Table to write.
        row: Value of each column that the row sets.

    Returns:
        Every value of the row, with the defaults of the database.
    """
    names = sql.SQL(", ").join(sql.Identifier(name) for name in row)
    marks = sql.SQL(", ").join(sql.Placeholder() for _ in row)
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *")
    cursor = connection.cursor(row_factory=dict_row)
    cursor.execute(statement.format(sql.Identifier(table), names, marks), list(row.values()))
    return cursor.fetchone() or {}


def seed(connection: Db) -> None:
    """Write one row in every table, parents first."""
    columns = read_columns(connection)
    parents = read_links(connection)
    checks = read_checks(connection)
    done: dict[tuple[str, str], object] = {}
    # A foreign key that stays empty needs no parent, and only such a key can close a cycle.
    written = {(c.table, c.name) for c in columns if c.required or (c.table, c.name) in FILLED}
    needed = {key: parent for key, parent in parents.items() if key in written}
    for table in order(needed, {column.table for column in columns}):
        written_row = insert(connection, table, fill(table, columns, parents, done, checks))
        done |= {(table, name): value for name, value in written_row.items()}


def total(connection: Db, table: str) -> int:
    """Return the number of rows of a table."""
    row = connection.execute(
        sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
    ).fetchone()
    return row[0] if row and isinstance(row[0], int) else 0


def counts(connection: Db) -> dict[str, int]:
    """Return the number of rows of every table, except the revision table."""
    names = sorted({column.table for column in read_columns(connection)})
    return {name: total(connection, name) for name in names}


def revision(connection: Db) -> str:
    """Return the Alembic revision, or an empty string when the database has none."""
    found = connection.execute("SELECT to_regclass('public.alembic_version')").fetchone()
    if not found or found[0] is None:
        return ""
    row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    return str(row[0]) if row else ""


def reset(name: str) -> None:
    """Drop and create a database, and leave the other databases of the server alone.

    Args:
        name: Database that DATABASE_URL names.
    """
    admin = conninfo.make_conninfo(address(), dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as connection:
        for step in ("DROP DATABASE IF EXISTS {} WITH (FORCE)", "CREATE DATABASE {}"):
            connection.execute(sql.SQL(step).format(sql.Identifier(name)))


def main(argv: list[str]) -> int:
    """Run one command and return the exit status.

    Args:
        argv: The command: seed, counts, revision, or reset.

    Returns:
        0 when the command ran, 2 for a wrong command.
    """
    command = argv[0] if len(argv) == 1 else ""
    if command == "reset":
        reset(str(conninfo.conninfo_to_dict(address())["dbname"]))
        return 0
    runs = {"seed": seed, "counts": counts, "revision": revision}
    if command not in runs:
        print("usage: migration_rows.py seed|counts|revision|reset", file=sys.stderr)
        return 2
    with psycopg.connect(address()) as connection:
        result = runs[command](connection)
    if command == "counts":
        print(json.dumps(result))
    elif command == "revision":
        print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
