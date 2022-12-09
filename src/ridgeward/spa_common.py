"""Shared mechanics for the spa modules.

Exact-cent booking money with member and package discounts,
cancellation and no-show tiers, water chemistry in exact tenths,
and the overlap rule that holds a therapist and a room through
the turnaround buffer after each treatment. The generic register
mechanics -- coded creation, audited field updates, date ranges,
list-filter parameters, set cleaning, name and reason cleaning --
are reused from the dining and tour commons rather than copied:
they are the same rules under a second name, and a second
implementation would be a second chance to drift by a cent or an
audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import cast

from ridgeward import timeutil, validation
from ridgeward.dining_common import (
    apply_updates,
    as_of_date,
    clean_name,
    clean_notes,
    clean_set,
    date_range,
    day_summary,
    list_params,
    moment,
    ratio_round,
    require_reason,
    status_counts,
    stored_list,
)
from ridgeward.dining_common import create_coded as _create_coded
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.ticketing_common import num, pct_of_cents
from ridgeward.tour_common import audit_status as _audit_status
from ridgeward.tour_common import window_rows
from ridgeward.vocab_spa import (
    BOOKING_OCCUPYING_STATUSES,
    CANCELLATION_TIERS,
    CHLORINE_MAX_X10,
    CHLORINE_MIN_X10,
    MEMBER_DISCOUNT_PCT,
    NO_SHOW_FEE_PCT,
    PH_MAX_X10,
    PH_MIN_X10,
)

__all__ = [
    "apply_updates",
    "as_of_date",
    "booking_money",
    "buffered_end",
    "cancellation_terms",
    "chemistry_status",
    "clean_guest",
    "clean_name",
    "clean_notes",
    "clean_set",
    "date_range",
    "day_summary",
    "latest_water_check",
    "list_params",
    "moment",
    "move_status",
    "no_show_terms",
    "num",
    "pct_of_cents",
    "ratio_round",
    "register",
    "require_no_overlap",
    "require_pool_ready",
    "require_reason",
    "status_counts",
    "stored_list",
    "water_in_range",
    "window_bounds",
    "window_rows",
]


def register(
    store: Store, actor: str, stem: str, code: str, sql: str, values: tuple[object, ...]
) -> None:
    """Create one coded spa register row, names derived from its stem.

    Every spa register -- room, treatment, therapist, shift,
    package, booking -- shares the table/entity/label/duplicate
    naming shape, so call sites state only the stem, the literal
    SQL, and the values, inside their write transaction.
    """
    _create_coded(
        store,
        actor,
        table=f"spa_{stem}s",
        entity=f"spa_{stem}",
        label=f"spa {stem}",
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
    """Move one coded spa row's status, audited, names from its stem."""
    _audit_status(
        store,
        actor,
        table=f"spa_{stem}s",
        entity=f"spa_{stem}",
        record=record,
        status=status,
        reason=reason,
        extra=extra,
    )


def booking_money(
    unit_price_cents: int, party_size: int, discount_kind: str
) -> dict[str, int | str]:
    """The exact-cent money block a booking is created with.

    Gross is the snapshotted treatment price times party size.
    A member discount is 10 percent of that gross rounded half
    up -- 9,999 cents for one guest discounts 1,000 and totals
    8,999 -- while a redeemed package session covers the whole
    gross, so only retail add-ons remain to pay. No cent is
    created or lost between the figures.
    """
    gross = unit_price_cents * party_size
    if discount_kind == "member":
        discount = pct_of_cents(gross, MEMBER_DISCOUNT_PCT)
        pct = MEMBER_DISCOUNT_PCT
    elif discount_kind == "package":
        discount = gross
        pct = 100
    else:
        discount = 0
        pct = 0
    return {
        "gross_cents": gross,
        "discount_kind": discount_kind,
        "discount_pct": pct,
        "discount_cents": discount,
        "addons_cents": 0,
        "total_cents": gross - discount,
    }


def cancellation_terms(
    total_cents: int, starts_at: datetime, cancelled_at: datetime
) -> dict[str, int]:
    """Fee and refund for cancelling at one moment before start.

    Whole hours remaining pick the tier -- free at 48 or more,
    a quarter kept from 24, half inside the last day -- the fee
    rounds half up on the booking total (add-ons included), and
    the refund is the rest, so fee plus refund always equals
    what the guest paid.
    """
    notice_hours = int((starts_at - cancelled_at).total_seconds()) // 3_600
    fee_pct = next(pct for hours, pct in CANCELLATION_TIERS if notice_hours >= hours)
    fee = pct_of_cents(total_cents, fee_pct)
    terms = {"hours_before": notice_hours, "fee_pct": fee_pct}
    terms["cancellation_fee_cents"] = fee
    terms["refund_cents"] = total_cents - fee
    return terms


def no_show_terms(total_cents: int) -> dict[str, int]:
    """Fee and refund when a confirmed guest never arrives.

    The house keeps 75 percent of the total -- the therapist
    and room were held through the slot -- rounded half up,
    and refunds the rest to the cent.
    """
    fee = pct_of_cents(total_cents, NO_SHOW_FEE_PCT)
    return {
        "fee_pct": NO_SHOW_FEE_PCT,
        "cancellation_fee_cents": fee,
        "refund_cents": total_cents - fee,
    }


def water_in_range(chlorine_x10: int, ph_x10: int) -> bool:
    """Whether exact-tenths chemistry keeps a pool open.

    Both bounds are inclusive: chlorine 10 and 30 (1.0 and
    3.0 mg/L) and pH 72 and 78 (7.2 and 7.8) are in range,
    one tenth outside either bound is not.
    """
    return CHLORINE_MIN_X10 <= chlorine_x10 <= CHLORINE_MAX_X10 and (
        PH_MIN_X10 <= ph_x10 <= PH_MAX_X10
    )


def chemistry_status(value_x10: int, low_x10: int, high_x10: int) -> str:
    """One chemistry figure against its inclusive range."""
    if value_x10 < low_x10:
        return "low"
    if value_x10 > high_x10:
        return "high"
    return "ok"


def window_bounds(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    """Inclusive report window as ISO day text, either end open."""
    first, last = date_range(from_on, to_on)
    return (
        timeutil.format_date(first) if first else None,
        timeutil.format_date(last) if last else None,
    )


def clean_guest(name: str) -> str:
    """A booking or package guest name, validated like registers."""
    return validation.require_text(name, "guest_name", max_length=160)


def buffered_end(ends_at: datetime, turnaround_minutes: int) -> datetime:
    """When a therapist and room are free again after a booking."""
    return ends_at + timedelta(minutes=turnaround_minutes)


def require_no_overlap(
    conn: sqlite3.Connection,
    *,
    column: str,
    owner_pk: int,
    owner_label: str,
    starts_at: datetime,
    ends_at: datetime,
    turnaround_minutes: int,
    exclude_booking_pk: int | None = None,
) -> None:
    """Refuse double-booking a therapist or room inside the buffer.

    Each occupying booking holds its owner from its start until
    its end plus its own snapshotted turnaround. The new booking
    likewise holds until its end plus its buffer, so a start
    exactly at the previous buffered end is fine and one minute
    earlier is refused, in either direction. The column name
    comes only from literal call sites; values stay bound.
    """
    new_free = buffered_end(ends_at, turnaround_minutes)
    occupying = ", ".join(f"'{status}'" for status in BOOKING_OCCUPYING_STATUSES)
    rows = conn.execute(
        f"SELECT id, code, starts_at, ends_at, turnaround_minutes FROM spa_bookings "
        f"WHERE {column} = ? AND status IN ({occupying}) "
        "AND starts_at < ? ORDER BY starts_at",
        (owner_pk, timeutil.format_datetime(new_free)),
    ).fetchall()
    for row in rows:
        if exclude_booking_pk is not None and int(row["id"]) == exclude_booking_pk:
            continue
        held_from = timeutil.parse_stored_datetime(str(row["starts_at"]))
        held_until = buffered_end(
            timeutil.parse_stored_datetime(str(row["ends_at"])), int(row["turnaround_minutes"])
        )
        if starts_at < held_until and held_from < new_free:
            raise ConflictError(
                f"{owner_label} already held by booking {row['code']} "
                f"{row['starts_at']} to {row['ends_at']} plus "
                f"{row['turnaround_minutes']} turnaround minutes",
                code="spa_overlap",
            )


def latest_water_check(
    conn: sqlite3.Connection, room_pk: int, *, on_day: str | None = None
) -> sqlite3.Row | None:
    """The newest water check for a room, optionally on one day."""
    row: sqlite3.Row | None
    if on_day is None:
        row = conn.execute(
            "SELECT * FROM spa_water_checks WHERE room_id = ? "
            "ORDER BY checked_at DESC, id DESC LIMIT 1",
            (room_pk,),
        ).fetchone()
        return cast(sqlite3.Row | None, row)
    row = conn.execute(
        "SELECT * FROM spa_water_checks WHERE room_id = ? AND date(checked_at) = ? "
        "ORDER BY checked_at DESC, id DESC LIMIT 1",
        (room_pk, on_day),
    ).fetchone()
    return cast(sqlite3.Row | None, row)


def require_pool_ready(conn: sqlite3.Connection, room: dict[str, object], on_day: str) -> None:
    """A pool serves guests only on an in-range check that day.

    The latest check dated the day in question decides: an
    in-range morning check followed by an out-of-range
    afternoon check leaves the pool unready, however the room
    status reads.
    """
    check = latest_water_check(conn, int(str(room["id"])), on_day=on_day)
    if check is None:
        raise ConflictError(
            f"pool {room['code']} has no water check on {on_day} and cannot open",
            code="pool_water_check_missing",
        )
    if not int(check["in_range"]):
        raise ConflictError(
            f"pool {room['code']} latest water check on {on_day} is out of range "
            f"(chlorine_x10 {check['chlorine_x10']}, ph_x10 {check['ph_x10']})",
            code="pool_water_out_of_range",
        )
