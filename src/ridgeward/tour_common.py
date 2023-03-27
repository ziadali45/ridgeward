"""Shared mechanics for the tour modules.

Exact-cent booking money with group-discount and cancellation
tiers, guide qualification against the certification register, and
the manifest aggregates every departure view shares. The generic
register mechanics -- coded creation, audited field updates, date
ranges, list-filter parameters, name and reason cleaning -- are
reused from the dining commons rather than copied: they are the
same rules under a second name, and a second implementation would
be a second chance to drift by a cent or an audit row.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Protocol

from ridgeward import dining_common, members, records, timeutil, validation
from ridgeward import ticketing_common as _ticketing
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_tour import (
    CANCELLATION_TIERS,
    GROUP_DISCOUNT_TIERS,
    GUIDE_CERTIFICATIONS,
    LOSS_FEE_CENTS,
)

num = _ticketing.num
pct_of_cents = _ticketing.pct_of_cents
ratio_round = dining_common.ratio_round
date_range = dining_common.date_range
list_params = dining_common.list_params
apply_updates = dining_common.apply_updates
as_of_date = dining_common.as_of_date
day_summary = dining_common.day_summary
status_counts = dining_common.status_counts
clean_name = dining_common.clean_name
clean_notes = dining_common.clean_notes
require_reason = dining_common.require_reason
create_coded = dining_common.create_coded
moment = dining_common.moment


def discount_pct(party_size: int) -> int:
    """Group discount percent for a party: 10 from eight, 5 from five."""
    for threshold, pct in GROUP_DISCOUNT_TIERS:
        if party_size >= threshold:
            return pct
    return 0


def booking_money(unit_price_cents: int, party_size: int) -> dict[str, int]:
    """The exact-cent money block a booking is created with.

    Gross is the snapshotted per-guest price times party size, the
    group discount rounds half up on that gross, and the total is
    what remains: 9,999 cents for six guests is 59,994 gross, a
    5 percent discount of 3,000 (2,999.7 rounded up), and a total
    of 56,994, with no cent created or lost between the figures.
    """
    gross = unit_price_cents * party_size
    pct = discount_pct(party_size)
    discount = pct_of_cents(gross, pct)
    return {
        "gross_cents": gross,
        "discount_pct": pct,
        "discount_cents": discount,
        "total_cents": gross - discount,
    }


def cancellation_terms(
    total_cents: int, starts_at: datetime, cancelled_at: datetime
) -> dict[str, int]:
    """Fee and refund for cancelling at one moment before departure.

    Whole hours remaining pick the tier -- free at 72 or more, a
    quarter kept from 24, half inside the last day -- the fee
    rounds half up on the booking total, and the refund is the
    rest, so fee plus refund always equals the total paid.
    """
    seconds = int((starts_at - cancelled_at).total_seconds())
    hours_before = seconds // 3_600
    fee_pct = next(pct for threshold, pct in CANCELLATION_TIERS if hours_before >= threshold)
    fee = pct_of_cents(total_cents, fee_pct)
    return {
        "hours_before": hours_before,
        "fee_pct": fee_pct,
        "cancellation_fee_cents": fee,
        "refund_cents": total_cents - fee,
    }


def loss_fee_cents(lost: dict[str, int]) -> int:
    """Exact-cent replacement fee for lost avalanche-kit units."""
    return sum(LOSS_FEE_CENTS[kind] * count for kind, count in lost.items())


def missing_guide_certs(
    conn: sqlite3.Connection, guide_pk: int, product_kind: str, on_date: date
) -> list[str]:
    """Required certifications the guide lacks or holds expired."""
    held = members.valid_certification_kinds(conn, guide_pk, on_date)
    return [kind for kind in GUIDE_CERTIFICATIONS[product_kind] if kind not in held]


def require_qualified_guide(
    conn: sqlite3.Connection, guide: dict[str, object], product_kind: str, starts_at: datetime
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


def manifest(conn: sqlite3.Connection, departure_pk: int) -> dict[str, int]:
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


clean_guest = dining_common.clean_guest


def audit_status(
    store: Store,
    actor: str,
    *,
    record: dict[str, object],
    table: str,
    entity: str,
    status: str,
    reason: str,
    extra: dict[str, object] | None = None,
) -> None:
    """Move one coded row's status and reason, audited with actor.

    The table name comes only from literal call sites in the tour
    modules; every value travels as a bound parameter. Runs inside
    the caller's write transaction, so a departure cancellation
    and the booking refunds it cascades into commit together.
    """
    store.conn.execute(
        f"UPDATE {table} SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
        (status, reason, timeutil.now_stamp(), record["id"]),
    )
    detail: dict[str, object] = {
        "code": record["code"],
        "from": record["status"],
        "to": status,
        "reason": reason,
    }
    detail.update(extra or {})
    store.audit(actor, "status", entity, int(str(record["id"])), detail)


class StemRegister(Protocol):
    """Create one coded register row from its stem, SQL, and values."""

    def __call__(
        self,
        store: Store,
        actor: str,
        stem: str,
        code: str,
        sql: str,
        values: tuple[object, ...],
    ) -> None: ...


class StemMoveStatus(Protocol):
    """Move one stem-named coded row's status, audited."""

    def __call__(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        status: str,
        reason: str,
        extra: dict[str, object] | None = None,
    ) -> None: ...


class StemApplyUpdate(Protocol):
    """Field corrections plus an optional audited status move."""

    def __call__(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        status: str | None,
        reason: str,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
        before_move: Callable[[], None] | None = None,
    ) -> None: ...


class StemInlineUpdate(Protocol):
    """Corrections whose status rides inside the update fields."""

    def __call__(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
    ) -> None: ...


def stem_registers(
    prefix: str,
    *,
    duplicate: str = "duplicate_{stem}_code",
    stems: Mapping[str, tuple[str, str, str]] | None = None,
) -> tuple[StemRegister, StemMoveStatus, StemApplyUpdate, StemInlineUpdate]:
    """Register mechanics for one area, bound to its naming shape.

    Areas whose registers share the table/entity/label naming
    shape state only their prefix once -- spa rooms, banquet
    spaces, loyalty tiers -- and call sites state only the
    stem, the literal SQL, and the values, inside their write
    transaction. An area with irregular plurals (lodge
    properties, rate seasons) passes its stem table instead,
    and one whose duplicate codes carry the prefix (loyalty)
    states that template. The update half is the shape every
    register correction shares: field updates audited against
    the pre-update row, then a transition-checked status move
    stating its reason; restating the current status with no
    field change is a no-op refusal.
    """

    def names(stem: str) -> tuple[str, str, str]:
        if stems is not None:
            return stems[stem]
        return f"{prefix}_{stem}s", f"{prefix}_{stem}", f"{prefix} {stem}"

    def register(
        store: Store, actor: str, stem: str, code: str, sql: str, values: tuple[object, ...]
    ) -> None:
        table, entity, label = names(stem)
        create_coded(
            store,
            actor,
            table=table,
            entity=entity,
            label=label,
            duplicate_code=duplicate.format(stem=stem),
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
        table, entity, _label = names(stem)
        audit_status(
            store,
            actor,
            table=table,
            entity=entity,
            record=record,
            status=status,
            reason=reason,
            extra=extra,
        )

    def apply_register_update(
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        status: str | None,
        reason: str,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
        before_move: Callable[[], None] | None = None,
    ) -> None:
        if status is None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
        if updates:
            table, entity, _label = names(stem)
            apply_updates(store, actor, table=table, entity=entity, record=record, updates=updates)
        if status is not None and status != record["status"]:
            records.require_transition(transitions, record, status, label)
            if before_move is not None:
                before_move()
            move_status(store, actor, stem, record, status, reason)
        elif status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")

    def apply_inline_update(
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
    ) -> None:
        # No separate status command or reason: the status is one
        # corrected field among the rest, transition-checked
        # before the audited update lands it.
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != record["status"]:
            records.require_transition(transitions, record, new_status, label)
        table, entity, _label = names(stem)
        apply_updates(store, actor, table=table, entity=entity, record=record, updates=updates)

    return register, move_status, apply_register_update, apply_inline_update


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


def window_rows(
    conn: sqlite3.Connection,
    select_sql: str,
    *,
    equals: tuple[tuple[str, object], ...],
    date_column: str,
    from_on: str | None,
    to_on: str | None,
    order_by: str,
    search: str | None = None,
    search_columns: tuple[str, ...] = (),
) -> list[sqlite3.Row]:
    """Rows of a tour list query: equality filters, a date window
    on one column, and an optional name search.

    Columns and ordering are literal identifiers from call sites
    in the tour modules; every value travels as a bound parameter
    through ``list_params``, whose tuple order matches the clause
    order built here.
    """
    clauses = [f"(? IS NULL OR {column} = ?)" for column, _ in equals]
    clauses.append(f"(? IS NULL OR date({date_column}) >= ?)")
    clauses.append(f"(? IS NULL OR date({date_column}) <= ?)")
    pattern = validation.search_pattern(search)
    if search_columns:
        likes = " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in search_columns)
        clauses.append(f"(? IS NULL OR {likes})")
    sql = select_sql + "WHERE " + " AND ".join(clauses) + f" ORDER BY {order_by}"
    params = list_params(
        tuple(value for _, value in equals),
        from_on,
        to_on,
        pattern,
        pattern_slots=len(search_columns),
    )
    return conn.execute(sql, params).fetchall()
