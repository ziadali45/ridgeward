"""Loyalty redemptions: FIFO points for catalogue rewards.

A redemption is earned only when the member is active, the
reward is active, the member's derived tier at the redemption
date meets the reward's snapshotted gate, and unexpired lots
cover the exact points cost. Lots are consumed earliest-expiry
first and every allocation is recorded, so the balance after
is exact and cancelling restores precisely the lots taken --
though a lot that expired meanwhile stays expired. Cost and
cent value snapshot from the catalogue at redemption time.
Cancelling lives in ``loyalty_redemption_cancel``.
"""

from __future__ import annotations

import sqlite3

from ridgeward import validation
from ridgeward.errors import NotFoundError
from ridgeward.loyalty_members import get_member
from ridgeward.loyalty_rewards import get_reward
from ridgeward.records_core import field_tuple
from ridgeward.tour_common import window_rows
from ridgeward.vocab_loyalty import REDEMPTION_STATUSES

_REDEMPTION_SELECT = (
    "SELECT d.*, m.code AS member_code, r.code AS reward_code, "
    "r.name AS reward_name, r.kind AS reward_kind "
    "FROM loyalty_redemptions d "
    "JOIN loyalty_members m ON m.id = d.member_id "
    "JOIN loyalty_rewards r ON r.id = d.reward_id "
)
_REDEMPTION_FIELDS: tuple[str, ...] = field_tuple(
    "id code member_code reward_code reward_name reward_kind points_cost "
    "value_cents redeemed_on status status_reason notes"
)


def _allocations(conn: sqlite3.Connection, redemption_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT e.code AS earn_code, a.points, e.expires_on "
        "FROM loyalty_redemption_allocations a "
        "JOIN loyalty_earns e ON e.id = a.earn_id "
        "WHERE a.redemption_id = ? ORDER BY e.expires_on, e.earned_on, a.id",
        (redemption_id,),
    ).fetchall()
    return [
        {
            "earn_code": str(row["earn_code"]),
            "points": int(row["points"]),
            "expires_on": str(row["expires_on"]),
        }
        for row in rows
    ]


def _redemption_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, object]:
    redemption = {field: row[field] for field in _REDEMPTION_FIELDS}
    redemption["allocations"] = _allocations(conn, int(row["id"]))
    return redemption


def get_redemption(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    clean = validation.require_code(code, "redemption code")
    row = conn.execute(_REDEMPTION_SELECT + "WHERE d.code = ?", (clean,)).fetchone()
    if row is None:
        raise NotFoundError(
            f"no loyalty redemption with code {clean}",
            code="loyalty_redemption_not_found",
        )
    return _redemption_view(conn, row)


def list_redemptions(
    conn: sqlite3.Connection, *, member_code: str | None = None, reward_code: str | None = None,
    status: str | None = None, from_on: str | None = None, to_on: str | None = None
) -> list[dict[str, object]]:
    member_id = int(str(get_member(conn, member_code)["id"])) if member_code else None
    reward_id = int(str(get_reward(conn, reward_code)["id"])) if reward_code else None
    rows = window_rows(
        conn,
        _REDEMPTION_SELECT,
        equals=(
            ("d.member_id", member_id),
            ("d.reward_id", reward_id),
            (
                "d.status",
                validation.optional_choice(status, "status", REDEMPTION_STATUSES),
            ),
        ),
        date_column="d.redeemed_on",
        from_on=from_on,
        to_on=to_on,
        order_by="d.redeemed_on, d.code",
    )
    return [_redemption_view(conn, row) for row in rows]
