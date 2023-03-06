"""Shared mechanics for the lodge modules.

Exact-cent nightly pricing at basis-point season multipliers,
the deposit rule that earns confirmation, cancellation and
no-show settlement, early and late stay fees, per-night
inventory, and folio totals. The generic register mechanics
are reused from the dining and tour commons rather than
copied: they are the same rules under a second name, and a
second implementation would be a second chance to drift by a
cent or an audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from ridgeward import timeutil
from ridgeward.dining_common import (
    apply_updates,
    as_of_date,
    clean_guest,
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
    window_bounds,
)
from ridgeward.dining_common import create_coded as _create_coded
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.ticketing_common import num, pct_of_cents
from ridgeward.tour_common import audit_status as _audit_status
from ridgeward.tour_common import window_rows
from ridgeward.vocab_lodge import (
    CANCELLATION_TIERS,
    CHECKIN_HOUR,
    CHECKOUT_HOUR,
    DEPOSIT_PCT,
    EARLY_FEE_TIERS,
    LATE_FEE_MAX_PCT,
    LATE_FEE_TIERS,
    NO_SHOW_FIRST_NIGHT_PCT,
    RESERVATION_LIVE_STATUSES,
)

__all__ = [
    "apply_updates",
    "as_of_date",
    "cancellation_terms",
    "clean_guest",
    "clean_name",
    "clean_notes",
    "clean_set",
    "date_range",
    "day_summary",
    "deposit_due_cents",
    "early_fee_cents",
    "folio_totals",
    "late_fee_cents",
    "list_params",
    "moment",
    "move_status",
    "nightly_rates",
    "no_show_terms",
    "num",
    "pct_of_cents",
    "ratio_round",
    "refresh_folio",
    "register",
    "require_inventory",
    "require_reason",
    "status_counts",
    "stored_list",
    "window_bounds",
    "window_rows",
]

# Stem to (table, entity, label): lodge plurals are irregular
# enough that deriving them by suffix would misname rows.
_STEMS: dict[str, tuple[str, str, str]] = {
    "property": ("lodge_properties", "lodge_property", "lodge property"),
    "room_type": ("lodge_room_types", "lodge_room_type", "lodge room type"),
    "room": ("lodge_rooms", "lodge_room", "lodge room"),
    "season": ("lodge_rate_seasons", "lodge_rate_season", "lodge rate season"),
    "reservation": ("lodge_reservations", "lodge_reservation", "lodge reservation"),
    "housekeeping": (
        "lodge_housekeeping_tasks",
        "lodge_housekeeping_task",
        "lodge housekeeping task",
    ),
}


def register(
    store: Store, actor: str, stem: str, code: str, sql: str, values: tuple[object, ...]
) -> None:
    """Create one coded lodge row inside the caller's transaction."""
    table, entity, label = _STEMS[stem]
    _create_coded(
        store,
        actor,
        table=table,
        entity=entity,
        label=label,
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
    """Move one coded lodge row's status, audited, names from its stem."""
    table, entity, _label = _STEMS[stem]
    _audit_status(
        store,
        actor,
        table=table,
        entity=entity,
        record=record,
        status=status,
        reason=reason,
        extra=extra,
    )


def nightly_rates(
    conn: sqlite3.Connection,
    room_type_pk: int,
    base_rate_cents: int,
    check_in: date,
    nights: int,
) -> list[int]:
    """Exact cents for each night, season multiplier applied per night.

    A season covering a night scales that night alone: base
    9,999 at 15,000 bps is 14,999 (14,998.5 half up), while a
    neighbouring uncovered night stays 9,999, so a stay
    straddling a season boundary prices each side honestly.
    Overlapping seasons for one room type are refused at
    creation, so at most one season covers any night.
    """
    seasons = conn.execute(
        "SELECT starts_on, ends_on, multiplier_bps FROM lodge_rate_seasons "
        "WHERE room_type_id = ? AND starts_on < ? AND ends_on >= ? ORDER BY starts_on",
        (
            room_type_pk,
            timeutil.format_date(check_in + timedelta(days=nights)),
            timeutil.format_date(check_in),
        ),
    ).fetchall()
    rates: list[int] = []
    for offset in range(nights):
        night = timeutil.format_date(check_in + timedelta(days=offset))
        bps = 10_000
        for season in seasons:
            if str(season["starts_on"]) <= night <= str(season["ends_on"]):
                bps = int(season["multiplier_bps"])
        rates.append(ratio_round(base_rate_cents * bps, 10_000))
    return rates


def deposit_due_cents(room_total_cents: int) -> int:
    """The deposit that earns confirmation: 25 percent, half up."""
    return pct_of_cents(room_total_cents, DEPOSIT_PCT)


def _settlement(fee_cents: int, deposit_paid_cents: int) -> dict[str, int]:
    """Refund and balance sides of a fee against the deposit held."""
    return {
        "cancellation_fee_cents": fee_cents,
        "refund_cents": max(0, deposit_paid_cents - fee_cents),
        "balance_due_cents": max(0, fee_cents - deposit_paid_cents),
    }


def cancellation_terms(
    room_total_cents: int, deposit_paid_cents: int, check_in: date, cancelled_at: datetime
) -> dict[str, int]:
    """Fee, refund, and balance for cancelling before check-in.

    Whole days between the cancellation date and the check-in
    date pick the tier; the fee is that percent of the whole
    room total, and the deposit held settles it first, so a
    fee above the deposit leaves an exact balance due instead
    of a negative refund.
    """
    days_before = (check_in - cancelled_at.date()).days
    fee_pct = next(pct for days, pct in CANCELLATION_TIERS if days_before >= days)
    terms = {"days_before": days_before, "fee_pct": fee_pct}
    terms.update(_settlement(pct_of_cents(room_total_cents, fee_pct), deposit_paid_cents))
    return terms


def no_show_terms(first_night_cents: int, deposit_paid_cents: int) -> dict[str, int]:
    """Fee, refund, and balance when a confirmed guest never arrives."""
    fee = pct_of_cents(first_night_cents, NO_SHOW_FIRST_NIGHT_PCT)
    return {"fee_pct": NO_SHOW_FIRST_NIGHT_PCT, **_settlement(fee, deposit_paid_cents)}


def early_fee_cents(first_night_cents: int, arrived_at: datetime, check_in: date) -> int:
    """Early check-in fee: a tiered percent of the first night.

    Only the check-in date itself can be early; arriving on a
    later date is a late arrival and pays nothing extra, and
    from 15:00 on the day the room is simply the guest's.
    """
    if arrived_at.date() != check_in or arrived_at.hour >= CHECKIN_HOUR:
        return 0
    fee_pct = next(pct for hour, pct in EARLY_FEE_TIERS if arrived_at.hour < hour)
    return pct_of_cents(first_night_cents, fee_pct)


def late_fee_cents(last_night_cents: int, left_at: datetime, check_out: date) -> int:
    """Late check-out fee: tiered percent, plus whole extra days.

    Minutes past 11:00 on the check-out date pick the tier;
    each further calendar day adds a whole last-night rate,
    so leaving at 11:00 the next day costs exactly one more
    night and leaving at 13:00 costs that plus a quarter.
    """
    if left_at.date() < check_out:
        return 0
    extra_days = (left_at.date() - check_out).days
    minutes_late = (left_at.hour - CHECKOUT_HOUR) * 60 + left_at.minute
    if minutes_late <= 0:
        tier_pct = 0
    else:
        tier_pct = LATE_FEE_MAX_PCT
        for limit, pct in LATE_FEE_TIERS:
            if minutes_late <= limit:
                tier_pct = pct
                break
    return extra_days * last_night_cents + pct_of_cents(last_night_cents, tier_pct)


def require_inventory(
    conn: sqlite3.Connection,
    room_type_pk: int,
    room_type_code: str,
    check_in: date,
    check_out: date,
    exclude_pk: int | None = None,
) -> int:
    """Refuse a stay no physical room of the type can cover.

    Inventory is the non-retired rooms of the type; every
    night of the stay must hold fewer live reservations of
    the type than that, counting held stays, because a hold
    that cannot be honoured is an overbooking with paperwork.
    Returns the inventory so callers can report it.
    """
    inventory = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM lodge_rooms WHERE room_type_id = ? AND status != 'retired'",
            (room_type_pk,),
        ).fetchone()["n"]
    )
    if inventory == 0:
        raise ConflictError(
            f"room type {room_type_code} has no rooms to sell", code="no_rooms_for_type"
        )
    live = ", ".join(f"'{status}'" for status in RESERVATION_LIVE_STATUSES)
    night = check_in
    while night < check_out:
        held = int(
            conn.execute(
                f"SELECT COUNT(*) AS n FROM lodge_reservations WHERE room_type_id = ? "
                f"AND status IN ({live}) AND check_in_on <= ? AND check_out_on > ? "
                "AND (? IS NULL OR id != ?)",
                (
                    room_type_pk,
                    timeutil.format_date(night),
                    timeutil.format_date(night),
                    exclude_pk,
                    exclude_pk,
                ),
            ).fetchone()["n"]
        )
        if held >= inventory:
            raise ConflictError(
                f"room type {room_type_code} is sold out on {timeutil.format_date(night)}: "
                f"{held} live reservation(s) for {inventory} room(s)",
                code="room_type_sold_out",
            )
        night += timedelta(days=1)
    return inventory


def folio_totals(conn: sqlite3.Connection, reservation: dict[str, object]) -> dict[str, int]:
    """The exact-cent folio block every reservation view shares.

    Total due is the room total plus folio charges, or the
    cancellation/no-show fee plus charges once a stay has
    settled that way. Paid is the deposit held plus folio
    payments (deposit-purpose payments already live inside
    the deposit figure, so they are not counted twice).
    Balance and refund due are the two sides of paid versus
    due and are never both non-zero.
    """
    row = conn.execute(
        "SELECT (SELECT COALESCE(SUM(total_cents), 0) FROM lodge_folio_charges "
        "WHERE reservation_id = ?) AS charges_cents, "
        "(SELECT COUNT(*) FROM lodge_folio_charges WHERE reservation_id = ?) "
        "AS charges_count, "
        "(SELECT COALESCE(SUM(amount_cents), 0) FROM lodge_folio_payments "
        "WHERE reservation_id = ? AND purpose = 'folio') AS payments_cents, "
        "(SELECT COUNT(*) FROM lodge_folio_payments WHERE reservation_id = ?) "
        "AS payments_count",
        (reservation["id"], reservation["id"], reservation["id"], reservation["id"]),
    ).fetchone()
    charges = int(row["charges_cents"])
    if reservation["status"] in ("cancelled", "no_show"):
        total_due = num(reservation, "cancellation_fee_cents") + charges
    else:
        total_due = num(reservation, "room_total_cents") + charges
    paid = num(reservation, "deposit_paid_cents") + int(row["payments_cents"])
    return {
        "charges_cents": charges,
        "charges_count": int(row["charges_count"]),
        "payments_cents": int(row["payments_cents"]),
        "payments_count": int(row["payments_count"]),
        "folio_total_cents": total_due,
        "paid_cents": paid,
        "balance_cents": max(0, total_due - paid),
        "refund_due_cents": max(0, paid - total_due),
    }


def refresh_folio(store: Store, actor: str, reservation: dict[str, object]) -> str:
    """Earn or reopen the folio settled state, audited on change.

    Settled is earned, never asserted: the stay must be over
    (checked out, cancelled, or no-show) and the balance must
    be exactly zero. A charge or payment that moves the
    balance reopens or settles the folio in the same
    transaction as the line that caused it.
    """
    totals = folio_totals(store.conn, reservation)
    over = reservation["status"] in ("checked_out", "cancelled", "no_show")
    settled = "settled" if over and totals["balance_cents"] == 0 else "open"
    if settled != reservation["folio_status"]:
        store.execute_audited(
            actor,
            "update",
            "lodge_reservation",
            int(str(reservation["id"])),
            "UPDATE lodge_reservations SET folio_status = ?, updated_at = ? WHERE id = ?",
            (settled, timeutil.now_stamp(), reservation["id"]),
            {
                "code": reservation["code"],
                "folio_status": settled,
                "balance_cents": totals["balance_cents"],
            },
        )
        reservation["folio_status"] = settled
    return settled
