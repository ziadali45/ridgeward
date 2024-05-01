"""Tour field records: avalanche equipment issue and return.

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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.tour_bookings import get_booking
from ridgeward.tour_departures import get_departure
from ridgeward.vocab_tour import EQUIPMENT_KINDS, ISSUE_STATUSES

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


def _issue_dict(row: records.Row) -> dict[str, object]:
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


def _issue_for_booking(conn: records.Connection, booking_pk: int) -> dict[str, object] | None:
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
    issued_at = dc.moment(at, "at")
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
                dc.clean_notes(notes),
                stamp,
                stamp,
            ),
            {"booking": booking["code"], **counts},
        )
        row = store.conn.execute(_ISSUE_SELECT + "WHERE e.id = ?", (new_id,)).fetchone()
    return _issue_dict(row)


def list_equipment(
    conn: records.Connection,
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
