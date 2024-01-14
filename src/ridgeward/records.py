"""Shared record plumbing for domain modules.

One home for the patterns every entity area needs: fetch-by-code with a
typed not-found error, duplicate-code refusal, state-machine transition
checks, and row-to-dict mapping. Domain modules keep their literal SQL
and their rules; only the repeated mechanics live here.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from ridgeward import timeutil, validation
from ridgeward.errors import (
    ValidationError,
)

if TYPE_CHECKING:
    from ridgeward.store import Store

from ridgeward.records_core import _IDENTIFIER
from ridgeward.records_core import Connection as Connection
from ridgeward.records_core import Row as Row
from ridgeward.records_core import dict_list as dict_list
from ridgeward.records_core import dict_value as dict_value
from ridgeward.records_core import ensure_code_available as ensure_code_available
from ridgeward.records_core import fetch_by_code as fetch_by_code
from ridgeward.records_core import int_dict as int_dict
from ridgeward.records_core import record_id as record_id
from ridgeward.records_core import require_identifier as require_identifier
from ridgeward.records_core import require_status as require_status
from ridgeward.records_core import require_transition as require_transition
from ridgeward.records_core import row_dict as row_dict
from ridgeward.records_core import row_mapper as row_mapper
from ridgeward.records_core import set_value as set_value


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


def require_status_change(record: Mapping[str, object], status: str, label: str) -> None:
    """Refuse a status command that would change nothing.

    Every register status command states the same refusal -- the
    record is already in the requested status -- so the wording and
    the ``no_changes`` code live here once.
    """
    if record["status"] == status:
        raise ValidationError(f"{label} {record['code']} is already {status}", code="no_changes")


def apply_status(
    store: Store,
    actor: str,
    table: str,
    entity: str,
    record: Mapping[str, object],
    status: str,
) -> None:
    """Move one coded row to ``status`` and audit the move.

    The table name comes only from literal call sites and is
    checked as a plain identifier; every value travels as a bound
    parameter. The audit detail is the shape every status command
    already wrote: code, from, and to. Runs inside the caller's
    write transaction.
    """
    require_identifier(table, "table")
    store.execute_audited(
        actor,
        "status",
        entity,
        record_id(record),
        f"UPDATE {table} SET status = ?, updated_at = ? WHERE id = ?",
        (status, timeutil.now_stamp(), record["id"]),
        {"code": record["code"], "from": record["status"], "to": status},
    )


def status_guard(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    status: str,
    label: str,
    code: str,
) -> Callable[[sqlite3.Connection, str], dict[str, object]]:
    """A fetch-by-code guard refusing records not in ``status``."""

    def guard(conn: sqlite3.Connection, record_code: str) -> dict[str, object]:
        record = getter(conn, record_code)
        require_status(record, status, label, code)
        return record

    return guard


def status_setter(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    statuses: tuple[str, ...],
    table: str,
    entity: str,
    label: str,
    *,
    transitions: Mapping[str, tuple[str, ...]] | None = None,
    guard: Callable[[Store, dict[str, object], str], None] | None = None,
) -> Callable[[Store, str, str, str], dict[str, object]]:
    """A status command: clean, fetch, check the move, apply, refetch.

    Without a transition table the move must merely change the
    status; guards run after that check, inside the transaction.
    """

    def set_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
        clean_status = validation.require_choice(status, "status", statuses)
        with store.write_transaction():
            record = getter(store.conn, code)
            if transitions is not None:
                require_transition(transitions, record, clean_status, label)
            else:
                require_status_change(record, clean_status, label)
            if guard is not None:
                guard(store, record, clean_status)
            apply_status(store, actor, table, entity, record, clean_status)
        return getter(store.conn, code)

    return set_status


def apply_updates(
    store: Store,
    actor: str,
    table: str,
    entity: str,
    record: dict[str, object],
    updates: dict[str, object],
) -> None:
    """Apply a validated field update with audit, refusing no-ops.

    Column names come only from the caller's fixed update dict, never
    from user input, and are identifier-checked with the table
    name; values stay bound parameters.
    """
    require_identifier(table, "table")
    for key in updates:
        require_identifier(key)
    if not updates:
        raise ValidationError("nothing to update", code="no_changes")
    if all(record[key] == value for key, value in updates.items()):
        raise ValidationError(
            f"{entity} {record['code']} already has those values", code="no_changes"
        )
    audited_update(
        store,
        actor,
        table=table,
        entity=entity,
        record=record,
        updates=updates,
        detail={"code": record["code"], "fields": sorted(updates)},
    )


def audited_update(
    store: Store,
    actor: str,
    record: dict[str, object],
    updates: dict[str, object],
    detail: dict[str, object],
    action: str = "update",
    *,
    table: str,
    entity: str,
) -> None:
    """One audited field update that always lands.

    Unlike ``apply_updates`` there is no no-op refusal: the
    caller has already earned the change (a repriced booking, a
    completed milestone, a guest transition), and the audit
    detail states the figures that matter beside the field
    list. Column names come only from the caller's fixed update
    dict, never from user input; values stay bound parameters.
    """
    require_identifier(table, "table")
    for key in updates:
        require_identifier(key)
    assignments = ", ".join(f"{key} = ?" for key in updates)
    store.execute_audited(
        actor,
        action,
        entity,
        record_id(record),
        f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ?",
        (*updates.values(), timeutil.now_stamp(), record_id(record)),
        detail,
    )


def append_note(existing: object, note: str) -> str:
    """A record's notes with one more line appended, if given.

    Status moves on missions, evacuations, and searches all keep
    a running note log on the record; the append rule -- newline
    between, no leading blank on an empty log -- lives here.
    """
    current = str(existing or "")
    if not note:
        return current
    return f"{current}\n{note}".strip() if current else note
