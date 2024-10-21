"""Safety campaigns.

The sign register lives in ``safety_signs`` and inspections
in ``safety_inspections``; campaigns -- theme, window, and
audience -- register and advance here.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store
from ridgeward.vocab import CAMPAIGN_STATUSES, CAMPAIGN_THEMES

_CAMPAIGN_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name theme status starts_on ends_on audience notes"
)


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
    clean_theme = validation.require_choice(theme, "theme", CAMPAIGN_THEMES)
    clean_status = validation.require_choice(status, "status", CAMPAIGN_STATUSES)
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
    CAMPAIGN_STATUSES,
    "safety_campaigns",
    "safety_campaign",
    "campaign",
    guard=_campaign_guard,
)


list_campaigns = listing(
    "SELECT * FROM safety_campaigns ",
    _CAMPAIGN_FIELDS,
    (("status", "status", CAMPAIGN_STATUSES), ("theme", "theme", CAMPAIGN_THEMES)),
    search_columns=(),
    order_by="starts_on, code",
)
