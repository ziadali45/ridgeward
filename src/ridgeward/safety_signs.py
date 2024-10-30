"""Safety sign register, split from ``safety``.

Campaigns stay there; signs -- zone, optional campaign,
kind, condition, and the derived next inspection due date
-- register and list on their own. Inspections in
``safety_inspections`` drive condition from here.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ValidationError
from ridgeward.safety import get_campaign
from ridgeward.store import Store

SIGN_SELECT = (
    "SELECT s.*, z.code AS zone_code, c.code AS campaign_code FROM signs s "
    "JOIN zones z ON z.id = s.zone_id "
    "LEFT JOIN safety_campaigns c ON c.id = s.campaign_id "
)


SIGN_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code zone_code campaign_code kind message status condition "
    "installed_on last_inspected_on next_due_on notes"
)


DEFAULT_INSPECTION_INTERVAL_DAYS = 90


get_sign = records.code_getter(
    SIGN_SELECT + "WHERE s.code = ?", SIGN_FIELDS, "sign", "sign_not_found"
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
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        campaign_pk = None
        if campaign_code:
            campaign_pk = records.record_id(get_campaign(store.conn, campaign_code))
        records.ensure_code_available(
            store.conn, "signs", clean_code, label="sign", error_code="duplicate_sign_code"
        )
        store.insert_stamped(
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
        SIGN_SELECT + "WHERE (? IS NULL OR s.zone_id = ?) AND (? IS NULL OR s.status = ?) "
        "AND (? IS NULL OR s.kind = ?) ORDER BY s.next_due_on IS NULL, s.next_due_on, s.code",
        (zone_pk, zone_pk, clean_status, clean_status, clean_kind, clean_kind),
        SIGN_FIELDS,
    )
