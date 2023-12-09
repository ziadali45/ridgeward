"""Kids authorised pickups: who may collect an enrolled child.

Split from ``kids_enrolments`` at the collection seam: enrolment
sells and snapshots the day, while pickups govern the handover at
the end of it. A pickup is authorised per enrolment, matched by
name, and removal is a status change so the record of who was
once authorised survives.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.kids_common import clean_person, require_enrolled
from ridgeward.kids_enrolments import get_enrolment
from ridgeward.store import Store
from ridgeward.vocab_kids import PICKUP_RELATIONSHIPS, PICKUP_STATUSES

_PICKUP_FIELDS_TEXT = "id enrolment_code name relationship phone status notes"
_PICKUP_FIELDS: tuple[str, ...] = tuple(_PICKUP_FIELDS_TEXT.split())
_PICKUP_SELECT = (
    "SELECT k.*, e.code AS enrolment_code FROM kids_pickups k "
    "JOIN kids_enrolments e ON e.id = k.enrolment_id "
)


def _pickup_row(conn: records.Connection, enrolment_pk: int, name: str) -> records.Row | None:
    row: records.Row | None = conn.execute(
        _PICKUP_SELECT + "WHERE k.enrolment_id = ? AND lower(k.name) = lower(?) ORDER BY k.id DESC",
        (enrolment_pk, name),
    ).fetchone()
    return row


def list_pickups(
    conn: records.Connection,
    enrolment_code: str,
    *,
    status: str | None = None,
) -> list[dict[str, object]]:
    """Authorised pickups on one enrolment, removed ones included."""
    enrolment = get_enrolment(conn, enrolment_code)
    clean_status = validation.optional_choice(status, "status", PICKUP_STATUSES)
    rows = conn.execute(
        _PICKUP_SELECT + "WHERE k.enrolment_id = ? AND (? IS NULL OR k.status = ?) "
        "ORDER BY k.name, k.id",
        (enrolment["id"], clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _PICKUP_FIELDS) for row in rows]


def add_pickup(
    store: Store,
    actor: str,
    *,
    enrolment_code: str,
    name: str,
    relationship: str = "other",
    phone: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Authorise one more person to collect this child.

    The guardian is authorised by the enrolment itself, so naming
    them again is refused, as is a second active entry for one
    person; a removed pickup may be authorised afresh.
    """
    clean_name_pickup = clean_person(name, "name")
    clean_relationship = validation.require_choice(
        relationship, "relationship", PICKUP_RELATIONSHIPS
    )
    clean_phone = validation.optional_text(phone, "phone", max_length=40)
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        require_enrolled(enrolment, "{status}; pickups cannot change")
        if clean_name_pickup.lower() == str(enrolment["guardian_name"]).lower():
            raise ConflictError(
                f"{clean_name_pickup} is the guardian and already authorised",
                code="pickup_is_guardian",
            )
        existing = _pickup_row(store.conn, int(str(enrolment["id"])), clean_name_pickup)
        if existing is not None and existing["status"] == "active":
            raise ConflictError(
                f"{clean_name_pickup} is already an authorised pickup for "
                f"enrolment {enrolment['code']}",
                code="duplicate_pickup",
            )
        stamp = timeutil.now_stamp()
        new_id = store.insert_audited(
            actor,
            "create",
            "kids_pickup",
            "INSERT INTO kids_pickups(enrolment_id, name, relationship, phone, "
            "status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                enrolment["id"],
                clean_name_pickup,
                clean_relationship,
                clean_phone,
                dc.clean_notes(notes),
                stamp,
                stamp,
            ),
            {"enrolment": enrolment["code"], "name": clean_name_pickup},
        )
    row = store.conn.execute(_PICKUP_SELECT + "WHERE k.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _PICKUP_FIELDS)


def remove_pickup(
    store: Store,
    actor: str,
    *,
    enrolment_code: str,
    name: str,
    reason: str | None = None,
) -> dict[str, object]:
    """Withdraw one person's authority to collect this child.

    Removal bites at once: the next check-out naming them is
    refused, even while the child is still in the room.
    """
    clean_name_pickup = clean_person(name, "name")
    clean_reason = dc.require_reason(reason, "remove an authorised pickup")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        row = _pickup_row(store.conn, int(str(enrolment["id"])), clean_name_pickup)
        if row is None or row["status"] != "active":
            raise ConflictError(
                f"{clean_name_pickup} is not an active authorised pickup for "
                f"enrolment {enrolment['code']}",
                code="pickup_not_authorised",
            )
        store.execute_audited(
            actor,
            "status",
            "kids_pickup",
            int(row["id"]),
            "UPDATE kids_pickups SET status = 'removed', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), row["id"]),
            {
                "enrolment": enrolment["code"],
                "name": row["name"],
                "from": "active",
                "to": "removed",
                "reason": clean_reason,
            },
        )
        pickup_id = int(row["id"])
    removed = store.conn.execute(_PICKUP_SELECT + "WHERE k.id = ?", (pickup_id,)).fetchone()
    return records.row_dict(removed, _PICKUP_FIELDS)


def authorised_pickup(
    conn: records.Connection, enrolment: dict[str, object], name: str
) -> str | None:
    """The authorised spelling of a collector's name, or None.

    The guardian collects on the enrolment's own authority; anyone
    else must hold an active pickup entry. Matching trims and
    ignores case, and the stored spelling is what check-out
    records, so the register never carries a near-miss name.
    """
    candidate = name.strip()
    if candidate.lower() == str(enrolment["guardian_name"]).lower():
        return str(enrolment["guardian_name"])
    row = _pickup_row(conn, int(str(enrolment["id"])), candidate)
    if row is not None and row["status"] == "active":
        return str(row["name"])
    return None
