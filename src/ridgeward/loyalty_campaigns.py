"""Loyalty campaigns: bonus multiplier windows, exact dates.

A campaign multiplies earns of one source kind (or every
source when unscoped) whose earn date falls inside its
inclusive window. Campaigns never stack: the best multiplier
covering an earn applies and is snapshotted on the lot, so
retuning or cancelling a campaign changes future earns only,
including backdated ones posted after cancellation. Windows
are at most a leap year long, so a forgotten campaign cannot
bonus forever.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import records, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.loyalty_common import (
    apply_register_update,
    clean_name,
    clean_notes,
    register,
    require_reason,
    window_rows,
)
from ridgeward.store import Store
from ridgeward.vocab_loyalty import (
    CAMPAIGN_STATUSES,
    CAMPAIGN_TRANSITIONS,
    EARN_SOURCES,
    MAX_CAMPAIGN_DAYS,
    MAX_MULTIPLIER_BPS,
    MIN_MULTIPLIER_BPS,
)

_CAMPAIGN_SELECT = (
    "SELECT c.*, "
    "(SELECT COUNT(*) FROM loyalty_earns e WHERE e.campaign_id = c.id "
    "AND e.status = 'posted') AS earns_count, "
    "(SELECT COALESCE(SUM(e.points), 0) FROM loyalty_earns e "
    "WHERE e.campaign_id = c.id AND e.status = 'posted') AS points_posted, "
    "(SELECT COUNT(DISTINCT e.member_id) FROM loyalty_earns e "
    "WHERE e.campaign_id = c.id AND e.status = 'posted') AS members_count "
    "FROM loyalty_campaigns c "
)
_CAMPAIGN_FIELDS_TEXT = (
    "id code name source_kind multiplier_bps starts_on ends_on status "
    "status_reason earns_count points_posted members_count notes"
)
_CAMPAIGN_FIELDS: tuple[str, ...] = tuple(_CAMPAIGN_FIELDS_TEXT.split())


def _campaign_dict(row: sqlite3.Row) -> dict[str, object]:
    campaign = records.row_dict(row, _CAMPAIGN_FIELDS)
    starts = timeutil.parse_stored_date(str(campaign["starts_on"]))
    ends = timeutil.parse_stored_date(str(campaign["ends_on"]))
    campaign["window_days"] = (ends - starts).days + 1
    return campaign


def get_campaign(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _CAMPAIGN_SELECT + "WHERE c.code = ?",
        code,
        "loyalty campaign",
        "loyalty_campaign_not_found",
    )
    return _campaign_dict(row)


def _require_window(starts: date, ends: date) -> None:
    if ends < starts:
        raise ValidationError(
            f"ends_on {ends} is before starts_on {starts}", code="invalid_interval"
        )
    if (ends - starts).days + 1 > MAX_CAMPAIGN_DAYS:
        raise ValidationError(
            f"campaign window {(ends - starts).days + 1} days exceeds "
            f"{MAX_CAMPAIGN_DAYS}",
            code="campaign_window_too_long",
        )


def create_campaign(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    multiplier_bps: int,
    starts_on: str,
    ends_on: str,
    source_kind: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "campaign code")
    starts = timeutil.parse_date(starts_on, "starts_on")
    ends = timeutil.parse_date(ends_on, "ends_on")
    _require_window(starts, ends)
    values = (
        clean_code,
        clean_name(name),
        validation.optional_choice(source_kind, "source_kind", EARN_SOURCES),
        validation.require_int(
            multiplier_bps,
            "multiplier_bps",
            minimum=MIN_MULTIPLIER_BPS,
            maximum=MAX_MULTIPLIER_BPS,
        ),
        timeutil.format_date(starts),
        timeutil.format_date(ends),
        clean_notes(notes),
    )
    with store.write_transaction():
        register(
            store,
            actor,
            "campaign",
            clean_code,
            sql=(
                "INSERT INTO loyalty_campaigns(code, name, source_kind, "
                "multiplier_bps, starts_on, ends_on, status, notes, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=values,
        )
    return get_campaign(store.conn, clean_code)


def list_campaigns(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    source_kind: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Campaigns overlapping a window, with earn totals."""
    rows = window_rows(
        conn,
        _CAMPAIGN_SELECT,
        equals=(
            ("c.status", validation.optional_choice(status, "status", CAMPAIGN_STATUSES)),
            (
                "c.source_kind",
                validation.optional_choice(source_kind, "source_kind", EARN_SOURCES),
            ),
        ),
        date_column="c.starts_on",
        from_on=from_on,
        to_on=to_on,
        order_by="c.starts_on, c.code",
    )
    return [_campaign_dict(row) for row in rows]


def update_campaign(
    store: Store,
    actor: str,
    campaign_code: str,
    *,
    name: str | None = None,
    multiplier_bps: int | None = None,
    starts_on: str | None = None,
    ends_on: str | None = None,
    source_kind: str | None = None,
    clear_source: bool = False,
    status: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Retune a window or cancel terminally, stating why."""
    if clear_source and source_kind:
        raise ValidationError(
            "state only one of --source or --clear-source", code="invalid_source"
        )
    clean_status = (
        validation.require_choice(status, "status", CAMPAIGN_STATUSES)
        if status
        else None
    )
    clean_reason = (
        require_reason(reason, "cancel a loyalty campaign")
        if clean_status == "cancelled"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name),
        (
            "multiplier_bps",
            multiplier_bps,
            validation.bounded("multiplier_bps", MAX_MULTIPLIER_BPS, MIN_MULTIPLIER_BPS),
        ),
        ("notes", notes, clean_notes),
    )
    if starts_on:
        updates["starts_on"] = timeutil.format_date(
            timeutil.parse_date(starts_on, "starts_on")
        )
    if ends_on:
        updates["ends_on"] = timeutil.format_date(timeutil.parse_date(ends_on, "ends_on"))
    if clear_source:
        updates["source_kind"] = None
    elif source_kind:
        updates["source_kind"] = validation.require_choice(
            source_kind, "source_kind", EARN_SOURCES
        )
    with store.write_transaction():
        campaign = get_campaign(store.conn, campaign_code)
        starts = timeutil.parse_stored_date(
            str(updates.get("starts_on", campaign["starts_on"]))
        )
        ends = timeutil.parse_stored_date(str(updates.get("ends_on", campaign["ends_on"])))
        _require_window(starts, ends)
        comparable = {
            key: campaign[key] for key in _CAMPAIGN_FIELDS if key in campaign
        }
        apply_register_update(
            store,
            actor,
            "campaign",
            comparable,
            updates,
            status=clean_status,
            reason=clean_reason,
            transitions=CAMPAIGN_TRANSITIONS,
            label="loyalty campaign",
        )
    return get_campaign(store.conn, campaign_code)

