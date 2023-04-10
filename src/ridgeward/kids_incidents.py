"""Kids club incident and illness log.

Every incident, illness, injury, or behaviour entry names the
enrolment it happened on, what was done, and whether a parent
has been told. Notification is its own audited step: an entry
logged in the room is not a parent informed until someone marks
it, and the reports keep counting it until then.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.kids_common import (
    window_rows,
)
from ridgeward.kids_enrolments import get_enrolment
from ridgeward.store import Store
from ridgeward.vocab_kids import INCIDENT_KINDS, INCIDENT_SEVERITIES

_INCIDENT_SELECT = (
    "SELECT i.*, e.code AS enrolment_code, e.child_name AS child_name, "
    "e.guardian_name AS guardian_name, e.session_date AS session_date, "
    "r.code AS room_code "
    "FROM kids_incidents i "
    "JOIN kids_enrolments e ON e.id = i.enrolment_id "
    "JOIN kids_rooms r ON r.id = e.room_id "
)
_INCIDENT_FIELDS_TEXT = (
    "id code enrolment_code child_name guardian_name session_date room_code "
    "kind severity occurred_at description action_taken parent_notified "
    "notified_at notes"
)
_INCIDENT_FIELDS: tuple[str, ...] = tuple(_INCIDENT_FIELDS_TEXT.split())


def _incident_dict(row: sqlite3.Row) -> dict[str, object]:
    record = records.row_dict(row, _INCIDENT_FIELDS)
    record["parent_notified"] = bool(record["parent_notified"])
    return record


def get_incident(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _INCIDENT_SELECT + "WHERE i.code = ?", code, "kids incident", "incident_not_found"
    )
    return _incident_dict(row)


def create_incident(
    store: Store,
    actor: str,
    *,
    code: str,
    enrolment_code: str,
    kind: str,
    severity: str,
    description: str,
    occurred_at: str | None = None,
    action_taken: str = "",
    parent_notified: bool = False,
    notes: str = "",
) -> dict[str, object]:
    """Log an incident or illness against one enrolment.

    The moment must fall on the session date, so the log cannot
    attach a Tuesday illness to a Friday enrolment. Marking the
    parent notified at logging time stamps the same moment.
    """
    clean_code = validation.require_code(code, "incident code")
    clean_kind = validation.require_choice(kind, "kind", INCIDENT_KINDS)
    clean_severity = validation.require_choice(severity, "severity", INCIDENT_SEVERITIES)
    clean_description = validation.require_text(description, "description", max_length=500)
    clean_action = validation.optional_text(action_taken, "action_taken", max_length=500)
    occurred = dc.moment(occurred_at, "occurred_at")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        if timeutil.format_date(occurred.date()) != enrolment["session_date"]:
            raise ConflictError(
                f"incident moment is not on session {enrolment['session_date']} "
                f"for enrolment {enrolment['code']}",
                code="session_date_mismatch",
            )
        dc.create_coded(
            store,
            actor,
            table="kids_incidents",
            entity="kids_incident",
            label="kids incident",
            duplicate_code="duplicate_incident_code",
            code=clean_code,
            sql=(
                "INSERT INTO kids_incidents(code, enrolment_id, kind, severity, "
                "occurred_at, description, action_taken, parent_notified, "
                "notified_at, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                enrolment["id"],
                clean_kind,
                clean_severity,
                timeutil.format_datetime(occurred),
                clean_description,
                clean_action,
                1 if parent_notified else 0,
                timeutil.format_datetime(occurred) if parent_notified else None,
                dc.clean_notes(notes),
            ),
        )
    return get_incident(store.conn, clean_code)


def notify_parent(
    store: Store,
    actor: str,
    incident_code: str,
    *,
    at: str | None = None,
) -> dict[str, object]:
    """Mark the parent told, audited; twice is a refusal."""
    notified = dc.moment(at, "at")
    with store.write_transaction():
        incident = get_incident(store.conn, incident_code)
        if incident["parent_notified"]:
            raise ConflictError(
                f"parent already notified for incident {incident['code']} "
                f"at {incident['notified_at']}",
                code="parent_already_notified",
            )
        if notified < timeutil.parse_stored_datetime(str(incident["occurred_at"])):
            raise ConflictError(
                "notification time is before the incident moment",
                code="notification_before_incident",
            )
        store.execute_audited(
            actor,
            "update",
            "kids_incident",
            int(str(incident["id"])),
            "UPDATE kids_incidents SET parent_notified = 1, notified_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(notified), timeutil.now_stamp(), incident["id"]),
            {"code": incident["code"], "fields": ["parent_notified", "notified_at"]},
        )
    return get_incident(store.conn, incident_code)


def list_incidents(
    conn: sqlite3.Connection,
    *,
    enrolment_code: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
    unnotified_only: bool = False,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    enrolment_filter = (
        int(str(get_enrolment(conn, enrolment_code)["id"])) if enrolment_code else None
    )
    rows = window_rows(
        conn,
        _INCIDENT_SELECT,
        equals=(
            ("i.enrolment_id", enrolment_filter),
            ("i.kind", validation.optional_choice(kind, "kind", INCIDENT_KINDS)),
            ("i.severity", validation.optional_choice(severity, "severity", INCIDENT_SEVERITIES)),
            ("i.parent_notified", 0 if unnotified_only else None),
        ),
        date_column="i.occurred_at",
        order_by="i.occurred_at, i.code",
        from_on=from_on,
        to_on=to_on,
    )
    return [_incident_dict(row) for row in rows]
