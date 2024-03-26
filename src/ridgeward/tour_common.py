"""Shared mechanics for the tour modules.

Guide qualification against the certification register, overlap
refusal, and the manifest aggregates every departure view shares.
Booking money and cancellation settlement live in ``tour_money``
and are re-exported here. The generic
register mechanics -- coded creation, audited field updates, date
ranges, list-filter parameters, name and reason cleaning -- are
reused from the dining commons rather than copied: they are the
same rules under a second name, and a second implementation would
be a second chance to drift by a cent or an audit row.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta

from ridgeward import members, records, timeutil
from ridgeward.register_lists import window_rows
from ridgeward.stem_registers import StemRegisters
from ridgeward.stem_status import audit_status

__all__ = ["StemRegisters", "audit_status", "window_rows"]
from ridgeward import dining_status
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.tour_money import booking_money as booking_money
from ridgeward.tour_money import cancellation_terms as cancellation_terms
from ridgeward.tour_money import discount_pct as discount_pct
from ridgeward.tour_money import fee_terms as fee_terms
from ridgeward.tour_money import notice_cancellation as notice_cancellation
from ridgeward.tour_money import settle_status as settle_status
from ridgeward.tour_money import settled_canceller as settled_canceller
from ridgeward.vocab_tour import (
    GUIDE_CERTIFICATIONS,
    LOSS_FEE_CENTS,
)


def require_no_overlap(
    conn: records.Connection,
    *,
    table: str,
    column: str,
    owner_pk: int,
    owner_label: str,
    starts_at: datetime,
    ends_at: datetime,
    occupying: tuple[str, ...],
    error_code: str,
    buffered: bool = False,
    turnaround_minutes: int = 0,
    exclude_booking_pk: int | None = None,
) -> None:
    """Refuse double-booking one owner for one slot.

    Each occupying booking holds its owner from its start until
    its end plus, in a buffered area, its own snapshotted
    turnaround; the new booking likewise holds until its end
    plus its buffer, so a start exactly at the previous
    held-until is fine and one minute earlier is refused, in
    either direction. Table and column come only from literal
    call sites and are identifier-checked; the occupying statuses
    are values, so they travel as bound parameters like the rest.
    """
    records.require_identifier(table, "table")
    records.require_identifier(column)
    new_free = ends_at + timedelta(minutes=turnaround_minutes)
    placeholders = ", ".join("?" for _ in occupying)
    buffer_column = ", turnaround_minutes" if buffered else ""
    rows = conn.execute(
        f"SELECT id, code, starts_at, ends_at{buffer_column} FROM {table} "
        f"WHERE {column} = ? AND status IN ({placeholders}) "
        "AND starts_at < ? ORDER BY starts_at",
        (owner_pk, *occupying, timeutil.format_datetime(new_free)),
    ).fetchall()
    for row in rows:
        if exclude_booking_pk is not None and int(row["id"]) == exclude_booking_pk:
            continue
        held_from = timeutil.parse_stored_datetime(str(row["starts_at"]))
        held_until = timeutil.parse_stored_datetime(str(row["ends_at"]))
        suffix = ""
        if buffered:
            held_until += timedelta(minutes=int(row["turnaround_minutes"]))
            suffix = f" plus {row['turnaround_minutes']} turnaround minutes"
        if starts_at < held_until and held_from < new_free:
            raise ConflictError(
                f"{owner_label} already held by booking {row['code']} "
                f"{row['starts_at']} to {row['ends_at']}{suffix}",
                code=error_code,
            )


def require_no_overlaps(
    conn: records.Connection,
    owners: tuple[tuple[str, int, str], ...],
    **shared: object,
) -> None:
    """Refuse double-booking any of several owners for one slot.

    A booking holds more than one owner at once -- a therapist
    and a room, a space and a coordinator. The owners are data
    (column, key, label); the slot, table, occupying statuses,
    and error code are stated once and shared by every owner,
    checked in the order stated so the first clash reported is
    the one the area has always reported first.
    """
    for column, owner_pk, owner_label in owners:
        require_no_overlap(
            conn,
            column=column,
            owner_pk=owner_pk,
            owner_label=owner_label,
            **shared,  # type: ignore[arg-type]
        )


def loss_fee_cents(lost: dict[str, int]) -> int:
    """Exact-cent replacement fee for lost avalanche-kit units."""
    return sum(LOSS_FEE_CENTS[kind] * count for kind, count in lost.items())


def missing_guide_certs(
    conn: records.Connection, guide_pk: int, product_kind: str, on_date: date
) -> list[str]:
    """Required certifications the guide lacks or holds expired."""
    held = members.valid_certification_kinds(conn, guide_pk, on_date)
    return [kind for kind in GUIDE_CERTIFICATIONS[product_kind] if kind not in held]


def require_qualified_guide(
    conn: records.Connection, guide: dict[str, object], product_kind: str, starts_at: datetime
) -> None:
    """Confirmation is earned: the guide must be qualified that day.

    Active status is re-checked here as well as at scheduling, so
    a guide put on leave after scheduling cannot confirm a tour,
    and a certification expiring before the departure date counts
    as missing even while it is still valid today.
    """
    records.require_status(guide, "active", "guide", "guide_not_active")
    missing = missing_guide_certs(conn, int(str(guide["id"])), product_kind, starts_at.date())
    if missing:
        raise ConflictError(
            f"guide {guide['code']} lacks {', '.join(missing)} for a "
            f"{product_kind} departure on {timeutil.format_date(starts_at.date())}",
            code="guide_not_qualified",
        )


def manifest(conn: records.Connection, departure_pk: int) -> dict[str, int]:
    """Live manifest aggregates for one departure, in one query.

    Live means booked or checked in: cancelled and no-show parties
    hold no seats, sign no waivers that matter, and are owed no
    refund when the departure itself cancels.
    """
    row = conn.execute(
        "SELECT COUNT(*) AS live_bookings, "
        "COALESCE(SUM(party_size), 0) AS live_guests, "
        "COALESCE(SUM(CASE WHEN status = 'checked_in' THEN party_size ELSE 0 END), 0) "
        "AS checked_in_guests, "
        "COALESCE(SUM(CASE WHEN status = 'booked' THEN party_size ELSE 0 END), 0) "
        "AS booked_guests, "
        "COALESCE(SUM(CASE WHEN waiver_signed = 0 THEN 1 ELSE 0 END), 0) "
        "AS unsigned_bookings, "
        "COALESCE(SUM(total_cents), 0) AS live_total_cents "
        "FROM tour_bookings WHERE departure_id = ? AND status IN ('booked', 'checked_in')",
        (departure_pk,),
    ).fetchone()
    keys_text = "live_bookings live_guests checked_in_guests booked_guests unsigned_bookings"
    keys = f"{keys_text} live_total_cents".split()
    return {key: int(row[key]) for key in keys}


# Kit units still out on one equipment issue row, alias ``e``: every
# view and report that counts outstanding kit states the arithmetic
# once, here, instead of restating nine columns per query.
EQUIPMENT_OUTSTANDING = (
    "(e.beacon_issued + e.shovel_issued + e.probe_issued "
    "- e.beacon_returned - e.shovel_returned - e.probe_returned "
    "- e.beacon_lost - e.shovel_lost - e.probe_lost)"
)


def guests_subquery(alias: str, condition: str) -> str:
    """Party-size sum over one departure's bookings matching a rule.

    The alias and condition are literal fragments from call sites
    in the tour modules, never user input; values stay bound.
    """
    return (
        "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
        f"WHERE b.departure_id = {alias}.id AND {condition})"
    )


def unsigned_subquery(alias: str) -> str:
    """Live bookings without a signed waiver on one departure."""
    return (
        "(SELECT COUNT(*) FROM tour_bookings b "
        f"WHERE b.departure_id = {alias}.id "
        "AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0)"
    )


def booking_status_setter(
    getter: Callable[[records.Connection, str], dict[str, object]],
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    label: str,
    table: str,
    move_status: Callable[[Store, str, str, dict[str, object], str, str], None],
    *,
    confirm: Callable[[Store, dict[str, object]], None],
    cancel: Callable[[Store, str, dict[str, object], str, datetime, datetime], dict[str, object]],
    other: Callable[[Store, str, dict[str, object], str, str, datetime], dict[str, object]]
    | None = None,
    complete_guard: Callable[[dict[str, object], datetime, datetime], None] | None = None,
) -> Callable[..., dict[str, object]]:
    """Build one booking status command from its area rules.

    Confirming is earned through the area confirm check,
    completing stamps the settled moment, cancelling before
    the start settles through the area terms, and any other
    terminal status settles through its own callback. The table
    name is identifier-checked when the setter is built, before
    any command can reach the settled-stamp update.
    """
    records.require_identifier(table, "table")

    def set_booking_status(
        store: Store,
        actor: str,
        code: str,
        status: str,
        *,
        settled_at_text: str | None = None,
        reason: str | None = None,
    ) -> dict[str, object]:
        clean_status, clean_reason, settled_at = dining_status.booking_status_prologue(
            status, statuses, reason, settled_at_text
        )
        extra: dict[str, object] = {}
        with store.write_transaction():
            booking = getter(store.conn, code)
            records.require_transition(transitions, booking, clean_status, label)
            starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
            if clean_status in ("confirmed", "completed"):
                if clean_status == "confirmed":
                    confirm(store, booking)
                if clean_status == "completed" and complete_guard is not None:
                    complete_guard(booking, settled_at, starts)
                move_status(store, actor, "booking", booking, clean_status, clean_reason)
                if clean_status == "completed":
                    store.conn.execute(
                        f"UPDATE {table} SET settled_at = ? WHERE id = ?",
                        (timeutil.format_datetime(settled_at), booking["id"]),
                    )
            elif clean_status == "cancelled":
                if settled_at >= starts:
                    raise ConflictError(
                        f"booking {booking['code']} cannot cancel at or after "
                        f"the {booking['starts_at']} start",
                        code="cancellation_after_start",
                    )
                extra = cancel(store, actor, booking, clean_reason, settled_at, starts)
            elif other is not None:
                extra = other(store, actor, booking, clean_status, clean_reason, settled_at)
        settled = getter(store.conn, code)
        settled.update(extra)
        return settled

    return set_booking_status
