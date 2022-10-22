"""The lift register: creation, listing, manual status, corrections.

A new lift lands in ``standby``: it has no check, no inspection, and
no operating day, so its blockers say exactly what it still needs.
Manual status moves follow the transition table and can never enter
or leave ``operating``; returning to standby is also earned, refused
while a critical defect is open or the latest inspection failed.
"""

from __future__ import annotations

import sqlite3

from ridgeward import lifts_common, records, validation, zones
from ridgeward import vocab_lifts as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

get_lift = lifts_common.get_lift

# Register integer fields with their exact bounds, shared by create
# and update so the two paths can never disagree about a limit.
_INT_BOUNDS: dict[str, tuple[int, int]] = {
    "capacity_per_hour": (vocab.MIN_CAPACITY_PER_HOUR, vocab.MAX_CAPACITY_PER_HOUR),
    "length_m": (vocab.MIN_LENGTH_M, vocab.MAX_LENGTH_M),
    "vertical_m": (0, vocab.MAX_VERTICAL_M),
    "carriers": (vocab.MIN_CARRIERS, vocab.MAX_CARRIERS),
    "wind_limit_kmh": (vocab.MIN_WIND_LIMIT_KMH, vocab.MAX_WIND_LIMIT_KMH),
}


def _bounded(field: str, value: int | None) -> int:
    low, high = _INT_BOUNDS[field]
    return validation.require_int(value, field, minimum=low, maximum=high)


def _int_cleaner(field: str) -> validation.Cleaner:
    low, high = _INT_BOUNDS[field]
    return validation.bounded(field, high, low)


def create_lift(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone_code: str,
    kind: str,
    capacity_per_hour: int,
    length_m: int,
    vertical_m: int,
    carriers: int,
    wind_limit_kmh: int = vocab.DEFAULT_WIND_LIMIT_KMH,
    installed_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "lift code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab.LIFT_KINDS)
    numbers = {
        field: _bounded(field, value)
        for field, value in (
            ("capacity_per_hour", capacity_per_hour),
            ("length_m", length_m),
            ("vertical_m", vertical_m),
            ("carriers", carriers),
            ("wind_limit_kmh", wind_limit_kmh),
        )
    }
    if numbers["vertical_m"] > numbers["length_m"]:
        raise ValidationError(
            f"vertical_m {numbers['vertical_m']} cannot exceed length_m {numbers['length_m']}",
            code="vertical_exceeds_length",
        )
    installed = lifts_common.past_date(installed_on, "installed_on")
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "lifts", clean_code, "lift", "duplicate_lift_code"
        )
        store.insert_register(
            actor,
            "lift",
            "INSERT INTO lifts(code, zone_id, name, kind, status, capacity_per_hour, "
            "length_m, vertical_m, carriers, wind_limit_kmh, installed_on, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'standby', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_name,
                clean_kind,
                numbers["capacity_per_hour"],
                numbers["length_m"],
                numbers["vertical_m"],
                numbers["carriers"],
                numbers["wind_limit_kmh"],
                installed.isoformat(),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_lift(store.conn, clean_code)


def list_lifts(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.LIFT_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.LIFT_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        lifts_common.LIFT_SELECT
        + "WHERE (? IS NULL OR l.status = ?) AND (? IS NULL OR l.kind = ?) "
        "AND (? IS NULL OR l.zone_id = ?) "
        "AND (? IS NULL OR l.code LIKE ? ESCAPE '\\' OR l.name LIKE ? ESCAPE '\\') "
        "ORDER BY l.code",
        (clean_status,) * 2 + (clean_kind,) * 2 + (zone_pk,) * 2 + (pattern,) * 3,
    ).fetchall()
    on_day = lifts_common.as_of_date(as_of)
    return [lifts_common.lift_dict(row, on_day) for row in rows]


def set_lift_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.LIFT_STATUSES)
    with store.write_transaction():
        lift = get_lift(store.conn, code)
        records.require_transition(
            vocab.LIFT_TRANSITIONS, str(lift["status"]), clean_status, "lift", str(lift["code"])
        )
        if clean_status == "standby" and int(str(lift["open_critical_defects"])) > 0:
            raise ConflictError(
                f"lift {lift['code']} has an open critical defect and stays in maintenance",
                code="lift_held_by_critical_defect",
            )
        if clean_status == "standby" and lift["inspection_state"] == "failed":
            raise ConflictError(
                f"lift {lift['code']} failed its latest inspection and stays closed",
                code="lift_held_by_failed_inspection",
            )
        if clean_status == "retired" and int(str(lift["open_defects"])) > 0:
            raise ConflictError(
                f"lift {lift['code']} still has open defects; resolve them before retiring",
                code="lift_has_open_defects",
            )
        lifts_common.set_status(store, actor, lift, clean_status, reason="manual")
    return get_lift(store.conn, code)


def update_lift(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    capacity_per_hour: int | None = None,
    carriers: int | None = None,
    wind_limit_kmh: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct register facts; retired is frozen, operating keeps its limits."""
    updates = validation.collect_updates(
        ("name", name, validation.text("name")),
        ("capacity_per_hour", capacity_per_hour, _int_cleaner("capacity_per_hour")),
        ("carriers", carriers, _int_cleaner("carriers")),
        ("wind_limit_kmh", wind_limit_kmh, _int_cleaner("wind_limit_kmh")),
        ("notes", notes, validation.optional("notes")),
    )
    with store.write_transaction():
        lift = get_lift(store.conn, code)
        lifts_common.require_not_retired(lift, "be corrected")
        guarded = {"capacity_per_hour", "carriers", "wind_limit_kmh"} & updates.keys()
        if guarded and lift["status"] == "operating":
            raise ValidationError(
                f"lift {lift['code']} is operating; {', '.join(sorted(guarded))} "
                "cannot change mid-day",
                code="lift_operating",
            )
        lifts_common.apply_updates(
            store, actor, table="lifts", entity="lift", record=lift, updates=updates
        )
    return get_lift(store.conn, code)
