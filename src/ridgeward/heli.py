"""Helicopter operations: landing zones and flight requests.

A flight request records the observed weather at decision time;
approval refuses loudly when wind, visibility, or ceiling breach the
minima in ``vocab``, or when the aircraft outweighs a landing zone.
Declining requires a reason. Rescue and medevac flights cannot
complete without at least one recorded leg, so the hoist or short-haul
work is always on the record.
"""

from __future__ import annotations

import sqlite3

from ridgeward import incidents, records, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import now_stamp
from ridgeward.validation import (
    optional_choice,
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_LZ_SELECT = (
    "SELECT lz.*, z.code AS zone_code FROM landing_zones lz LEFT JOIN zones z ON z.id = lz.zone_id "
)
_LZ_FIELDS = (
    "id",
    "code",
    "zone_code",
    "name",
    "elevation_m",
    "surface",
    "status",
    "max_weight_kg",
    "notes",
)
_FLIGHT_SELECT = (
    "SELECT f.*, i.code AS incident_code, p.code AS pickup_lz_code, "
    "d.code AS dropoff_lz_code FROM flight_requests f "
    "LEFT JOIN incidents i ON i.id = f.incident_id "
    "LEFT JOIN landing_zones p ON p.id = f.pickup_lz_id "
    "LEFT JOIN landing_zones d ON d.id = f.dropoff_lz_id "
)
_FLIGHT_FIELDS = (
    "id",
    "code",
    "incident_code",
    "kind",
    "priority",
    "status",
    "patient_count",
    "pickup_lz_code",
    "dropoff_lz_code",
    "aircraft_weight_kg",
    "wind_kph",
    "visibility_m",
    "ceiling_m",
    "decision_reason",
    "requested_at",
    "launched_at",
    "completed_at",
    "notes",
)


def get_landing_zone(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _LZ_SELECT + "WHERE lz.code = ?",
        code,
        "landing zone",
        "landing_zone_not_found",
    )
    return records.row_dict(row, _LZ_FIELDS)


def create_landing_zone(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone_code: str | None = None,
    elevation_m: int | None = None,
    surface: str = "snow",
    max_weight_kg: int = 6000,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "landing zone code")
    clean_name = require_text(name, "name", max_length=160)
    clean_elevation = optional_int(elevation_m, "elevation_m", minimum=0, maximum=9000)
    clean_surface = require_choice(surface, "surface", vocab.LANDING_ZONE_SURFACES)
    clean_weight = require_int(max_weight_kg, "max_weight_kg", minimum=500, maximum=50000)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn,
            "landing_zones",
            clean_code,
            label="landing zone",
            error_code="duplicate_landing_zone_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO landing_zones(code, zone_id, name, elevation_m, surface, "
            "status, max_weight_kg, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_name,
                clean_elevation,
                clean_surface,
                clean_weight,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "landing_zone", new_id, {"code": clean_code})
    return get_landing_zone(store.conn, clean_code)


def set_landing_zone_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.LANDING_ZONE_STATUSES)
    with store.write_transaction():
        landing_zone = get_landing_zone(store.conn, code)
        if landing_zone["status"] == clean_status:
            raise ValidationError(
                f"landing zone {landing_zone['code']} is already {clean_status}",
                code="no_changes",
            )
        if clean_status == "closed":
            open_flights = store.conn.execute(
                "SELECT COUNT(*) AS n FROM flight_requests WHERE status IN "
                "('requested', 'approved', 'launched') AND (pickup_lz_id = ? "
                "OR dropoff_lz_id = ?)",
                (landing_zone["id"], landing_zone["id"]),
            ).fetchone()
            if int(open_flights["n"]) > 0:
                raise ConflictError(
                    f"landing zone {landing_zone['code']} has {open_flights['n']} "
                    "open flight request(s); resolve them before closing",
                    code="landing_zone_in_use",
                )
        store.conn.execute(
            "UPDATE landing_zones SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, now_stamp(), landing_zone["id"]),
        )
        store.audit(
            actor,
            "status",
            "landing_zone",
            records.record_id(landing_zone),
            {"code": landing_zone["code"], "to": clean_status},
        )
    return get_landing_zone(store.conn, code)


def list_landing_zones(
    conn: sqlite3.Connection, *, status: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.LANDING_ZONE_STATUSES)
    return records.list_rows(
        conn,
        _LZ_SELECT + "WHERE (? IS NULL OR lz.status = ?) ORDER BY lz.code",
        (clean_status, clean_status),
        _LZ_FIELDS,
    )


def get_flight(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _FLIGHT_SELECT + "WHERE f.code = ?",
        code,
        "flight request",
        "flight_request_not_found",
    )
    return records.row_dict(row, _FLIGHT_FIELDS)


def create_flight(
    store: Store,
    actor: str,
    *,
    code: str,
    kind: str,
    incident_code: str | None = None,
    priority: str = "normal",
    patient_count: int = 0,
    pickup_lz: str | None = None,
    dropoff_lz: str | None = None,
    aircraft_weight_kg: int | None = None,
    wind_kph: int | None = None,
    visibility_m: int | None = None,
    ceiling_m: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "flight request code")
    clean_kind = require_choice(kind, "kind", vocab.FLIGHT_KINDS)
    clean_priority = require_choice(priority, "priority", vocab.OBJECTIVE_PRIORITIES)
    clean_patients = require_int(patient_count, "patient_count", minimum=0, maximum=50)
    if clean_kind == "medevac" and clean_patients < 1:
        raise ValidationError(
            "a medevac flight needs at least one patient", code="patient_count_required"
        )
    clean_weight = optional_int(
        aircraft_weight_kg, "aircraft_weight_kg", minimum=500, maximum=50000
    )
    clean_wind = optional_int(wind_kph, "wind_kph", minimum=0, maximum=400)
    clean_visibility = optional_int(visibility_m, "visibility_m", minimum=0, maximum=100000)
    clean_ceiling = optional_int(ceiling_m, "ceiling_m", minimum=0, maximum=15000)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        incident_pk = None
        if incident_code:
            incident = incidents.get_incident(store.conn, incident_code)
            if incident["status"] in ("resolved", "cancelled"):
                raise ConflictError(
                    f"incident {incident['code']} is {incident['status']}",
                    code="incident_terminal",
                )
            incident_pk = records.record_id(incident)
        pickup_pk = _usable_lz(store.conn, pickup_lz)
        dropoff_pk = _usable_lz(store.conn, dropoff_lz)
        records.ensure_code_available(
            store.conn,
            "flight_requests",
            clean_code,
            label="flight request",
            error_code="duplicate_flight_request_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO flight_requests(code, incident_id, kind, priority, status, "
            "patient_count, pickup_lz_id, dropoff_lz_id, aircraft_weight_kg, wind_kph, "
            "visibility_m, ceiling_m, requested_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'requested', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                incident_pk,
                clean_kind,
                clean_priority,
                clean_patients,
                pickup_pk,
                dropoff_pk,
                clean_weight,
                clean_wind,
                clean_visibility,
                clean_ceiling,
                stamp,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor, "create", "flight_request", new_id, {"code": clean_code, "kind": clean_kind}
        )
    return get_flight(store.conn, clean_code)


def _usable_lz(conn: sqlite3.Connection, code: str | None) -> int | None:
    if not code:
        return None
    landing_zone = get_landing_zone(conn, code)
    if landing_zone["status"] == "closed":
        raise ConflictError(
            f"landing zone {landing_zone['code']} is closed", code="landing_zone_closed"
        )
    return records.record_id(landing_zone)


def _check_minima(flight: dict[str, object]) -> None:
    wind = flight["wind_kph"]
    if isinstance(wind, int) and wind > vocab.FLIGHT_MAX_WIND_KPH:
        raise ConflictError(
            f"wind {wind} kph exceeds the {vocab.FLIGHT_MAX_WIND_KPH} kph limit",
            code="weather_below_minima",
        )
    visibility = flight["visibility_m"]
    if isinstance(visibility, int) and visibility < vocab.FLIGHT_MIN_VISIBILITY_M:
        raise ConflictError(
            f"visibility {visibility} m is below the {vocab.FLIGHT_MIN_VISIBILITY_M} m minimum",
            code="weather_below_minima",
        )
    ceiling = flight["ceiling_m"]
    if isinstance(ceiling, int) and ceiling < vocab.FLIGHT_MIN_CEILING_M:
        raise ConflictError(
            f"ceiling {ceiling} m is below the {vocab.FLIGHT_MIN_CEILING_M} m minimum",
            code="weather_below_minima",
        )
    if wind is None or visibility is None or ceiling is None:
        raise ConflictError(
            "weather must be recorded before a flight can be approved",
            code="weather_not_recorded",
        )


def _check_weight(conn: sqlite3.Connection, flight: dict[str, object]) -> None:
    weight = flight["aircraft_weight_kg"]
    if not isinstance(weight, int):
        return
    for field in ("pickup_lz_code", "dropoff_lz_code"):
        code = flight[field]
        if isinstance(code, str) and code:
            landing_zone = get_landing_zone(conn, code)
            if weight > int(str(landing_zone["max_weight_kg"])):
                raise ConflictError(
                    f"aircraft {weight} kg exceeds landing zone {code} limit "
                    f"{landing_zone['max_weight_kg']} kg",
                    code="landing_zone_overweight",
                )


def advance_flight(
    store: Store, actor: str, *, code: str, status: str, reason: str = ""
) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.FLIGHT_STATUSES)
    clean_reason = optional_text(reason, "reason", max_length=300)
    stamp = now_stamp()
    with store.write_transaction():
        flight = get_flight(store.conn, code)
        records.require_transition(
            vocab.FLIGHT_TRANSITIONS,
            str(flight["status"]),
            clean_status,
            "flight request",
            str(flight["code"]),
        )
        if clean_status == "approved":
            _check_minima(flight)
            _check_weight(store.conn, flight)
        if clean_status == "declined" and not clean_reason:
            raise ValidationError(
                "declining a flight requires a reason", code="decision_reason_required"
            )
        if clean_status == "completed" and flight["kind"] in ("rescue", "medevac"):
            legs = store.conn.execute(
                "SELECT COUNT(*) AS n FROM flight_legs WHERE request_id = ?",
                (flight["id"],),
            ).fetchone()
            if int(legs["n"]) == 0:
                raise ConflictError(
                    f"{flight['kind']} flight {flight['code']} has no recorded leg; "
                    "record the hoist, short-haul, or landing first",
                    code="flight_leg_required",
                )
        launched_at = stamp if clean_status == "launched" else flight["launched_at"]
        completed_at = stamp if clean_status == "completed" else flight["completed_at"]
        decision = clean_reason or str(flight["decision_reason"])
        store.conn.execute(
            "UPDATE flight_requests SET status = ?, launched_at = ?, completed_at = ?, "
            "decision_reason = ?, updated_at = ? WHERE id = ?",
            (clean_status, launched_at, completed_at, decision, stamp, flight["id"]),
        )
        store.audit(
            actor,
            "status",
            "flight_request",
            records.record_id(flight),
            {"code": flight["code"], "from": flight["status"], "to": clean_status},
        )
    return get_flight(store.conn, code)


def list_flights(
    conn: sqlite3.Connection, *, status: str | None = None, kind: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.FLIGHT_STATUSES)
    clean_kind = optional_choice(kind, "kind", vocab.FLIGHT_KINDS)
    return records.list_rows(
        conn,
        _FLIGHT_SELECT + "WHERE (? IS NULL OR f.status = ?) "
        "AND (? IS NULL OR f.kind = ?) ORDER BY f.requested_at, f.code",
        (clean_status, clean_status, clean_kind, clean_kind),
        _FLIGHT_FIELDS,
    )


def heli_summary(conn: sqlite3.Connection) -> dict[str, object]:
    flights = conn.execute(
        "SELECT status, COUNT(*) AS n FROM flight_requests GROUP BY status"
    ).fetchall()
    legs = conn.execute(
        "SELECT kind, COUNT(*) AS n, COALESCE(SUM(load_kg), 0) AS load "
        "FROM flight_legs GROUP BY kind"
    ).fetchall()
    zones_row = conn.execute(
        "SELECT status, COUNT(*) AS n FROM landing_zones GROUP BY status"
    ).fetchall()
    return {
        "flights_by_status": {row["status"]: row["n"] for row in flights},
        "legs_by_kind": {row["kind"]: {"count": row["n"], "load_kg": row["load"]} for row in legs},
        "landing_zones_by_status": {row["status"]: row["n"] for row in zones_row},
    }
