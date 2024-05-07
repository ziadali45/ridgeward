"""Helicopter flight request creation.

Split from heli: landing zones and flight reading stay
there; requesting a flight against usable zones lives here.
"""

from __future__ import annotations

from ridgeward import incidents, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.heli import get_flight, get_landing_zone
from ridgeward.store import Store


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
    clean_code = validation.require_code(code, "flight request code")
    clean_kind = validation.require_choice(kind, "kind", vocab.FLIGHT_KINDS)
    clean_priority = validation.require_choice(priority, "priority", vocab.OBJECTIVE_PRIORITIES)
    clean_patients = validation.require_int(patient_count, "patient_count", minimum=0, maximum=50)
    if clean_kind == "medevac" and clean_patients < 1:
        raise ValidationError(
            "a medevac flight needs at least one patient", code="patient_count_required"
        )
    clean_weight = validation.optional_int(
        aircraft_weight_kg, "aircraft_weight_kg", minimum=500, maximum=50000
    )
    clean_wind = validation.optional_int(wind_kph, "wind_kph", minimum=0, maximum=400)
    clean_visibility = validation.optional_int(
        visibility_m, "visibility_m", minimum=0, maximum=100000
    )
    clean_ceiling = validation.optional_int(ceiling_m, "ceiling_m", minimum=0, maximum=15000)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        incident_pk = None
        if incident_code:
            incident = incidents.get_incident(store.conn, incident_code)
            if incident["status"] in ("resolved", "cancelled"):
                raise ConflictError(
                    f"incident {incident['code']} is {incident['status']}", code="incident_terminal"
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
        store.insert_audited(
            actor,
            "create",
            "flight_request",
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
            {"code": clean_code, "kind": clean_kind},
        )
    return get_flight(store.conn, clean_code)

def _usable_lz(conn: records.Connection, code: str | None) -> int | None:
    if not code:
        return None
    landing_zone = get_landing_zone(conn, code)
    if landing_zone["status"] == "closed":
        raise ConflictError(
            f"landing zone {landing_zone['code']} is closed", code="landing_zone_closed"
        )
    return records.record_id(landing_zone)
