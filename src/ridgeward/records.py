"""Shared record plumbing for domain modules.

One home for the patterns every entity area needs: fetch-by-code with a
typed not-found error, duplicate-code refusal, state-machine transition
checks, and row-to-dict mapping. Domain modules keep their literal SQL
and their rules; only the repeated mechanics live here.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from ridgeward import timeutil, validation
from ridgeward.errors import (
    ConflictError,
    DuplicateError,
    EnvironmentError_,
    NotFoundError,
    StateTransitionError,
    ValidationError,
)
from ridgeward.records_tables import CODE_TABLES

if TYPE_CHECKING:
    from ridgeward.store import Store

# Connection/Row aliases so domain modules need no sqlite3 import
# for annotations alone.
Connection = sqlite3.Connection
Row = sqlite3.Row

# Identifiers interpolated into SQL must be plain (optionally
# table-qualified) names from literal call sites; values are always
# bound parameters. Every helper that splices a table or column
# name into SQL text checks it through require_identifier first.
_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?")


def require_identifier(value: str, label: str = "column") -> str:
    """A plain SQL identifier, or a loud refusal before SQL is built.

    Table and column names cannot be bound parameters, so only
    literal call-site identifiers of the plain-name shape may enter
    SQL text; punctuation, quotes, or whitespace are refused.
    """
    if not _IDENTIFIER.fullmatch(value):
        code = "invalid_table" if label == "table" else "invalid_field"
        raise ValidationError(f"invalid {label} identifier {value!r}", code=code)
    return value


def row_dict(row: sqlite3.Row, fields: tuple[str, ...]) -> dict[str, object]:
    return {field: row[field] for field in fields}


def row_mapper(fields: tuple[str, ...]) -> Callable[[sqlite3.Row], dict[str, object]]:
    """A row-to-record mapper over one declared field list."""

    def mapper(row: sqlite3.Row) -> dict[str, object]:
        return row_dict(row, fields)

    return mapper


def record_id(record: Mapping[str, object]) -> int:
    """The integer id of a record dict, without stringly-typed call sites."""
    return int(str(record["id"]))


def fetch_by_code(
    conn: sqlite3.Connection, select_sql: str, code: str, label: str, error_code: str
) -> sqlite3.Row:
    """Run a literal ``... WHERE <alias>.code = ?`` select or raise not-found."""
    normalized = validation.require_code(code, f"{label} code")
    row: sqlite3.Row | None = conn.execute(select_sql, (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(f"no {label} with code {normalized}", code=error_code)
    return row


def ensure_code_available(
    conn: sqlite3.Connection, table: str, code: str, label: str, error_code: str
) -> None:
    """Refuse a human code that is already taken in ``table``."""
    if table not in CODE_TABLES:
        raise ValidationError(f"table {table!r} has no code column", code="invalid_table")
    existing = conn.execute(f"SELECT id FROM {table} WHERE code = ?", (code,)).fetchone()
    if existing is not None:
        raise DuplicateError(f"{label} code {code} already exists", code=error_code)


def require_transition(
    transitions: Mapping[str, tuple[str, ...]],
    current: Mapping[str, object] | str,
    new_status: str,
    label: str,
    code: str | None = None,
) -> None:
    """Refuse a state-machine move the transition table does not allow.

    The current state may be stated as the record itself, whose
    status and code name the refusal, or as the bare status with
    the code beside it.
    """
    if not isinstance(current, str):
        code = str(current["code"]) if code is None else code
        current = str(current["status"])
    allowed = transitions[current]
    if new_status not in allowed:
        raise StateTransitionError(
            f"{label} {code} cannot move from {current} to {new_status}; "
            f"allowed: {', '.join(allowed) or 'none (terminal)'}"
        )


def require_status(
    record: dict[str, object],
    status: str,
    label: str,
    code: str | None = None,
    *,
    item: object = None,
    field: str = "status",
) -> None:
    """Refuse work on a record that is not in the required state.

    The refusal names the record by its code unless the caller
    states the identifier it was addressed by. A named code
    raises the coded conflict; without one the refusal is a
    plain state-transition error, as the parking guards state.
    """
    if record[field] != status:
        named = record["code"] if item is None else item
        message = f"{label} {named} is {record[field]}, not {status}"
        if code is None:
            raise StateTransitionError(message)
        raise ConflictError(message, code=code)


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


def dict_list(value: object, label: str) -> list[dict[str, object]]:
    """A nested record list, checked instead of asserted.

    Domain dicts carry nested rows as ``object``; production code must
    not narrow that with ``assert`` (it vanishes under ``python -O``),
    so the shape is verified and a violation is a loud environment
    error rather than a silent skip.
    """
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise EnvironmentError_(f"internal record shape broken: {label} is not a list of records")
    return value


def dict_value(value: object, label: str) -> dict[str, object]:
    """A nested record mapping, checked instead of asserted.

    Same rule as dict_list; the mapping itself is returned, so
    callers mutating it still mutate the record they read it from.
    """
    if not isinstance(value, dict):
        raise EnvironmentError_(f"internal record shape broken: {label} is not a mapping")
    return value


def set_value(value: object, label: str) -> set[object]:
    """A nested set, checked instead of asserted, like dict_value."""
    if not isinstance(value, set):
        raise EnvironmentError_(f"internal record shape broken: {label} is not a set")
    return value


def int_dict(value: object, label: str) -> dict[str, int]:
    """A nested string-to-int mapping, checked instead of asserted."""
    return {str(key): int(str(item)) for key, item in dict_value(value, label).items()}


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
    *,
    table: str,
    entity: str,
    record: dict[str, object],
    updates: dict[str, object],
    detail: dict[str, object],
    action: str = "update",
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
