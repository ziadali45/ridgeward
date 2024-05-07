"""Helicopter operations: landing zones and flight requests.

A flight request records the observed weather at decision time;
approval refuses loudly when wind, visibility, or ceiling breach the
minima in ``vocab``, or when the aircraft outweighs a landing zone.
Declining requires a reason. Rescue and medevac flights cannot
complete without at least one recorded leg, so the hoist or short-haul
work is always on the record.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_LZ_SELECT = (
    "SELECT lz.*, z.code AS zone_code FROM landing_zones lz LEFT JOIN zones z ON z.id = lz.zone_id "
)
_LZ_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code zone_code name elevation_m surface status max_weight_kg notes"
)
_FLIGHT_SELECT = (
    "SELECT f.*, i.code AS incident_code, p.code AS pickup_lz_code, "
    "d.code AS dropoff_lz_code FROM flight_requests f "
    "LEFT JOIN incidents i ON i.id = f.incident_id "
    "LEFT JOIN landing_zones p ON p.id = f.pickup_lz_id "
    "LEFT JOIN landing_zones d ON d.id = f.dropoff_lz_id "
)
_FLIGHT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code incident_code kind priority status patient_count pickup_lz_code "
    "dropoff_lz_code aircraft_weight_kg wind_kph visibility_m ceiling_m "
    "decision_reason requested_at launched_at completed_at notes"
)


get_landing_zone = records.code_getter(
    _LZ_SELECT + "WHERE lz.code = ?", _LZ_FIELDS, "landing zone", "landing_zone_not_found"
)


create_landing_zone = creator(
    "landing_zones",
    "landing_zone",
    "landing zone",
    "duplicate_landing_zone_code",
    get_landing_zone,
    (
        ("code", validation.code_field("landing zone code")),
        ("name", validation.text("name", 160)),
        ("elevation_m", validation.optional_int_field("elevation_m", 9000), None),
        ("surface", validation.choice("surface", vocab.LANDING_ZONE_SURFACES), "snow"),
        ("max_weight_kg", validation.bounded("max_weight_kg", 50000, 500), 6000),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None, None),
    ),
    "code zone_id name elevation_m surface status max_weight_kg notes",
    literals={"status": "active"},
    prepare=zones.zone_prepare,
)


def set_landing_zone_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.LANDING_ZONE_STATUSES)
    with store.write_transaction():
        landing_zone = get_landing_zone(store.conn, code)
        records.require_status_change(landing_zone, clean_status, "landing zone")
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
        store.execute_audited(
            actor,
            "status",
            "landing_zone",
            records.record_id(landing_zone),
            "UPDATE landing_zones SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), landing_zone["id"]),
            {"code": landing_zone["code"], "to": clean_status},
        )
    return get_landing_zone(store.conn, code)


list_landing_zones = listing(
    _LZ_SELECT,
    _LZ_FIELDS,
    (("status", "lz.status", vocab.LANDING_ZONE_STATUSES),),
    search_columns=(),
)


get_flight = records.code_getter(
    _FLIGHT_SELECT + "WHERE f.code = ?",
    _FLIGHT_FIELDS,
    "flight request",
    "flight_request_not_found",
)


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
            "weather must be recorded before a flight can be approved", code="weather_not_recorded"
        )


def _check_weight(conn: records.Connection, flight: dict[str, object]) -> None:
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


list_flights = listing(
    _FLIGHT_SELECT,
    _FLIGHT_FIELDS,
    (("status", "f.status", vocab.FLIGHT_STATUSES), ("kind", "f.kind", vocab.FLIGHT_KINDS)),
    search_columns=(),
    order_by="f.requested_at, f.code",
)
