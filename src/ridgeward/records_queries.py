"""Record queries: inserts, filtered lists, and getter factories.

The read/write query mechanics domain registers share: literal-SQL
insert returning the new id, fetch-and-map lists, the optional-filter
list shape, and the get-by-code / parent-id filter factories. SQL and
filters stay literal at call sites; only the repeated mechanics live
here, on top of ``records_core``. ``records`` re-exports these names.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward.errors import ValidationError
from ridgeward.records_core import (
    _IDENTIFIER,
    fetch_by_code,
    record_id,
    require_identifier,
    row_dict,
)


def insert(conn: sqlite3.Connection, sql: str, values: tuple[object, ...]) -> int:
    """Run a literal INSERT and return the new row id.

    The SQL stays literal at the call site; only the cursor/lastrowid
    mechanics every create path repeated live here.
    """
    cursor = conn.execute(sql, values)
    return int(cursor.lastrowid or 0)


def list_rows(
    conn: sqlite3.Connection, sql: str, values: tuple[object, ...], fields: tuple[str, ...]
) -> list[dict[str, object]]:
    """Run a literal SELECT and map every row to a field dict.

    List endpoints all share this fetch-and-map tail; their SQL and
    filters stay literal and explicit at the call site.
    """
    rows = conn.execute(sql, values).fetchall()
    return [row_dict(row, fields) for row in rows]


def filtered_rows(
    conn: sqlite3.Connection,
    select_sql: str,
    fields: tuple[str, ...],
    equals: tuple[tuple[str, object], ...],
    *,
    search_pattern: str | None = None,
    search_columns: tuple[str, ...] = ("p.code", "p.name"),
    order_by: str = "p.code",
    mapper: Callable[[sqlite3.Row], dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    """List rows with optional equality filters and a name search.

    Register lists all share the ``(? IS NULL OR column = ?)`` filter
    shape; columns are literal identifiers from the call site, values
    stay bound parameters.
    """
    for column in [name for name, _ in equals] + list(search_columns):
        require_identifier(column)
    for term in order_by.split(","):
        parts = term.strip().split()
        if (
            not parts
            or not _IDENTIFIER.fullmatch(parts[0])
            or parts[1:]
            not in (
                [],
                ["ASC"],
                ["DESC"],
                ["IS", "NULL"],
            )
        ):
            raise ValidationError(f"invalid order term {term!r}", code="invalid_field")
    clauses = [f"(? IS NULL OR {column} = ?)" for column, _ in equals]
    values: list[object] = []
    for _, value in equals:
        values.extend((value, value))
    if search_columns:
        likes = " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in search_columns)
        clauses.append(f"(? IS NULL OR {likes})")
        values.extend([search_pattern] * (1 + len(search_columns)))
    sql = select_sql + "WHERE " + " AND ".join(clauses) + f" ORDER BY {order_by}"
    if mapper is None:
        return list_rows(conn, sql, tuple(values), fields)
    return [mapper(row) for row in conn.execute(sql, tuple(values)).fetchall()]


def code_getter(
    select_sql: str, fields: tuple[str, ...], label: str, error_code: str
) -> Callable[[sqlite3.Connection, str], dict[str, object]]:
    """Build a get-by-code function from a literal select and field list.

    Every entity area needs the same fetch-or-refuse shape; the SQL,
    fields, label, and error code stay explicit at the definition site.
    """

    def get(conn: sqlite3.Connection, code: str) -> dict[str, object]:
        row = fetch_by_code(conn, select_sql, code, label, error_code)
        return row_dict(row, fields)

    return get


def id_filter(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
) -> Callable[[sqlite3.Connection, object], object]:
    """A list filter resolving an optional parent code to its id.

    Listing specs state the parent getter once; an absent code
    filters nothing, a stated code must exist.
    """

    def resolve(conn: sqlite3.Connection, value: object) -> object:
        return record_id(getter(conn, str(value))) if value else None

    return resolve
