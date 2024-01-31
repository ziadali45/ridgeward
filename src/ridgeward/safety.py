"""Safety campaigns and signage inspections.

Signs belong to a zone and optionally to a campaign. Inspections drive
the sign's condition and status: a damaged or missing sign needs
repair until an inspection records the repair or replacement, and the
next inspection due date is always derived from the last one.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_CAMPAIGN_FIELDS_TEXT = "id code name theme status starts_on ends_on audience notes"
_CAMPAIGN_FIELDS: tuple[str, ...] = tuple(_CAMPAIGN_FIELDS_TEXT.split())
_SIGN_SELECT = (
    "SELECT s.*, z.code AS zone_code, c.code AS campaign_code FROM signs s "
    "JOIN zones z ON z.id = s.zone_id "
    "LEFT JOIN safety_campaigns c ON c.id = s.campaign_id "
)
_SIGN_FIELDS_TEXT = (
    "id code zone_code campaign_code kind message status condition "
    "installed_on last_inspected_on next_due_on notes"
)
_SIGN_FIELDS: tuple[str, ...] = tuple(_SIGN_FIELDS_TEXT.split())
DEFAULT_INSPECTION_INTERVAL_DAYS = 90


get_campaign = records.code_getter(
    "SELECT * FROM safety_campaigns WHERE code = ?",
    _CAMPAIGN_FIELDS,
    "safety campaign",
    "campaign_not_found",
)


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
    clean_code = validation.require_code(code, "campaign code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_theme = validation.require_choice(theme, "theme", vocab.CAMPAIGN_THEMES)
    clean_status = validation.require_choice(status, "status", vocab.CAMPAIGN_STATUSES)
    starts = timeutil.parse_date(starts_on, "starts_on")
    ends = timeutil.parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError("ends_on must not precede starts_on", code="campaign_window_invalid")
    clean_audience = validation.optional_text(audience, "audience", max_length=200)
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        records.ensure_code_available(
            store.conn,
            "safety_campaigns",
            clean_code,
            label="safety campaign",
            error_code="duplicate_campaign_code",
        )
        store.insert_register(
            actor,
            "safety_campaign",
            "INSERT INTO safety_campaigns(code, name, theme, status, starts_on, ends_on, "
            "audience, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_theme,
                clean_status,
                timeutil.format_date(starts),
                timeutil.format_date(ends),
                clean_audience,
                clean_notes,
            ),
            clean_code,
        )
    return get_campaign(store.conn, clean_code)


def _campaign_guard(_store: Store, campaign: dict[str, object], _status: str) -> None:
    if campaign["status"] in ("completed", "cancelled"):
        raise ConflictError(
            f"campaign {campaign['code']} is {campaign['status']} and cannot reopen",
            code="campaign_closed",
        )


set_campaign_status = records.status_setter(
    get_campaign,
    vocab.CAMPAIGN_STATUSES,
    "safety_campaigns",
    "safety_campaign",
    "campaign",
    guard=_campaign_guard,
)


list_campaigns = listing(
    "SELECT * FROM safety_campaigns ",
    _CAMPAIGN_FIELDS,
    (("status", "status", vocab.CAMPAIGN_STATUSES), ("theme", "theme", vocab.CAMPAIGN_THEMES)),
    search_columns=(),
    order_by="starts_on, code",
)


get_sign = records.code_getter(
    _SIGN_SELECT + "WHERE s.code = ?", _SIGN_FIELDS, "sign", "sign_not_found"
)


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
    clean_code = validation.require_code(code, "sign code")
    clean_kind = validation.require_choice(kind, "kind", vocab.SIGN_KINDS)
    clean_message = validation.require_text(message, "message", max_length=300)
    installed = (
        timeutil.parse_date(installed_on, "installed_on") if installed_on else timeutil.today_utc()
    )
    if installed > timeutil.today_utc():
        raise ValidationError("installed_on must not be in the future", code="date_in_future")
    clean_interval = validation.require_int(
        inspection_interval_days, "inspection_interval_days", minimum=7, maximum=730
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        campaign_pk = None
        if campaign_code:
            campaign_pk = records.record_id(get_campaign(store.conn, campaign_code))
        records.ensure_code_available(
            store.conn, "signs", clean_code, label="sign", error_code="duplicate_sign_code"
        )
        store.insert_audited(
            actor,
            "create",
            "sign",
            "INSERT INTO signs(code, zone_id, campaign_id, kind, message, status, condition, "
            "installed_on, next_due_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'in_place', 'good', ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone["id"],
                campaign_pk,
                clean_kind,
                clean_message,
                timeutil.format_date(installed),
                timeutil.format_date(installed + timedelta(days=clean_interval)),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "zone": zone_code},
        )
    return get_sign(store.conn, clean_code)


def list_signs(
    conn: records.Connection,
    *,
    zone_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = validation.optional_choice(status, "status", vocab.SIGN_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.SIGN_KINDS)
    return records.list_rows(
        conn,
        _SIGN_SELECT + "WHERE (? IS NULL OR s.zone_id = ?) AND (? IS NULL OR s.status = ?) "
        "AND (? IS NULL OR s.kind = ?) ORDER BY s.next_due_on IS NULL, s.next_due_on, s.code",
        (zone_pk, zone_pk, clean_status, clean_status, clean_kind, clean_kind),
        _SIGN_FIELDS,
    )
