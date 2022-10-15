"""Tour field records: avalanche equipment and the incident log.

Each checked-in booking may be issued one avalanche kit record --
beacon, shovel, and probe counts, never more of a kind than the
party has guests. Returns accumulate against that record in as
many desk visits as the party needs; every unit is accounted as
returned, lost, or still outstanding, and lost units price at the
exact-cent replacement fee for their kind. The issue is
``returned`` only when nothing is outstanding, lost units
included: a party that loses a beacon and brings back the rest
has closed its kit with a fee, not left it open forever.

Incidents and turnarounds are logged against a departure that has
actually been in the field -- confirmed, held, departed, or
completed -- with kind, severity, guests affected, and, for a
turnaround, the exact minutes the decision cost the tour.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.tour_bookings import get_booking
from ridgeward.tour_common import clean_notes, create_coded, list_params, loss_fee_cents, moment
from ridgeward.tour_departures import get_departure
from ridgeward.vocab_tour import (
    EQUIPMENT_KINDS,
    INCIDENT_KINDS,
    INCIDENT_SEVERITIES,
    ISSUE_STATUSES,
    MAX_TURNAROUND_MINUTES,
)

_ISSUE_SELECT = (
    "SELECT e.*, b.code AS booking_code, b.guest_name AS guest_name, "
    "b.party_size AS party_size, d.code AS departure_code, "
    "d.starts_at AS departure_starts_at FROM tour_equipment_issues e "
    "JOIN tour_bookings b ON b.id = e.booking_id "
    "JOIN tour_departures d ON d.id = b.departure_id "
)
_ISSUE_FIELDS_TEXT = (
    "id booking_code guest_name party_size departure_code "
    "departure_starts_at beacon_issued shovel_issued probe_issued "
    "beacon_returned shovel_returned probe_returned beacon_lost "
    "shovel_lost probe_lost loss_fee_cents status issued_at "
    "returned_at notes"
)
_ISSUE_FIELDS: tuple[str, ...] = tuple(_ISSUE_FIELDS_TEXT.split())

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


def _issue_dict(row: sqlite3.Row) -> dict[str, object]:
    issue = records.row_dict(row, _ISSUE_FIELDS)
    outstanding = 0
    for kind in EQUIPMENT_KINDS:
        left = (
            int(str(issue[f"{kind}_issued"]))
            - int(str(issue[f"{kind}_returned"]))
            - int(str(issue[f"{kind}_lost"]))
        )
        issue[f"{kind}_outstanding"] = left
        outstanding += left
    issue["outstanding_total"] = outstanding
    return issue


def _issue_for_booking(conn: sqlite3.Connection, booking_pk: int) -> dict[str, object] | None:
    row = conn.execute(_ISSUE_SELECT + "WHERE e.booking_id = ?", (booking_pk,)).fetchone()
    return _issue_dict(row) if row is not None else None


def _clean_counts(counts: dict[str, int], *, party_size: int, label: str) -> dict[str, int]:
    cleaned: dict[str, int] = {}
    for kind in EQUIPMENT_KINDS:
        cleaned[kind] = validation.require_int(
            counts[kind], f"{kind}_{label}", minimum=0, maximum=party_size
        )
    return cleaned


def issue_equipment(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    beacon: int = 0,
    shovel: int = 0,
    probe: int = 0,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Issue avalanche kit to a checked-in party, once per booking."""
    issued_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        if booking["status"] != "checked_in":
            raise ConflictError(
                f"booking {booking['code']} is {booking['status']}; equipment issues at check-in",
                code="booking_not_checked_in",
            )
        counts = _clean_counts(
            {"beacon": beacon, "shovel": shovel, "probe": probe},
            party_size=int(str(booking["party_size"])),
            label="issued",
        )
        if sum(counts.values()) == 0:
            raise ValidationError(
                "issue at least one beacon, shovel, or probe", code="equipment_empty"
            )
        if _issue_for_booking(store.conn, records.record_id(booking)) is not None:
            raise ConflictError(
                f"booking {booking['code']} already has an equipment issue",
                code="equipment_already_issued",
            )
        stamp = timeutil.now_stamp()
        new_id = store.insert_audited(
            actor,
            "create",
            "tour_equipment_issue",
            "INSERT INTO tour_equipment_issues(booking_id, beacon_issued, "
            "shovel_issued, probe_issued, status, issued_at, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'issued', ?, ?, ?, ?)",
            (
                records.record_id(booking),
                counts["beacon"],
                counts["shovel"],
                counts["probe"],
                timeutil.format_datetime(issued_at),
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"booking": booking["code"], **counts},
        )
        row = store.conn.execute(_ISSUE_SELECT + "WHERE e.id = ?", (new_id,)).fetchone()
    return _issue_dict(row)


def return_equipment(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    beacon_returned: int = 0,
    shovel_returned: int = 0,
    probe_returned: int = 0,
    beacon_lost: int = 0,
    shovel_lost: int = 0,
    probe_lost: int = 0,
    at: str | None = None,
) -> dict[str, object]:
    """Record returned and lost units against a booking's kit.

    Counts accumulate: a party may bring back two beacons now and
    report the third lost tomorrow. No kind may ever account for
    more units than were issued, and the loss fee is recomputed
    from the cumulative lost counts at exact replacement cents.
    """
    returned_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        issue = _issue_for_booking(store.conn, records.record_id(booking))
        if issue is None:
            raise ConflictError(
                f"booking {booking['code']} has no equipment issue to return",
                code="equipment_not_issued",
            )
        party = int(str(booking["party_size"]))
        returning = _clean_counts(
            {"beacon": beacon_returned, "shovel": shovel_returned, "probe": probe_returned},
            party_size=party,
            label="returned",
        )
        losing = _clean_counts(
            {"beacon": beacon_lost, "shovel": shovel_lost, "probe": probe_lost},
            party_size=party,
            label="lost",
        )
        if sum(returning.values()) + sum(losing.values()) == 0:
            raise ValidationError("record at least one returned or lost unit", code="no_changes")
        totals: dict[str, dict[str, int]] = {}
        for kind in EQUIPMENT_KINDS:
            totals[kind] = {
                "returned": int(str(issue[f"{kind}_returned"])) + returning[kind],
                "lost": int(str(issue[f"{kind}_lost"])) + losing[kind],
            }
            accounted = totals[kind]["returned"] + totals[kind]["lost"]
            if accounted > int(str(issue[f"{kind}_issued"])):
                raise ConflictError(
                    f"{kind}: {accounted} returned/lost exceeds "
                    f"{issue[f'{kind}_issued']} issued to booking {booking['code']}",
                    code="return_exceeds_issued",
                )
        fee = loss_fee_cents({kind: totals[kind]["lost"] for kind in EQUIPMENT_KINDS})
        outstanding = sum(
            int(str(issue[f"{kind}_issued"])) - totals[kind]["returned"] - totals[kind]["lost"]
            for kind in EQUIPMENT_KINDS
        )
        closed = outstanding == 0
        store.conn.execute(
            "UPDATE tour_equipment_issues SET beacon_returned = ?, "
            "shovel_returned = ?, probe_returned = ?, beacon_lost = ?, "
            "shovel_lost = ?, probe_lost = ?, loss_fee_cents = ?, "
            "status = ?, returned_at = ?, updated_at = ? WHERE id = ?",
            (
                totals["beacon"]["returned"],
                totals["shovel"]["returned"],
                totals["probe"]["returned"],
                totals["beacon"]["lost"],
                totals["shovel"]["lost"],
                totals["probe"]["lost"],
                fee,
                "returned" if closed else "issued",
                timeutil.format_datetime(returned_at) if closed else None,
                timeutil.now_stamp(),
                issue["id"],
            ),
        )
        store.audit(
            actor,
            "update",
            "tour_equipment_issue",
            int(str(issue["id"])),
            {
                "booking": booking["code"],
                "returned": returning,
                "lost": losing,
                "loss_fee_cents": fee,
                "outstanding_total": outstanding,
            },
        )
        row = store.conn.execute(_ISSUE_SELECT + "WHERE e.id = ?", (issue["id"],)).fetchone()
    return _issue_dict(row)


def list_equipment(
    conn: sqlite3.Connection,
    *,
    departure_code: str | None = None,
    status: str | None = None,
    outstanding_only: bool = False,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", ISSUE_STATUSES)
    departure_pk = (
        records.record_id(get_departure(conn, departure_code)) if departure_code else None
    )
    rows = conn.execute(
        _ISSUE_SELECT + "WHERE (? IS NULL OR b.departure_id = ?) AND (? IS NULL OR e.status = ?) "
        "ORDER BY d.starts_at, b.code",
        (departure_pk, departure_pk, clean_status, clean_status),
    ).fetchall()
    issues = [_issue_dict(row) for row in rows]
    if outstanding_only:
        issues = [issue for issue in issues if int(str(issue["outstanding_total"])) > 0]
    return issues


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
    when = moment(occurred_at, "occurred_at")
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
        create_coded(
            store,
            actor,
            table="tour_incidents",
            entity="tour_incident",
            label="tour incident",
            duplicate_code="duplicate_incident_code",
            code=clean_code,
            sql=(
                "INSERT INTO tour_incidents(code, departure_id, kind, severity, "
                "occurred_at, description, guests_affected, turnaround_minutes, "
                "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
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
                clean_notes(notes),
            ),
        )
    return get_incident(store.conn, clean_code)


def list_incidents(
    conn: sqlite3.Connection,
    *,
    departure_code: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", INCIDENT_KINDS)
    clean_severity = validation.optional_choice(severity, "severity", INCIDENT_SEVERITIES)
    departure_pk = (
        records.record_id(get_departure(conn, departure_code)) if departure_code else None
    )
    rows = conn.execute(
        _INCIDENT_SELECT + "WHERE (? IS NULL OR i.departure_id = ?) AND (? IS NULL OR i.kind = ?) "
        "AND (? IS NULL OR i.severity = ?) "
        "AND (? IS NULL OR date(i.occurred_at) >= ?) "
        "AND (? IS NULL OR date(i.occurred_at) <= ?) "
        "ORDER BY i.occurred_at, i.code",
        list_params((departure_pk, clean_kind, clean_severity), from_on, to_on),
    ).fetchall()
    return [records.row_dict(row, _INCIDENT_FIELDS) for row in rows]
