"""Tour incident log.

tour_field issues and returns avalanche kits; this module
records what happened on tour: incidents against a departure,
their kind and severity, and the party affected."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.register_lists import incident_rows
from ridgeward.store import Store
from ridgeward.tour_departures import get_departure
from ridgeward.vocab_tour import INCIDENT_KINDS, INCIDENT_SEVERITIES, MAX_TURNAROUND_MINUTES

_INCIDENT_SELECT = (
    "SELECT i.*, d.code AS departure_code, p.code AS product_code, "
    "p.kind AS product_kind, m.code AS guide_code "
    "FROM tour_incidents i "
    "JOIN tour_departures d ON d.id = i.departure_id "
    "JOIN tour_products p ON p.id = d.product_id "
    "JOIN members m ON m.id = d.guide_member_id "
)


_INCIDENT_FIELDS_TEXT = (
    "id code departure_code product_code product_kind guide_code kind "
    "severity occurred_at description guests_affected "
    "turnaround_minutes notes"
)


_INCIDENT_FIELDS: tuple[str, ...] = tuple(_INCIDENT_FIELDS_TEXT.split())


get_incident = records.code_getter(
    _INCIDENT_SELECT + "WHERE i.code = ?",
    _INCIDENT_FIELDS,
    "tour incident",
    "incident_not_found",
)


def create_incident(
    store: Store,
    actor: str,
    *,
    code: str,
    departure_code: str,
    kind: str,
    severity: str,
    description: str,
    occurred_at: str | None = None,
    guests_affected: int = 0,
    turnaround_minutes: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "incident code")
    clean_kind = validation.require_choice(kind, "kind", INCIDENT_KINDS)
    clean_severity = validation.require_choice(severity, "severity", INCIDENT_SEVERITIES)
    clean_description = validation.require_text(description, "description", max_length=500)
    when = dc.moment(occurred_at, "occurred_at")
    turnaround = validation.require_int(
        turnaround_minutes,
        "turnaround_minutes",
        minimum=0,
        maximum=MAX_TURNAROUND_MINUTES,
    )
    if clean_kind == "turnaround" and turnaround == 0:
        raise ValidationError(
            "a turnaround log states the minutes it cost", code="turnaround_minutes_required"
        )
    if clean_kind != "turnaround" and turnaround > 0:
        raise ValidationError(
            "turnaround_minutes belongs to turnaround logs only",
            code="turnaround_minutes_not_applicable",
        )
    with store.write_transaction():
        departure = get_departure(store.conn, departure_code)
        if departure["status"] in ("scheduled", "cancelled"):
            raise ConflictError(
                f"departure {departure['code']} is {departure['status']} and has no field log yet",
                code="departure_not_started",
            )
        affected = validation.require_int(
            guests_affected,
            "guests_affected",
            minimum=0,
            maximum=int(str(departure["capacity"])),
        )
        dc.create_coded(
            store,
            actor,
            table="tour_incidents",
            entity="tour_incident",
            label="tour incident",
            duplicate_code="duplicate_incident_code",
            code=clean_code,
            columns=(
                "code departure_id kind severity occurred_at description guests_affected "
                "turnaround_minutes notes "
            ),
            values=(
                clean_code,
                records.record_id(departure),
                clean_kind,
                clean_severity,
                timeutil.format_datetime(when),
                clean_description,
                affected,
                turnaround,
                dc.clean_notes(notes),
            ),
        )
    return get_incident(store.conn, clean_code)


def list_incidents(
    conn: records.Connection,
    *,
    departure_code: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    rows = incident_rows(
        conn,
        _INCIDENT_SELECT,
        parent=(
            "i.departure_id",
            records.record_id(get_departure(conn, departure_code)) if departure_code else None,
        ),
        kinds=INCIDENT_KINDS,
        severities=INCIDENT_SEVERITIES,
        kind=kind,
        severity=severity,
        from_on=from_on,
        to_on=to_on,
    )
    return [records.row_dict(row, _INCIDENT_FIELDS) for row in rows]
