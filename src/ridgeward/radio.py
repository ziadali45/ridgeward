"""Radio channels, communications log, and member radio checks.

Emergency and medical traffic must name the incident it belongs to, so
the log can be replayed against the incident timeline. A retired
channel takes no new traffic; restricted channels refuse routine
traffic so emergency capacity stays clear.
"""

from __future__ import annotations

import re
import sqlite3

from ridgeward import incidents, members, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_stamp, now_utc, parse_datetime
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_CHANNEL_FIELDS = ("id", "code", "name", "frequency", "purpose", "status", "notes")
_LOG_SELECT = (
    "SELECT l.*, c.code AS channel_code, i.code AS incident_code FROM radio_log l "
    "JOIN radio_channels c ON c.id = l.channel_id "
    "LEFT JOIN incidents i ON i.id = l.incident_id "
)
_LOG_FIELDS = (
    "id",
    "channel_code",
    "incident_code",
    "logged_at",
    "from_call",
    "to_call",
    "kind",
    "message",
)
_CHECK_FIELDS = ("id", "channel_code", "member_code", "checked_at", "result", "location")
# VHF/UHF style frequency in MHz with up to four decimals, e.g. 146.520.
FREQUENCY_PATTERN = re.compile(r"^\d{2,3}\.\d{1,4}$")


def get_channel(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        "SELECT * FROM radio_channels WHERE code = ?",
        code,
        "radio channel",
        "channel_not_found",
    )
    return records.row_dict(row, _CHANNEL_FIELDS)


def create_channel(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    frequency: str,
    purpose: str = "patrol",
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "channel code")
    clean_name = require_text(name, "name", max_length=120)
    clean_frequency = require_text(frequency, "frequency", max_length=16)
    if not FREQUENCY_PATTERN.match(clean_frequency):
        raise ValidationError(
            f"frequency must look like 146.520 MHz, got {frequency!r}", code="invalid_frequency"
        )
    clean_purpose = require_choice(purpose, "purpose", vocab.CHANNEL_PURPOSES)
    clean_status = require_choice(status, "status", vocab.CHANNEL_STATUSES)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        clash = store.conn.execute(
            "SELECT code FROM radio_channels WHERE frequency = ? AND status != 'retired'",
            (clean_frequency,),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"frequency {clean_frequency} is already used by channel {clash['code']}",
                code="duplicate_frequency",
            )
        records.ensure_code_available(
            store.conn,
            "radio_channels",
            clean_code,
            label="radio channel",
            error_code="duplicate_channel_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO radio_channels(code, name, frequency, purpose, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_frequency,
                clean_purpose,
                clean_status,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "radio_channel", new_id, {"code": clean_code})
    return get_channel(store.conn, clean_code)


def set_channel_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.CHANNEL_STATUSES)
    with store.write_transaction():
        channel = get_channel(store.conn, code)
        if channel["status"] == clean_status:
            raise ValidationError(
                f"channel {channel['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE radio_channels SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, now_stamp(), channel["id"]),
        )
        store.audit(
            actor,
            "status",
            "radio_channel",
            records.record_id(channel),
            {"code": channel["code"], "from": channel["status"], "to": clean_status},
        )
    return get_channel(store.conn, code)


def list_channels(
    conn: sqlite3.Connection, *, status: str | None = None, purpose: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.CHANNEL_STATUSES)
    clean_purpose = optional_choice(purpose, "purpose", vocab.CHANNEL_PURPOSES)
    return records.list_rows(
        conn,
        "SELECT * FROM radio_channels WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR purpose = ?) ORDER BY code",
        (clean_status, clean_status, clean_purpose, clean_purpose),
        _CHANNEL_FIELDS,
    )


def _usable_channel(store: Store, code: str, *, routine: bool) -> dict[str, object]:
    channel = get_channel(store.conn, code)
    if channel["status"] == "retired":
        raise ConflictError(f"channel {channel['code']} is retired", code="channel_retired")
    if routine and channel["status"] == "restricted":
        raise ConflictError(
            f"channel {channel['code']} is restricted to emergency traffic",
            code="channel_restricted",
        )
    return channel


def log_message(
    store: Store,
    actor: str,
    *,
    channel_code: str,
    from_call: str,
    to_call: str,
    message: str,
    kind: str = "routine",
    incident_code: str | None = None,
    logged_at: str | None = None,
) -> dict[str, object]:
    clean_from = require_text(from_call, "from_call", max_length=60)
    clean_to = require_text(to_call, "to_call", max_length=60)
    if clean_from.casefold() == clean_to.casefold():
        raise ValidationError("from_call and to_call must differ", code="radio_self_call")
    clean_message = require_text(message, "message", max_length=1000)
    clean_kind = require_choice(kind, "kind", vocab.RADIO_LOG_KINDS)
    if clean_kind in ("emergency", "medical") and not incident_code:
        raise ValidationError(
            f"{clean_kind} traffic must name its incident", code="incident_required"
        )
    logged = parse_datetime(logged_at, "logged_at") if logged_at else now_utc()
    if logged > now_utc():
        raise ValidationError("logged_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        channel = _usable_channel(store, channel_code, routine=clean_kind == "routine")
        incident_pk = None
        if incident_code:
            incident_pk = records.record_id(incidents.get_incident(store.conn, incident_code))
        new_id = records.insert(
            store.conn,
            "INSERT INTO radio_log(channel_id, incident_id, logged_at, from_call, to_call, "
            "kind, message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                channel["id"],
                incident_pk,
                format_datetime(logged),
                clean_from,
                clean_to,
                clean_kind,
                clean_message,
                now_stamp(),
            ),
        )
        store.audit(
            actor,
            "radio_log",
            "radio_channel",
            records.record_id(channel),
            {"code": channel["code"], "kind": clean_kind, "log_id": new_id},
        )
    row = store.conn.execute(_LOG_SELECT + "WHERE l.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _LOG_FIELDS)


def list_log(
    conn: sqlite3.Connection,
    *,
    channel_code: str | None = None,
    incident_code: str | None = None,
    kind: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    channel_pk = records.record_id(get_channel(conn, channel_code)) if channel_code else None
    incident_pk = (
        records.record_id(incidents.get_incident(conn, incident_code)) if incident_code else None
    )
    clean_kind = optional_choice(kind, "kind", vocab.RADIO_LOG_KINDS)
    clean_limit = require_int(limit, "limit", minimum=1, maximum=5000)
    return records.list_rows(
        conn,
        _LOG_SELECT + "WHERE (? IS NULL OR l.channel_id = ?) AND (? IS NULL OR l.incident_id = ?) "
        "AND (? IS NULL OR l.kind = ?) ORDER BY l.logged_at, l.id LIMIT ?",
        (
            channel_pk,
            channel_pk,
            incident_pk,
            incident_pk,
            clean_kind,
            clean_kind,
            clean_limit,
        ),
        _LOG_FIELDS,
    )


def record_check(
    store: Store,
    actor: str,
    *,
    channel_code: str,
    member_code: str,
    result: str,
    location: str = "",
    checked_at: str | None = None,
) -> dict[str, object]:
    clean_result = require_choice(result, "result", vocab.RADIO_CHECK_RESULTS)
    clean_location = optional_text(location, "location", max_length=200)
    checked = parse_datetime(checked_at, "checked_at") if checked_at else now_utc()
    if checked > now_utc():
        raise ValidationError("checked_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        channel = _usable_channel(store, channel_code, routine=False)
        member = members.get_member(store.conn, member_code)
        new_id = records.insert(
            store.conn,
            "INSERT INTO radio_checks(channel_id, member_id, checked_at, result, location, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                channel["id"],
                member["id"],
                format_datetime(checked),
                clean_result,
                clean_location,
                now_stamp(),
            ),
        )
        store.audit(
            actor,
            "radio_check",
            "member",
            records.record_id(member),
            {"member": member["code"], "channel": channel["code"], "result": clean_result},
        )
    row = store.conn.execute(
        "SELECT c.*, ch.code AS channel_code, m.code AS member_code FROM radio_checks c "
        "JOIN radio_channels ch ON ch.id = c.channel_id "
        "JOIN members m ON m.id = c.member_id WHERE c.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _CHECK_FIELDS)


def list_checks(
    conn: sqlite3.Connection, *, member_code: str | None = None, result: str | None = None
) -> list[dict[str, object]]:
    member_pk = members.member_id(conn, member_code) if member_code else None
    clean_result = optional_choice(result, "result", vocab.RADIO_CHECK_RESULTS)
    return records.list_rows(
        conn,
        "SELECT c.*, ch.code AS channel_code, m.code AS member_code FROM radio_checks c "
        "JOIN radio_channels ch ON ch.id = c.channel_id "
        "JOIN members m ON m.id = c.member_id "
        "WHERE (? IS NULL OR c.member_id = ?) AND (? IS NULL OR c.result = ?) "
        "ORDER BY c.checked_at DESC, c.id DESC",
        (member_pk, member_pk, clean_result, clean_result),
        _CHECK_FIELDS,
    )


def radio_summary(conn: sqlite3.Connection, *, stale_hours: int = 12) -> dict[str, object]:
    """Traffic by kind and active members with no recent clear check."""
    clean_hours = require_int(stale_hours, "stale_hours", minimum=1, maximum=168)
    traffic = conn.execute("SELECT kind, COUNT(*) AS n FROM radio_log GROUP BY kind").fetchall()
    stale = conn.execute(
        "SELECT m.code FROM members m WHERE m.status = 'active' AND NOT EXISTS "
        "(SELECT 1 FROM radio_checks c WHERE c.member_id = m.id AND c.result = 'clear' "
        "AND c.checked_at >= datetime('now', ?)) ORDER BY m.code",
        (f"-{clean_hours} hours",),
    ).fetchall()
    unreachable = conn.execute(
        "SELECT m.code, MAX(c.checked_at) AS last_at FROM radio_checks c "
        "JOIN members m ON m.id = c.member_id WHERE c.result = 'unreachable' "
        "GROUP BY m.code ORDER BY last_at DESC"
    ).fetchall()
    return {
        "traffic_by_kind": {row["kind"]: row["n"] for row in traffic},
        "members_without_clear_check": [row["code"] for row in stale],
        "unreachable_members": [
            {"member_code": row["code"], "last_unreachable_at": row["last_at"]}
            for row in unreachable
        ],
    }
