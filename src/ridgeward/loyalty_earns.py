"""Loyalty point earn events: exact lots with expiry.

Each earn is a lot: source kind, exact spend cents or base
points, the tier derived at the earn date before this lot,
the best campaign covering the date and source, one half-up
rounding into final points, and an expiry date a stated
number of calendar months out. Spend sources require spend
and forbid base points; bonus sources the reverse, so a lot
never carries two competing bases. Voiding is terminal,
states why, and is refused once any completed redemption has
taken points from the lot: history that paid for a reward
does not vanish.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.loyalty_common import (
    account_state,
    best_campaign,
    expiry_on,
    lots_with_remaining,
    points_for,
    register,
    remaining_on,
    require_active_member,
)
from ridgeward.loyalty_members import get_member
from ridgeward.records_core import field_tuple
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import (
    BASE_MULTIPLIER_BPS,
    DEFAULT_EXPIRY_MONTHS,
    EARN_SOURCES,
    MAX_BASE_POINTS,
    MAX_EXPIRY_MONTHS,
    MAX_SPEND_CENTS,
    MIN_EXPIRY_MONTHS,
    SPEND_SOURCES,
)

_EARN_SELECT = (
    "SELECT e.*, m.code AS member_code, c.code AS campaign_code "
    "FROM loyalty_earns e JOIN loyalty_members m ON m.id = e.member_id "
    "LEFT JOIN loyalty_campaigns c ON c.id = e.campaign_id "
)
_EARN_FIELDS: tuple[str, ...] = field_tuple(
    "id code member_code source_kind spend_cents base_points_x100 tier_code "
    "tier_multiplier_bps campaign_code campaign_multiplier_bps points "
    "earned_on expiry_months expires_on reference status status_reason notes"
)


def _earn_view(row: dict[str, object], as_of: date) -> dict[str, object]:
    earn = {field: row[field] for field in _EARN_FIELDS}
    expires = timeutil.parse_stored_date(str(earn["expires_on"]))
    earn["remaining_points"] = remaining_on(row, as_of) if earn["status"] == "posted" else 0
    earn["is_expired"] = earn["status"] == "posted" and expires < as_of
    earn["days_to_expiry"] = (expires - as_of).days
    return earn


def get_earn(conn: sqlite3.Connection, code: str, as_of: str | None = None) -> dict[str, object]:
    clean = validation.require_code(code, "earn code")
    for lot in lots_with_remaining(conn):
        if lot["code"] == clean:
            return _earn_view(lot, dc.as_of_date(as_of))
    raise NotFoundError(f"no loyalty earn with code {clean}", code="loyalty_earn_not_found")


def _base_points_x100(
    source: str, spend_cents: int | None, base_points: int | None
) -> tuple[int, int]:
    """The lot's exact base in hundredths, and its spend cents."""
    if source in SPEND_SOURCES:
        if base_points is not None:
            raise ValidationError(
                f"source {source} earns from spend, not base points",
                code="invalid_earn_basis",
            )
        spend = validation.require_int(
            spend_cents, "spend_cents", minimum=1, maximum=MAX_SPEND_CENTS
        )
        return spend, spend
    if spend_cents is not None:
        raise ValidationError(
            f"source {source} earns from base points, not spend",
            code="invalid_earn_basis",
        )
    base = validation.require_int(base_points, "base_points", minimum=1, maximum=MAX_BASE_POINTS)
    return base * 100, 0


def create_earn(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    source_kind: str,
    spend_cents: int | None = None,
    base_points: int | None = None,
    earned_on: str | None = None,
    expiry_months: int = DEFAULT_EXPIRY_MONTHS,
    reference: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "earn code")
    source = validation.require_choice(source_kind, "source_kind", EARN_SOURCES)
    base_x100, spend = _base_points_x100(source, spend_cents, base_points)
    earned = timeutil.parse_date(earned_on, "earned_on") if earned_on else timeutil.today_utc()
    months = validation.require_int(
        expiry_months,
        "expiry_months",
        minimum=MIN_EXPIRY_MONTHS,
        maximum=MAX_EXPIRY_MONTHS,
    )
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        require_active_member(member, "earn points")
        if earned < timeutil.parse_stored_date(str(member["enrolled_on"])):
            raise ConflictError(
                f"earn date {earned} is before member {member['code']} "
                f"enrolled {member['enrolled_on']}",
                code="earn_before_enrolment",
            )
        state = account_state(store.conn, int(str(member["id"])), earned)
        tier_bps = num(state, "tier_multiplier_bps")
        campaign = best_campaign(store.conn, source, earned)
        campaign_bps = num(campaign, "multiplier_bps") if campaign else BASE_MULTIPLIER_BPS
        points = points_for(base_x100, tier_bps, campaign_bps)
        if points < 1:
            raise ValidationError(
                "earn rounds to zero points at the current multipliers",
                code="earn_rounds_to_zero",
            )
        register(
            store,
            actor,
            "earn",
            clean_code,
            columns=(
                "code member_id source_kind spend_cents base_points_x100 tier_code "
                "tier_multiplier_bps campaign_id campaign_multiplier_bps points earned_on "
                "expiry_months expires_on reference status notes "
            ),
            literals={"status": "posted"},
            values=(
                clean_code,
                member["id"],
                source,
                spend,
                base_x100,
                state["tier_code"],
                tier_bps,
                campaign["id"] if campaign else None,
                campaign_bps,
                points,
                timeutil.format_date(earned),
                months,
                timeutil.format_date(expiry_on(earned, months)),
                validation.optional_text(reference, "reference", max_length=120),
                dc.clean_notes(notes),
            ),
        )
    return get_earn(store.conn, clean_code, timeutil.format_date(earned))
