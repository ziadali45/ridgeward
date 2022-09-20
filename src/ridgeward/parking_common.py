"""Shared mechanics for the parking and shuttle modules.

Exact-cent exit charges, pro-rata permit refunds, plate cleaning,
and headway departure counts. The round-half-up division, pro-rata
share, date-range rule, and audited update mechanics are reused from
the snowmaking, ticketing, and terrain commons rather than copied:
they are the same rules under a second name, and a second
implementation would be a second chance to drift by a cent.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from ridgeward import records, snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as _ticketing
from ridgeward.errors import ValidationError
from ridgeward.store import Store

num = _ticketing.num
pro_rata_cents = _ticketing.pro_rata_cents
ratio_round = snowmaking_common.ratio_round
pct_x10 = snowmaking_common.pct_x10
date_range = snowmaking_common.date_range
apply_updates = terrain_common.apply_updates
as_of_date = terrain_common.as_of_date

_PLATE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,11}$")


def clean_plate(value: str) -> str:
    """A licence plate as scanned: upper case, spaces dropped.

    Plates are the join key between permits, entries, and tow
    records, so ``ab 123`` and ``AB123`` must land as one vehicle,
    while punctuation a scanner could not have read is refused.
    """
    plate = value.strip().upper().replace(" ", "")
    if not _PLATE.match(plate):
        raise ValidationError(
            f"plate must be 2-12 letters, digits, or hyphens, got {value!r}",
            code="invalid_plate",
        )
    return plate


def clean_name(name: str) -> str:
    """A lot, route, or stop display name, validated once."""
    return validation.require_text(name, "name", max_length=160)


def clean_notes(notes: str) -> str:
    """Optional register notes, trimmed and length-checked once."""
    return validation.optional_text(notes, "notes")


def moment(value: str | None, field: str) -> datetime:
    """An optional parking timestamp defaulting to now (UTC)."""
    return timeutil.parse_datetime(value, field) if value else timeutil.now_utc()


def require_reason(reason: str | None, action: str) -> str:
    """Refunds and tow resolutions always say why."""
    text = validation.optional_text(reason, "reason", max_length=300)
    if not text:
        raise ValidationError(f"a reason is required to {action}", code="reason_required")
    return text


def create_coded(
    store: Store,
    actor: str,
    *,
    table: str,
    entity: str,
    label: str,
    duplicate_code: str,
    code: str,
    sql: str,
    values: tuple[object, ...],
) -> None:
    """Register one coded parking row, refusing a taken code.

    Lots, permits, entries, routes, stops, schedules, runs, and
    incidents are all created the same way inside the caller's write
    transaction: check the human code is free, insert with equal
    created/updated stamps, audit the creation with the actor.
    """
    records.ensure_code_available(store.conn, table, code, label, duplicate_code)
    store.insert_register(actor, entity, sql, values, code)


def started_hours(minutes: int) -> int:
    """Whole started hours in a minute count: 61 minutes is two."""
    return (minutes + 59) // 60 if minutes > 0 else 0


def exit_charges(
    *,
    duration_minutes: int,
    hourly_cents: int,
    grace_minutes: int,
    max_stay_minutes: int,
    overstay_cents_per_hour: int,
    lost_ticket_fee_cents: int,
    permit_covered: bool,
    lost_ticket: bool,
) -> dict[str, int]:
    """The exact-cent charge block one exit settles.

    A permit that covered the entry pays no hourly base; anyone else
    pays per started hour past the grace minutes. Minutes beyond
    the lot's max stay are an overstay charged per started hour on
    top, permit or not, because the space was held either way. A
    lost ticket replaces the hourly base with the flat fee -- the
    desk cannot prove the stay it is billing -- while an overstay
    the entry scan does prove still stands.
    """
    billable = max(0, duration_minutes - grace_minutes)
    base = 0 if permit_covered else started_hours(billable) * hourly_cents
    overstay_minutes = max(0, duration_minutes - max_stay_minutes) if max_stay_minutes > 0 else 0
    overstay_hours = started_hours(overstay_minutes)
    overstay_cents = overstay_hours * overstay_cents_per_hour
    lost_cents = lost_ticket_fee_cents if lost_ticket else 0
    if lost_ticket:
        base = 0
    return {
        "base_cents": base,
        "overstay_minutes": overstay_minutes,
        "overstay_hours": overstay_hours,
        "overstay_cents": overstay_cents,
        "lost_ticket_cents": lost_cents,
        "fee_cents": base + overstay_cents + lost_cents,
    }


def refund_cents(price_cents: int, valid_from: date, valid_until: date, refund_on: date) -> int:
    """Pro-rata refund for the validity days after the refund day.

    Refunding before the window starts returns every cent; the
    refund day itself is spent, so a ten-day permit refunded on day
    six returns the four days after it, rounded half up. Refunding
    on the last day returns nothing: no validity is left to sell
    back.
    """
    total_days = (valid_until - valid_from).days + 1
    if refund_on < valid_from:
        return price_cents
    remaining = max(0, (valid_until - refund_on).days)
    return pro_rata_cents(price_cents, remaining, total_days)


def departures(first_minute: int, last_minute: int, headway_minutes: int) -> tuple[int, int]:
    """Departure count and last departure minute for one schedule.

    A 450-1050 window every 30 minutes departs 21 times, last at
    1050; a window the headway does not divide ends at the last
    whole headway inside it, never past the published last minute.
    """
    count = (last_minute - first_minute) // headway_minutes + 1
    return count, first_minute + (count - 1) * headway_minutes


def window_params(
    keys: tuple[object, ...], from_on: str | None, to_on: str | None
) -> tuple[object, ...]:
    """Bound parameters for a list query's equality and date filters.

    The parking list queries share one filter shape -- equality keys
    and an inclusive date window, each spelled ``(? IS NULL OR
    column = ?)`` in the SQL -- so every value travels twice: once
    for the null test, once for the comparison.
    """
    start_day, end_day = date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    params: list[object] = []
    for key in keys:
        params.extend((key, key))
    params.extend((start, start, end, end))
    return tuple(params)
