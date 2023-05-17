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

if TYPE_CHECKING:
    from ridgeward.store import Store

# Connection/Row aliases so domain modules need no sqlite3 import
# for annotations alone.
Connection = sqlite3.Connection
Row = sqlite3.Row

# Column identifiers interpolated into filtered_rows SQL must be plain
# (optionally table-qualified) names from literal call sites.
_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?")

# Coded tables of the newest areas, named once: the metrics
# allowlist in observability splices these same tuples instead of
# restating every table name a second time.
DINING_CODE_TABLES = (
    "dining_venues",
    "dining_menus",
    "dining_items",
    "dining_reservations",
    "dining_tabs",
    "dining_ingredients",
)
TOUR_CODE_TABLES = (
    "tour_products",
    "tour_departures",
    "tour_bookings",
    "tour_incidents",
)
KIDS_CODE_TABLES = (
    "kids_rooms",
    "kids_programmes",
    "kids_enrolments",
    "kids_incidents",
)
SPA_CODE_TABLES = (
    "spa_rooms",
    "spa_treatments",
    "spa_therapists",
    "spa_shifts",
    "spa_packages",
    "spa_bookings",
)
LODGE_CODE_TABLES = (
    "lodge_properties",
    "lodge_room_types",
    "lodge_rooms",
    "lodge_rate_seasons",
    "lodge_reservations",
    "lodge_housekeeping_tasks",
)
BANQUET_CODE_TABLES = (
    "banquet_spaces",
    "banquet_packages",
    "banquet_coordinators",
    "banquet_bookings",
    "banquet_milestones",
)
LOYALTY_CODE_TABLES = (
    "loyalty_tiers",
    "loyalty_members",
    "loyalty_rewards",
    "loyalty_campaigns",
    "loyalty_earns",
    "loyalty_redemptions",
)
FLEET_CODE_TABLES = (
    "fleet_service_schedules",
    "fleet_work_orders",
    "fleet_inspections",
    "fleet_licences",
    "fleet_operator_assignments",
)

# Tables whose rows carry a unique human code. Identifiers cannot be bound
# parameters, so the table name is checked against this closed allowlist.
CODE_TABLES = frozenset(
    {
        "members",
        "zones",
        "shifts",
        "incidents",
        "equipment",
        "teams",
        "dispatch_assignments",
        "mutual_aid_requests",
        "patients",
        "control_paths",
        "control_missions",
        "material_stock",
        "evacuation_plans",
        "evacuation_events",
        "search_operations",
        "search_areas",
        "courses",
        "course_sessions",
        "weather_stations",
        "snow_pits",
        "grooming_runs",
        "vehicles",
        "radio_channels",
        "rate_cards",
        "invoices",
        "volunteers",
        "safety_campaigns",
        "signs",
        "command_posts",
        "resource_orders",
        "landing_zones",
        "flight_requests",
        "trailheads",
        "backcountry_permits",
        "forecast_regions",
        "forecast_bulletins",
        "coverage_requirements",
        "schedule_plans",
        "assets",
        "purchase_orders",
        "recall_notices",
        "warranty_claims",
        "boundary_segments",
        "boundary_repairs",
        "terrain_features",
        "feature_closures",
        "debriefs",
        "debrief_actions",
        "stand_downs",
        "snow_guns",
        "snow_sources",
        "snow_windows",
        "snow_runs",
        "snow_service_tasks",
        "facilities",
        "building_systems",
        "contractors",
        "work_orders",
        "facility_inspections",
        "k9_dogs",
        "k9_deployments",
        "ticket_products",
        "ticket_gates",
        "ticket_passes",
        "lifts",
        "lift_defects",
        "school_instructors",
        "lesson_products",
        "lesson_bookings",
        "rental_items",
        "rentals",
        "events",
        "event_entries",
        "event_protests",
        "guest_lost_items",
        "guest_feedback",
        "guest_access_requests",
        "guest_groups",
        "dining_venues",
        "dining_menus",
        "dining_items",
        "dining_reservations",
        "dining_tabs",
        "dining_ingredients",
        "parking_lots",
        "parking_permits",
        "parking_entries",
        "shuttle_routes",
        "shuttle_stops",
        "shuttle_schedules",
        "shuttle_runs",
        "parking_incidents",
        "retail_shops",
        "retail_products",
        "retail_sales",
        "retail_returns",
        "retail_suppliers",
        "retail_purchase_orders",
        *DINING_CODE_TABLES,
        *TOUR_CODE_TABLES,
        *KIDS_CODE_TABLES,
        *SPA_CODE_TABLES,
        *FLEET_CODE_TABLES,
        *LODGE_CODE_TABLES,
        *BANQUET_CODE_TABLES,
        *LOYALTY_CODE_TABLES,
    }
)


def row_dict(row: sqlite3.Row, fields: tuple[str, ...]) -> dict[str, object]:
    return {field: row[field] for field in fields}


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
        if not _IDENTIFIER.fullmatch(column):
            raise ValidationError(f"invalid column identifier {column!r}", code="invalid_field")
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


def int_dict(value: object, label: str) -> dict[str, int]:
    """A nested string-to-int mapping, checked instead of asserted."""
    if not isinstance(value, dict):
        raise EnvironmentError_(f"internal record shape broken: {label} is not a mapping")
    return {str(key): int(str(item)) for key, item in value.items()}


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
    if not _IDENTIFIER.fullmatch(table):
        raise ValidationError(f"invalid table identifier {table!r}", code="invalid_table")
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
