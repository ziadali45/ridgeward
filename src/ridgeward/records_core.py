"""Record primitives: identifiers, row shapes, fetch and state checks.

The lowest record layer. Every other record helper and every domain
module builds on these: plain-identifier checking before a table or
column name enters SQL text, row-to-dict mapping, fetch-by-code with
a typed not-found error, duplicate-code refusal, state-machine
transition checks, and the checked narrowing of nested record shapes.
``records`` re-exports these names, so call sites keep one namespace.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Mapping

from ridgeward import validation
from ridgeward.errors import (
    ConflictError,
    DuplicateError,
    EnvironmentError_,
    NotFoundError,
    StateTransitionError,
    ValidationError,
)
from ridgeward.records_tables import CODE_TABLES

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


def field_tuple(text: str) -> tuple[str, ...]:
    """The field names one register declares, in declaration order.

    Registers state their row shape once as a space-separated list;
    this is the one place that list becomes the tuple row_dict and
    the listing mechanics consume.
    """
    return tuple(text.split())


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


def int_field(record: Mapping[str, object], field: str) -> int:
    """One integer field of a record dict, without stringly call sites."""
    return int(str(record[field]))


def row_totals(
    rows: list[dict[str, object]], fields: tuple[str, ...]
) -> dict[str, int]:
    """Each named integer figure summed over record rows, exactly."""
    return {field: sum(int_field(row, field) for row in rows) for field in fields}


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
