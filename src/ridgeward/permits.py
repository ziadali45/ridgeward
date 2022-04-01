"""Backcountry permits and trailhead registers.

A permit accounts for a whole party: it can only close as returned
when every member is accounted for, partial returns are recorded as
counts, and a party past its expected return is overdue until the
last member checks in. Trailhead capacity caps how many parties may
hold permits starting the same day.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, trailheads, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import (
    format_date,
    format_datetime,
    now_stamp,
    now_utc,
    parse_date,
    parse_datetime,
)
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_PERMIT_SELECT = (
    "SELECT p.*, t.code AS trailhead_code FROM backcountry_permits p "
    "JOIN trailheads t ON t.id = p.trailhead_id "
)
_PERMIT_FIELDS = (
    "id",
    "code",
    "trailhead_code",
    "leader_name",
    "contact",
    "party_size",
    "members_returned",
    "route",
    "starts_on",
    "expected_return_at",
    "status",
    "vehicle_plate",
    "checked_in_at",
    "returned_at",
    "notes",
)


def get_permit(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PERMIT_SELECT + "WHERE p.code = ?", code, "permit", "permit_not_found"
    )
    return records.row_dict(row, _PERMIT_FIELDS)


def issue_permit(
    store: Store,
    actor: str,
    *,
    code: str,
    trailhead_code: str,
    leader_name: str,
    contact: str,
    party_size: int,
    route: str,
    starts_on: str,
    expected_return_at: str,
    vehicle_plate: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "permit code")
    clean_leader = require_text(leader_name, "leader_name", max_length=120)
    clean_contact = require_text(contact, "contact", max_length=120)
    clean_party = require_int(party_size, "party_size", minimum=1, maximum=vocab.MAX_PARTY_SIZE)
    clean_route = require_text(route, "route", max_length=300)
    starts = parse_date(starts_on, "starts_on")
    expected = parse_datetime(expected_return_at, "expected_return_at")
    if format_datetime(expected)[:10] < format_date(starts):
        raise ValidationError(
            "expected_return_at must not precede starts_on", code="permit_window_invalid"
        )
    clean_plate = optional_text(vehicle_plate, "vehicle_plate", max_length=20)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        trailhead = trailheads.get_trailhead(store.conn, trailhead_code)
        if trailhead["status"] == "closed":
            raise ConflictError(f"trailhead {trailhead['code']} is closed", code="trailhead_closed")
        same_day = store.conn.execute(
            "SELECT COUNT(*) AS n FROM backcountry_permits WHERE trailhead_id = ? "
            "AND starts_on = ? AND status IN ('issued', 'active', 'overdue')",
            (trailhead["id"], format_date(starts)),
        ).fetchone()
        if int(same_day["n"]) >= int(str(trailhead["capacity_parties"])):
            raise ConflictError(
                f"trailhead {trailhead['code']} is at capacity "
                f"({trailhead['capacity_parties']} parties) on {format_date(starts)}",
                code="trailhead_at_capacity",
            )
        records.ensure_code_available(
            store.conn,
            "backcountry_permits",
            clean_code,
            label="permit",
            error_code="duplicate_permit_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO backcountry_permits(code, trailhead_id, leader_name, contact, "
            "party_size, route, starts_on, expected_return_at, status, vehicle_plate, "
            "notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?, ?, ?)",
            (
                clean_code,
                trailhead["id"],
                clean_leader,
                clean_contact,
                clean_party,
                clean_route,
                format_date(starts),
                format_datetime(expected),
                clean_plate,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "issue",
            "permit",
            new_id,
            {"code": clean_code, "trailhead": trailhead["code"], "party_size": clean_party},
        )
    return get_permit(store.conn, clean_code)


def advance_permit(
    store: Store,
    actor: str,
    *,
    code: str,
    status: str,
    members_returned: int | None = None,
) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.PERMIT_STATUSES)
    stamp = now_stamp()
    with store.write_transaction():
        permit = get_permit(store.conn, code)
        records.require_transition(
            vocab.PERMIT_TRANSITIONS,
            str(permit["status"]),
            clean_status,
            "permit",
            str(permit["code"]),
        )
        returned = int(str(permit["members_returned"]))
        checked_in = permit["checked_in_at"]
        returned_at = permit["returned_at"]
        if clean_status == "active":
            checked_in = stamp
        if clean_status == "returned":
            if members_returned is not None:
                returned = require_int(
                    members_returned,
                    "members_returned",
                    minimum=0,
                    maximum=int(str(permit["party_size"])),
                )
            else:
                returned = int(str(permit["party_size"]))
            if returned < int(str(permit["party_size"])):
                raise ConflictError(
                    f"permit {permit['code']} accounts for {returned} of "
                    f"{permit['party_size']} members; the party is not fully returned",
                    code="party_not_accounted",
                )
            returned_at = stamp
        store.conn.execute(
            "UPDATE backcountry_permits SET status = ?, members_returned = ?, "
            "checked_in_at = ?, returned_at = ?, updated_at = ? WHERE id = ?",
            (clean_status, returned, checked_in, returned_at, stamp, permit["id"]),
        )
        store.audit(
            actor,
            "status",
            "permit",
            records.record_id(permit),
            {
                "code": permit["code"],
                "from": permit["status"],
                "to": clean_status,
                "members_returned": returned,
            },
        )
    return get_permit(store.conn, code)


def record_partial_return(
    store: Store, actor: str, *, code: str, members_returned: int
) -> dict[str, object]:
    """Record some members back without closing the permit."""
    with store.write_transaction():
        permit = get_permit(store.conn, code)
        if permit["status"] not in ("active", "overdue"):
            raise ConflictError(
                f"permit {permit['code']} is {permit['status']}; partial returns "
                "need an active party",
                code="permit_not_active",
            )
        returned = require_int(
            members_returned,
            "members_returned",
            minimum=0,
            maximum=int(str(permit["party_size"])),
        )
        if returned < int(str(permit["members_returned"])):
            raise ValidationError(
                "members_returned cannot go backwards", code="returned_count_regressed"
            )
        store.conn.execute(
            "UPDATE backcountry_permits SET members_returned = ?, updated_at = ? WHERE id = ?",
            (returned, now_stamp(), permit["id"]),
        )
        store.audit(
            actor,
            "partial_return",
            "permit",
            records.record_id(permit),
            {"code": permit["code"], "members_returned": returned},
        )
    return get_permit(store.conn, code)


def list_permits(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    trailhead_code: str | None = None,
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.PERMIT_STATUSES)
    trailhead_pk = None
    if trailhead_code:
        trailhead_pk = records.record_id(trailheads.get_trailhead(conn, trailhead_code))
    return records.list_rows(
        conn,
        _PERMIT_SELECT + "WHERE (? IS NULL OR p.status = ?) "
        "AND (? IS NULL OR p.trailhead_id = ?) "
        "ORDER BY p.expected_return_at, p.code",
        (clean_status, clean_status, trailhead_pk, trailhead_pk),
        _PERMIT_FIELDS,
    )


def overdue_permits(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """Parties past expected return and not yet fully accounted for."""
    return records.list_rows(
        conn,
        _PERMIT_SELECT + "WHERE p.status IN ('active', 'overdue') "
        "AND p.expected_return_at < ? ORDER BY p.expected_return_at, p.code",
        (format_datetime(now_utc()),),
        _PERMIT_FIELDS,
    )


def mark_overdue(store: Store, actor: str) -> dict[str, object]:
    """Sweep active parties past expected return into overdue status."""
    stamp = now_stamp()
    with store.write_transaction():
        rows = store.conn.execute(
            "SELECT id, code FROM backcountry_permits WHERE status = 'active' "
            "AND expected_return_at < ? ORDER BY code",
            (format_datetime(now_utc()),),
        ).fetchall()
        for row in rows:
            store.conn.execute(
                "UPDATE backcountry_permits SET status = 'overdue', updated_at = ? WHERE id = ?",
                (stamp, row["id"]),
            )
            store.audit(actor, "overdue", "permit", int(row["id"]), {"code": row["code"]})
    return {"marked_overdue": [row["code"] for row in rows], "count": len(rows)}


def permit_summary(conn: sqlite3.Connection) -> dict[str, object]:
    permits = conn.execute(
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(party_size), 0) AS people "
        "FROM backcountry_permits GROUP BY status"
    ).fetchall()
    overdue = overdue_permits(conn)
    return {
        "permits_by_status": {row["status"]: row["n"] for row in permits},
        "people_by_status": {row["status"]: row["people"] for row in permits},
        "overdue_permits": [permit["code"] for permit in overdue],
        "unaccounted_members": sum(
            int(str(p["party_size"])) - int(str(p["members_returned"])) for p in overdue
        ),
    }
