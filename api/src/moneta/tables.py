"""Pass many values to the database as one table, so that one query answers for all of them."""

from collections.abc import Sequence

from sqlalchemy import (
    ARRAY,
    BigInteger,
    BindParameter,
    Boolean,
    ColumnClause,
    Date,
    Integer,
    Text,
    bindparam,
    column,
    func,
)
from sqlalchemy.sql.selectable import TableValuedAlias

_Kind = type[BigInteger] | type[Boolean] | type[Date] | type[Integer] | type[Text]
Column = tuple[str, _Kind, Sequence[object]]


def table_of(columns: Sequence[Column], name: str) -> TableValuedAlias:
    """Join equally long columns into a table.

    Args:
        columns: The name, type, and values of each column.
        name: The name of the table in the query.

    Returns:
        The table.
    """
    arrays: list[BindParameter[object]] = [
        bindparam(f"{name}_{key}", values, ARRAY(kind)) for key, kind, values in columns
    ]
    named: list[ColumnClause[object]] = [column(key, kind) for key, kind, _ in columns]
    return func.unnest(*arrays).table_valued(*named).render_derived(name=name)
