"""Event officials: who sets the course and who keeps it safe.

Officials are active members in a named role. The course setter and
the safety lead must be different members, and once an event is open
its last holder of either required role cannot be removed, so an
open event never quietly loses the people who made it openable.
"""

from __future__ import annotations

import sqlite3

from ridgeward import event_register, members, records, timeutil, validation
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, DuplicateError, NotFoundError
from ridgeward.store import Store

_OFFICIAL_SELECT = (
    "SELECT o.*, e.code AS event_code, m.code AS member_code, "
    "m.name AS member_name FROM event_officials o "
    "JOIN events e ON e.id = o.event_id JOIN members m ON m.id = o.member_id "
)
_OFFICIAL_FIELDS_TEXT = "id event_code member_code member_name role notes"
_OFFICIAL_FIELDS: tuple[str, ...] = tuple(_OFFICIAL_FIELDS_TEXT.split())


def list_officials(
    conn: sqlite3.Connection, *, event_code: str | None = None, role: str | None = None
) -> list[dict[str, object]]:
    clean_role = validation.optional_choice(role, "role", vocab.OFFICIAL_ROLES)
    event_pk = records.record_id(event_register.get_event(conn, event_code)) if event_code else None
    rows = conn.execute(
        _OFFICIAL_SELECT + "WHERE (? IS NULL OR o.event_id = ?) AND (? IS NULL OR o.role = ?) "
        "ORDER BY e.starts_at, o.role, m.code",
        (event_pk, event_pk, clean_role, clean_role),
    ).fetchall()
    return [records.row_dict(row, _OFFICIAL_FIELDS) for row in rows]


def _official_row(
    conn: sqlite3.Connection, event_pk: int, member_pk: int, role: str
) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        _OFFICIAL_SELECT + "WHERE o.event_id = ? AND o.member_id = ? AND o.role = ?",
        (event_pk, member_pk, role),
    ).fetchone()
    return row


def assign_official(
    store: Store,
    actor: str,
    *,
    event_code: str,
    member_code: str,
    role: str,
    notes: str = "",
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.OFFICIAL_ROLES)
    with store.write_transaction():
        event = event_register.get_event(store.conn, event_code)
        if event["status"] not in ("draft", "open", "full"):
            raise ConflictError(
                f"officials cannot change while event {event['code']} is {event['status']}",
                code="officials_locked",
            )
        member = members.active_member(store.conn, member_code, "official")
        event_pk = records.record_id(event)
        member_pk = records.record_id(member)
        if _official_row(store.conn, event_pk, member_pk, clean_role) is not None:
            raise DuplicateError(
                f"{member['code']} is already {clean_role} for {event['code']}",
                code="duplicate_official",
            )
        if clean_role in vocab.REQUIRED_OFFICIAL_ROLES:
            other = next(r for r in vocab.REQUIRED_OFFICIAL_ROLES if r != clean_role)
            if _official_row(store.conn, event_pk, member_pk, other) is not None:
                raise ConflictError(
                    f"{member['code']} is already {other}; the course setter and "
                    "the safety lead must be different members",
                    code="official_role_conflict",
                )
        new_id = store.insert_audited(
            actor,
            "assign",
            "event_official",
            "INSERT INTO event_officials(event_id, member_id, role, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                event_pk,
                member_pk,
                clean_role,
                validation.optional_text(notes, "notes"),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"event": event["code"], "member": member["code"], "role": clean_role},
        )
        row = store.conn.execute(_OFFICIAL_SELECT + "WHERE o.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _OFFICIAL_FIELDS)


def remove_official(
    store: Store, actor: str, *, event_code: str, member_code: str, role: str
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.OFFICIAL_ROLES)
    with store.write_transaction():
        event = event_register.get_event(store.conn, event_code)
        if event["status"] not in ("draft", "open", "full"):
            raise ConflictError(
                f"officials cannot change while event {event['code']} is {event['status']}",
                code="officials_locked",
            )
        member = members.get_member(store.conn, member_code)
        row = _official_row(
            store.conn, records.record_id(event), records.record_id(member), clean_role
        )
        if row is None:
            raise NotFoundError(
                f"{member['code']} is not {clean_role} for {event['code']}",
                code="official_not_found",
            )
        if clean_role in vocab.REQUIRED_OFFICIAL_ROLES and event["status"] != "draft":
            holders = store.conn.execute(
                "SELECT COUNT(*) AS n FROM event_officials WHERE event_id = ? AND role = ?",
                (event["id"], clean_role),
            ).fetchone()
            if int(holders["n"]) <= 1:
                raise ConflictError(
                    f"{event['code']} is {event['status']}; its last {clean_role} "
                    "cannot be removed",
                    code="required_official_locked",
                )
        removed = records.row_dict(row, _OFFICIAL_FIELDS)
        store.conn.execute("DELETE FROM event_officials WHERE id = ?", (removed["id"],))
        store.audit(
            actor,
            "remove",
            "event_official",
            records.record_id(removed),
            {"event": event["code"], "member": member["code"], "role": clean_role},
        )
    removed["removed"] = True
    return removed
