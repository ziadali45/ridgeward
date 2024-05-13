"""Loyalty earn listing and voiding.

Split from loyalty_earns: creating a lot stays there;
listing lots with remaining points and terminal voiding
live here.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import validation
from ridgeward.errors import ConflictError
from ridgeward.loyalty_common import lots_with_remaining, move_status
from ridgeward.loyalty_earns import _EARN_SELECT, _earn_view, get_earn
from ridgeward.loyalty_members import get_member
from ridgeward.store import Store
from ridgeward.tour_common import window_rows
from ridgeward.vocab_loyalty import EARN_SOURCES, EARN_STATUSES


def list_earns(
    conn: sqlite3.Connection,
    *,
    member_code: str | None = None,
    source_kind: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    day = dc.as_of_date(as_of)
    member_id: int | None = None
    if member_code:
        member_id = int(str(get_member(conn, member_code)["id"]))
    rows = window_rows(
        conn,
        _EARN_SELECT,
        equals=(
            ("e.member_id", member_id),
            (
                "e.source_kind",
                validation.optional_choice(source_kind, "source_kind", EARN_SOURCES),
            ),
            ("e.status", validation.optional_choice(status, "status", EARN_STATUSES)),
        ),
        date_column="e.earned_on",
        from_on=from_on,
        to_on=to_on,
        order_by="e.earned_on, e.code",
    )
    lots = {int(str(lot["id"])): lot for lot in lots_with_remaining(conn)}
    return [_earn_view(lots[int(row["id"])], day) for row in rows]

def void_earn(
    store: Store, actor: str, earn_code: str, *, reason: str | None = None
) -> dict[str, object]:
    """Void a posted lot terminally, if nothing redeemed it."""
    clean_reason = dc.require_reason(reason, "void a loyalty earn")
    with store.write_transaction():
        earn = get_earn(store.conn, earn_code)
        if earn["status"] != "posted":
            raise ConflictError(
                f"loyalty earn {earn['code']} is {earn['status']} and cannot void",
                code="earn_not_posted",
            )
        taken = store.conn.execute(
            "SELECT COALESCE(SUM(a.points), 0) AS n "
            "FROM loyalty_redemption_allocations a "
            "JOIN loyalty_redemptions r ON r.id = a.redemption_id "
            "WHERE a.earn_id = ? AND r.status = 'completed'",
            (earn["id"],),
        ).fetchone()
        if int(taken["n"]) > 0:
            raise ConflictError(
                f"loyalty earn {earn['code']} already paid {taken['n']} "
                "redeemed points and cannot void",
                code="earn_already_redeemed",
            )
        move_status(
            store,
            actor,
            "earn",
            earn,
            "voided",
            clean_reason,
            extra={"points": earn["points"], "member": earn["member_code"]},
        )
    return get_earn(store.conn, earn_code)
