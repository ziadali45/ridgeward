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

from datetime import date

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.loyalty_common import (
    creator,
    updater,
)
from ridgeward.store import Store
from ridgeward.tour_common import window_rows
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


def _campaign_dict(row: records.Row) -> dict[str, object]:
    campaign = records.row_dict(row, _CAMPAIGN_FIELDS)
    starts = timeutil.parse_stored_date(str(campaign["starts_on"]))
    ends = timeutil.parse_stored_date(str(campaign["ends_on"]))
    campaign["window_days"] = (ends - starts).days + 1
    return campaign


def get_campaign(conn: records.Connection, code: str) -> dict[str, object]:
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
            f"campaign window {(ends - starts).days + 1} days exceeds {MAX_CAMPAIGN_DAYS}",
            code="campaign_window_too_long",
        )


def _campaign_midcheck(cleaned: dict[str, object]) -> None:
    _require_window(
        timeutil.parse_date(str(cleaned["starts_on"]), "starts_on"),
        timeutil.parse_date(str(cleaned["ends_on"]), "ends_on"),
    )


create_campaign = creator(
    "campaign",
    get_campaign,
    (
        ("code", validation.code_field("campaign code")),
        ("starts_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "starts_on"))),
        ("ends_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "ends_on"))),
        ("notes", dc.clean_notes, ""),
        ("name", dc.clean_name),
        ("source_kind", lambda v: validation.optional_choice(v, "source_kind", EARN_SOURCES), None),
        (
            "multiplier_bps",
            validation.bounded("multiplier_bps", MAX_MULTIPLIER_BPS, MIN_MULTIPLIER_BPS),
        ),
    ),
    "code name source_kind multiplier_bps starts_on ends_on status notes",
    literals={"status": "active"},
    midcheck=("ends_on", _campaign_midcheck),
)


def list_campaigns(
    conn: records.Connection,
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


def _campaign_precheck(kw: dict[str, object]) -> None:
    if kw.get("clear_source") and kw.get("source_kind"):
        raise ValidationError("state only one of --source or --clear-source", code="invalid_source")


def _campaign_derive(kw: dict[str, object], updates: dict[str, object]) -> None:
    if kw.get("starts_on"):
        updates["starts_on"] = timeutil.format_date(
            timeutil.parse_date(str(kw["starts_on"]), "starts_on")
        )
    if kw.get("ends_on"):
        updates["ends_on"] = timeutil.format_date(
            timeutil.parse_date(str(kw["ends_on"]), "ends_on")
        )
    if kw.get("clear_source"):
        updates["source_kind"] = None
    elif kw.get("source_kind"):
        updates["source_kind"] = validation.require_choice(
            str(kw["source_kind"]), "source_kind", EARN_SOURCES
        )


def _campaign_guard(
    _store: Store,
    campaign: dict[str, object],
    updates: dict[str, object],
    _kw: dict[str, object],
) -> None:
    starts = timeutil.parse_stored_date(str(updates.get("starts_on", campaign["starts_on"])))
    ends = timeutil.parse_stored_date(str(updates.get("ends_on", campaign["ends_on"])))
    _require_window(starts, ends)


def _campaign_transform(_store: Store, campaign: dict[str, object]) -> dict[str, object]:
    return {key: campaign[key] for key in _CAMPAIGN_FIELDS if key in campaign}


update_campaign = updater(
    "campaign",
    get_campaign,
    (
        ("name", dc.clean_name),
        (
            "multiplier_bps",
            validation.bounded("multiplier_bps", MAX_MULTIPLIER_BPS, MIN_MULTIPLIER_BPS),
        ),
        ("notes", dc.clean_notes),
    ),
    CAMPAIGN_TRANSITIONS,
    "loyalty campaign",
    status_spec=(CAMPAIGN_STATUSES, ("cancelled",), "cancel a loyalty campaign"),
    precheck=_campaign_precheck,
    derive=_campaign_derive,
    guard=_campaign_guard,
    transform=_campaign_transform,
    extra_defaults={
        "starts_on": None,
        "ends_on": None,
        "source_kind": None,
        "clear_source": False,
    },
)
