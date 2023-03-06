"""Shared mechanics for the banquet modules.

Exact-cent booking money, the 25/50/25 deposit schedule,
cancellation tiers by whole days of notice, exact staffing
ratios, and the overlap rule that holds a space and a
coordinator for one event at a time. The generic register
mechanics -- coded creation, audited field updates, date
ranges, set cleaning, name and reason cleaning -- are reused
from the dining and tour commons rather than copied: they are
the same rules under a second name, and a second
implementation would be a second chance to drift by a cent or
an audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import dining_common as _dining
from ridgeward import ticketing_common as _ticketing
from ridgeward import timeutil, tour_common
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_banquet import (
    BOOKING_OCCUPYING_STATUSES,
    CANCELLATION_TIERS,
    DEPOSIT_DUE_DAYS_BEFORE,
    DEPOSIT_SCHEDULE_PCTS,
    GUESTS_PER_BARTENDER,
    GUESTS_PER_CHEF,
    GUESTS_PER_SERVER,
    LAYOUT_CAPACITY_COLUMNS,
)

# Generic register mechanics re-exported under banquet names:
# the dining/tour commons own the rules, this module owns the
# banquet money, schedule, ratio, and overlap rules below.
apply_updates = _dining.apply_updates
as_of_date = _dining.as_of_date
clean_guest = _dining.clean_guest
clean_name = _dining.clean_name
clean_notes = _dining.clean_notes
clean_set = _dining.clean_set
day_summary = _dining.day_summary
moment = _dining.moment
ratio_round = _dining.ratio_round
require_reason = _dining.require_reason
status_counts = _dining.status_counts
stored_list = _dining.stored_list
window_bounds = _dining.window_bounds
num = _ticketing.num
pct_of_cents = _ticketing.pct_of_cents
window_rows = tour_common.window_rows
_create_coded = _dining.create_coded
_audit_status = tour_common.audit_status

__all__ = [
    "apply_updates",
    "as_of_date",
    "booking_money",
    "cancellation_terms",
    "clean_guest",
    "clean_name",
    "clean_notes",
    "clean_set",
    "day_summary",
    "deposit_schedule",
    "layout_capacity",
    "moment",
    "move_status",
    "num",
    "pct_of_cents",
    "ratio_round",
    "register",
    "require_no_overlap",
    "require_reason",
    "required_staffing",
    "staffing_shortfalls",
    "status_counts",
    "stored_list",
    "window_bounds",
    "window_rows",
]


def register(
    store: Store, actor: str, stem: str, code: str, sql: str, values: tuple[object, ...]
) -> None:
    """Create one coded banquet register row, names from its stem.

    Every banquet register -- space, package, coordinator,
    booking, milestone -- shares the table/entity/label/
    duplicate naming shape, so call sites state only the stem,
    the literal SQL, and the values, inside their write
    transaction.
    """
    _create_coded(
        store,
        actor,
        table=f"banquet_{stem}s",
        entity=f"banquet_{stem}",
        label=f"banquet {stem}",
        duplicate_code=f"duplicate_{stem}_code",
        code=code,
        sql=sql,
        values=values,
    )


def move_status(
    store: Store,
    actor: str,
    stem: str,
    record: dict[str, object],
    status: str,
    reason: str,
    extra: dict[str, object] | None = None,
) -> None:
    """Move one coded banquet row's status, audited, names from its stem."""
    _audit_status(
        store,
        actor,
        table=f"banquet_{stem}s",
        entity=f"banquet_{stem}",
        record=record,
        status=status,
        reason=reason,
        extra=extra,
    )


def layout_capacity(space: dict[str, object], layout: str) -> int:
    """Exact guest capacity of one space in one layout."""
    return num(space, LAYOUT_CAPACITY_COLUMNS[layout])


def booking_money(
    rental_cents: int, per_head_cents: int, guests: int, menu_cents: int = 0
) -> dict[str, int]:
    """The exact-cent money block a booking carries.

    Package money is the snapshotted per-head price times the
    exact guest count; the total adds the snapshotted space
    rental and the per-head menu upgrades. No cent is created
    or lost between the figures, and a guest-count change
    re-derives package and menu money from the same snapshots.
    """
    package = per_head_cents * guests
    return {
        "rental_cents": rental_cents,
        "per_head_cents": per_head_cents,
        "package_cents": package,
        "menu_cents": menu_cents,
        "total_cents": rental_cents + package + menu_cents,
    }


def deposit_schedule(total_cents: int, starts_at: datetime) -> list[dict[str, object]]:
    """The 25/50/25 deposit tranches for one total, exact cents.

    The first two tranches round half up on their percents and
    the last takes the remainder, so a 10,001-cent total splits
    2,500 + 5,001 + 2,500 and the tranches always sum back to
    the total. Due dates anchor on the event start: the first
    tranche at booking, then 90 and 14 days before it.
    """
    first = pct_of_cents(total_cents, DEPOSIT_SCHEDULE_PCTS[0])
    second = pct_of_cents(total_cents, DEPOSIT_SCHEDULE_PCTS[1])
    amounts = (first, second, total_cents - first - second)
    labels = ("booking", "midpoint", "final")
    schedule: list[dict[str, object]] = []
    cumulative = 0
    for label, pct, amount, days_before in zip(
        labels, DEPOSIT_SCHEDULE_PCTS, amounts, DEPOSIT_DUE_DAYS_BEFORE, strict=True
    ):
        cumulative += amount
        due_on = (
            None
            if days_before is None
            else timeutil.format_date((starts_at - timedelta(days=days_before)).date())
        )
        schedule.append(
            {
                "label": label,
                "pct": pct,
                "amount_cents": amount,
                "cumulative_cents": cumulative,
                "due_days_before": days_before,
                "due_on": due_on,
            }
        )
    return schedule


def cancellation_terms(
    total_cents: int, paid_cents: int, starts_at: datetime, cancelled_at: datetime
) -> dict[str, int]:
    """Fee, refund, and amount still due for one cancellation.

    Whole days of notice pick the tier -- a tenth kept from
    180 days, a quarter from 90, half from 30, three quarters
    inside the last month -- and the fee rounds half up on the
    booking total. The refund is what was paid beyond the fee
    and the amount due is the fee beyond what was paid; the
    two are never both non-zero.
    """
    notice_days = int((starts_at - cancelled_at).total_seconds()) // 86_400
    fee_pct = next(pct for days, pct in CANCELLATION_TIERS if notice_days >= days)
    fee = pct_of_cents(total_cents, fee_pct)
    return {
        "days_before": notice_days,
        "fee_pct": fee_pct,
        "cancellation_fee_cents": fee,
        "refund_cents": max(0, paid_cents - fee),
        "amount_due_cents": max(0, fee - paid_cents),
    }


def _ceil_div(guests: int, per: int) -> int:
    return -(-guests // per)


def required_staffing(guests: int) -> dict[str, int]:
    """Exact staff counts the ratios demand for one guest count.

    One server per 15 guests, one bartender per 50, one chef
    per 75, each rounded up: 120 guests need exactly 8, 3, and
    2, and the 121st guest pushes servers to 9.
    """
    return {
        "servers": _ceil_div(guests, GUESTS_PER_SERVER),
        "bartenders": _ceil_div(guests, GUESTS_PER_BARTENDER),
        "chefs": _ceil_div(guests, GUESTS_PER_CHEF),
    }


def staffing_shortfalls(guests: int, planned: dict[str, int]) -> dict[str, int]:
    """How far one staffing plan falls short of the ratios."""
    required = required_staffing(guests)
    return {role: max(0, required[role] - planned.get(role, 0)) for role in required}


def require_no_overlap(
    conn: sqlite3.Connection,
    *,
    column: str,
    owner_pk: int,
    owner_label: str,
    starts_at: datetime,
    ends_at: datetime,
    exclude_booking_pk: int | None = None,
) -> None:
    """Refuse double-booking a space or coordinator for one slot.

    Every occupying booking -- enquiry hold, confirmed, or
    completed -- holds its space and coordinator from start to
    end; a start exactly at the previous end is fine and one
    minute earlier is refused, in either direction. The column
    name comes only from literal call sites; values stay bound.
    """
    occupying = ", ".join(f"'{status}'" for status in BOOKING_OCCUPYING_STATUSES)
    rows = conn.execute(
        f"SELECT id, code, starts_at, ends_at FROM banquet_bookings "
        f"WHERE {column} = ? AND status IN ({occupying}) "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at",
        (owner_pk, timeutil.format_datetime(ends_at), timeutil.format_datetime(starts_at)),
    ).fetchall()
    for row in rows:
        if exclude_booking_pk is not None and int(row["id"]) == exclude_booking_pk:
            continue
        raise ConflictError(
            f"{owner_label} already held by booking {row['code']} "
            f"{row['starts_at']} to {row['ends_at']}",
            code="banquet_overlap",
        )
