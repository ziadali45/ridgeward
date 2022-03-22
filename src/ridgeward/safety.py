"""Safety campaigns and signage inspections.

Signs belong to a zone and optionally to a campaign. Inspections drive
the sign's condition and status: a damaged or missing sign needs
repair until an inspection records the repair or replacement, and the
next inspection due date is always derived from the last one.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import members, records, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, now_stamp, parse_date, today_utc
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_CAMPAIGN_FIELDS = (
    "id",
    "code",
    "name",
    "theme",
    "status",
    "starts_on",
    "ends_on",
    "audience",
    "notes",
)
_SIGN_SELECT = (
    "SELECT s.*, z.code AS zone_code, c.code AS campaign_code FROM signs s "
    "JOIN zones z ON z.id = s.zone_id "
    "LEFT JOIN safety_campaigns c ON c.id = s.campaign_id "
)
_SIGN_FIELDS = (
    "id",
    "code",
    "zone_code",
    "campaign_code",
    "kind",
    "message",
    "status",
    "condition",
    "installed_on",
    "last_inspected_on",
    "next_due_on",
    "notes",
)
_INSPECTION_FIELDS = (
    "id",
    "sign_code",
    "inspector_code",
    "inspected_on",
    "condition",
    "action",
    "notes",
)
DEFAULT_INSPECTION_INTERVAL_DAYS = 90


def get_campaign(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        "SELECT * FROM safety_campaigns WHERE code = ?",
        code,
        "safety campaign",
        "campaign_not_found",
    )
    return records.row_dict(row, _CAMPAIGN_FIELDS)


def create_campaign(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    theme: str,
    starts_on: str,
    ends_on: str,
    status: str = "planned",
    audience: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "campaign code")
    clean_name = require_text(name, "name", max_length=160)
    clean_theme = require_choice(theme, "theme", vocab.CAMPAIGN_THEMES)
    clean_status = require_choice(status, "status", vocab.CAMPAIGN_STATUSES)
    starts = parse_date(starts_on, "starts_on")
    ends = parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError("ends_on must not precede starts_on", code="campaign_window_invalid")
    clean_audience = optional_text(audience, "audience", max_length=200)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn,
            "safety_campaigns",
            clean_code,
            label="safety campaign",
            error_code="duplicate_campaign_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO safety_campaigns(code, name, theme, status, starts_on, ends_on, "
            "audience, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_theme,
                clean_status,
                format_date(starts),
                format_date(ends),
                clean_audience,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "safety_campaign", new_id, {"code": clean_code})
    return get_campaign(store.conn, clean_code)


def set_campaign_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.CAMPAIGN_STATUSES)
    with store.write_transaction():
        campaign = get_campaign(store.conn, code)
        if campaign["status"] == clean_status:
            raise ValidationError(
                f"campaign {campaign['code']} is already {clean_status}", code="no_changes"
            )
        if campaign["status"] in ("completed", "cancelled"):
            raise ConflictError(
                f"campaign {campaign['code']} is {campaign['status']} and cannot reopen",
                code="campaign_closed",
            )
        store.conn.execute(
            "UPDATE safety_campaigns SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, now_stamp(), campaign["id"]),
        )
        store.audit(
            actor,
            "status",
            "safety_campaign",
            records.record_id(campaign),
            {"code": campaign["code"], "from": campaign["status"], "to": clean_status},
        )
    return get_campaign(store.conn, code)


def list_campaigns(
    conn: sqlite3.Connection, *, status: str | None = None, theme: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.CAMPAIGN_STATUSES)
    clean_theme = optional_choice(theme, "theme", vocab.CAMPAIGN_THEMES)
    return records.list_rows(
        conn,
        "SELECT * FROM safety_campaigns WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR theme = ?) ORDER BY starts_on, code",
        (clean_status, clean_status, clean_theme, clean_theme),
        _CAMPAIGN_FIELDS,
    )


def get_sign(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SIGN_SELECT + "WHERE s.code = ?", code, "sign", "sign_not_found"
    )
    return records.row_dict(row, _SIGN_FIELDS)


def create_sign(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    kind: str,
    message: str,
    campaign_code: str | None = None,
    installed_on: str | None = None,
    inspection_interval_days: int = DEFAULT_INSPECTION_INTERVAL_DAYS,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "sign code")
    clean_kind = require_choice(kind, "kind", vocab.SIGN_KINDS)
    clean_message = require_text(message, "message", max_length=300)
    installed = parse_date(installed_on, "installed_on") if installed_on else today_utc()
    if installed > today_utc():
        raise ValidationError("installed_on must not be in the future", code="date_in_future")
    clean_interval = require_int(
        inspection_interval_days, "inspection_interval_days", minimum=7, maximum=730
    )
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        campaign_pk = None
        if campaign_code:
            campaign_pk = records.record_id(get_campaign(store.conn, campaign_code))
        records.ensure_code_available(
            store.conn, "signs", clean_code, label="sign", error_code="duplicate_sign_code"
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO signs(code, zone_id, campaign_id, kind, message, status, condition, "
            "installed_on, next_due_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'in_place', 'good', ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone["id"],
                campaign_pk,
                clean_kind,
                clean_message,
                format_date(installed),
                format_date(installed + timedelta(days=clean_interval)),
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "sign", new_id, {"code": clean_code, "zone": zone_code})
    return get_sign(store.conn, clean_code)


def list_signs(
    conn: sqlite3.Connection,
    *,
    zone_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = optional_choice(status, "status", vocab.SIGN_STATUSES)
    clean_kind = optional_choice(kind, "kind", vocab.SIGN_KINDS)
    return records.list_rows(
        conn,
        _SIGN_SELECT + "WHERE (? IS NULL OR s.zone_id = ?) AND (? IS NULL OR s.status = ?) "
        "AND (? IS NULL OR s.kind = ?) ORDER BY s.next_due_on IS NULL, s.next_due_on, s.code",
        (zone_pk, zone_pk, clean_status, clean_status, clean_kind, clean_kind),
        _SIGN_FIELDS,
    )


def inspect_sign(
    store: Store,
    actor: str,
    *,
    sign_code: str,
    condition: str,
    action: str = "none",
    inspector_code: str | None = None,
    inspected_on: str | None = None,
    interval_days: int = DEFAULT_INSPECTION_INTERVAL_DAYS,
    notes: str = "",
) -> dict[str, object]:
    clean_condition = require_choice(condition, "condition", vocab.SIGN_CONDITIONS)
    clean_action = require_choice(action, "action", vocab.INSPECTION_ACTIONS)
    inspected = parse_date(inspected_on, "inspected_on") if inspected_on else today_utc()
    if inspected > today_utc():
        raise ValidationError("inspected_on must not be in the future", code="date_in_future")
    clean_interval = require_int(interval_days, "interval_days", minimum=7, maximum=730)
    clean_notes = optional_text(notes, "notes")
    if clean_action in ("repaired", "replaced") and clean_condition in ("damaged", "missing"):
        raise ValidationError(
            f"a {clean_action} sign cannot still be recorded as {clean_condition}",
            code="inspection_condition_conflict",
        )
    with store.write_transaction():
        sign = get_sign(store.conn, sign_code)
        if sign["status"] == "removed" and clean_action != "replaced":
            raise ConflictError(
                f"sign {sign['code']} is removed; only a replacement inspection applies",
                code="sign_removed",
            )
        inspector_pk = members.member_id(store.conn, inspector_code) if inspector_code else None
        new_id = records.insert(
            store.conn,
            "INSERT INTO sign_inspections(sign_id, inspector_member_id, inspected_on, "
            "condition, action, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                sign["id"],
                inspector_pk,
                format_date(inspected),
                clean_condition,
                clean_action,
                clean_notes,
                now_stamp(),
            ),
        )
        if clean_action == "removed" or clean_condition == "missing":
            new_status = "removed" if clean_action == "removed" else "needs_repair"
        elif clean_condition in ("damaged", "faded", "obscured") and clean_action == "none":
            new_status = "needs_repair"
        else:
            new_status = "in_place"
        store.conn.execute(
            "UPDATE signs SET status = ?, condition = ?, last_inspected_on = ?, "
            "next_due_on = ?, updated_at = ? WHERE id = ?",
            (
                new_status,
                clean_condition,
                format_date(inspected),
                format_date(inspected + timedelta(days=clean_interval)),
                now_stamp(),
                sign["id"],
            ),
        )
        store.audit(
            actor,
            "sign_inspection",
            "sign",
            records.record_id(sign),
            {
                "code": sign["code"],
                "condition": clean_condition,
                "action": clean_action,
                "status": new_status,
            },
        )
    row = store.conn.execute(
        "SELECT i.*, s.code AS sign_code, m.code AS inspector_code FROM sign_inspections i "
        "JOIN signs s ON s.id = i.sign_id "
        "LEFT JOIN members m ON m.id = i.inspector_member_id WHERE i.id = ?",
        (new_id,),
    ).fetchone()
    inspection = records.row_dict(row, _INSPECTION_FIELDS)
    inspection["sign_status"] = new_status
    return inspection


def list_inspections(conn: sqlite3.Connection, sign_code: str) -> list[dict[str, object]]:
    sign = get_sign(conn, sign_code)
    return records.list_rows(
        conn,
        "SELECT i.*, s.code AS sign_code, m.code AS inspector_code FROM sign_inspections i "
        "JOIN signs s ON s.id = i.sign_id "
        "LEFT JOIN members m ON m.id = i.inspector_member_id "
        "WHERE i.sign_id = ? ORDER BY i.inspected_on DESC, i.id DESC",
        (sign["id"],),
        _INSPECTION_FIELDS,
    )


def overdue_signs(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """In-place signs past their inspection due date, worst first."""
    return records.list_rows(
        conn,
        _SIGN_SELECT + "WHERE s.status != 'removed' AND s.next_due_on IS NOT NULL "
        "AND s.next_due_on < date('now') ORDER BY s.next_due_on, s.code",
        (),
        _SIGN_FIELDS,
    )


def safety_summary(conn: sqlite3.Connection) -> dict[str, object]:
    campaigns = conn.execute(
        "SELECT status, COUNT(*) AS n FROM safety_campaigns GROUP BY status"
    ).fetchall()
    signs = conn.execute("SELECT status, COUNT(*) AS n FROM signs GROUP BY status").fetchall()
    overdue = overdue_signs(conn)
    return {
        "campaigns_by_status": {row["status"]: row["n"] for row in campaigns},
        "signs_by_status": {row["status"]: row["n"] for row in signs},
        "overdue_inspections": [sign["code"] for sign in overdue],
        "needs_repair": [sign["code"] for sign in list_signs(conn, status="needs_repair")],
    }
