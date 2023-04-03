"""Loyalty redemptions: FIFO points for catalogue rewards.

A redemption is earned only when the member is active, the
reward is active, the member's derived tier at the redemption
date meets the reward's snapshotted gate, and unexpired lots
cover the exact points cost. Lots are consumed earliest-expiry
first and every allocation is recorded, so the balance after
is exact and cancelling restores precisely the lots taken --
though a lot that expired meanwhile stays expired. Cost and
cent value snapshot from the catalogue at redemption time.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import timeutil, validation
from ridgeward.dining_common import (
    clean_notes,
    require_reason,
)
from ridgeward.errors import ConflictError, NotFoundError
from ridgeward.loyalty_common import (
    account_state,
    fifo_plan,
    move_status,
    register,
    require_active_member,
)
from ridgeward.loyalty_members import get_member
from ridgeward.loyalty_rewards import get_reward, require_active_reward
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.tour_common import window_rows
from ridgeward.vocab_loyalty import REDEMPTION_STATUSES

_REDEMPTION_SELECT = (
    "SELECT d.*, m.code AS member_code, r.code AS reward_code, "
    "r.name AS reward_name, r.kind AS reward_kind "
    "FROM loyalty_redemptions d "
    "JOIN loyalty_members m ON m.id = d.member_id "
    "JOIN loyalty_rewards r ON r.id = d.reward_id "
)
_REDEMPTION_FIELDS_TEXT = (
    "id code member_code reward_code reward_name reward_kind points_cost "
    "value_cents redeemed_on status status_reason notes"
)
_REDEMPTION_FIELDS: tuple[str, ...] = tuple(_REDEMPTION_FIELDS_TEXT.split())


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


def _require_tier_gate(
    conn: sqlite3.Connection,
    member: dict[str, object],
    reward: dict[str, object],
    redeemed: date,
) -> dict[str, object]:
    """Derived tier at redemption must meet the reward gate."""
    state = account_state(conn, int(str(member["id"])), redeemed)
    gate = num(reward, "min_threshold_points")
    held = state["tier_threshold_points"]
    if gate > 0 and (held is None or int(str(held)) < gate):
        raise ConflictError(
            f"reward {reward['code']} needs a tier at {gate} rolling points; "
            f"member {member['code']} holds {state['tier_code']} "
            f"with {state['rolling_points']}",
            code="reward_tier_required",
        )
    return state


def create_redemption(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    reward_code: str,
    redeemed_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "redemption code")
    redeemed = (
        timeutil.parse_date(redeemed_on, "redeemed_on") if redeemed_on else timeutil.today_utc()
    )
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        require_active_member(member, "redeem points")
        if redeemed < timeutil.parse_stored_date(str(member["enrolled_on"])):
            raise ConflictError(
                f"redemption date {redeemed} is before member "
                f"{member['code']} enrolled {member['enrolled_on']}",
                code="redeem_before_enrolment",
            )
        reward = require_active_reward(store.conn, reward_code)
        _require_tier_gate(store.conn, member, reward, redeemed)
        cost = num(reward, "points_cost")
        plan = fifo_plan(store.conn, member, redeemed, cost)
        register(
            store,
            actor,
            "redemption",
            clean_code,
            sql=(
                "INSERT INTO loyalty_redemptions(code, member_id, reward_id, "
                "points_cost, value_cents, redeemed_on, status, notes, "
                "created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?)"
            ),
            values=(
                clean_code,
                member["id"],
                reward["id"],
                cost,
                reward["value_cents"],
                timeutil.format_date(redeemed),
                clean_notes(notes),
            ),
        )
        row = store.conn.execute(
            "SELECT id FROM loyalty_redemptions WHERE code = ?", (clean_code,)
        ).fetchone()
        redemption_id = int(row["id"])
        stamp = timeutil.now_stamp()
        for entry in plan:
            store.conn.execute(
                "INSERT INTO loyalty_redemption_allocations"
                "(redemption_id, earn_id, points, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (redemption_id, entry["earn_id"], entry["points"], stamp, stamp),
            )
        store.audit(
            actor,
            "allocate",
            "loyalty_redemption",
            redemption_id,
            {
                "code": clean_code,
                "member": member["code"],
                "reward": reward["code"],
                "points": cost,
                "allocations": [
                    {"earn": entry["earn_code"], "points": entry["points"]} for entry in plan
                ],
            },
        )
        balance_after = num(
            account_state(store.conn, int(str(member["id"])), redeemed),
            "balance_points",
        )
    view = get_redemption(store.conn, clean_code)
    view["balance_after_points"] = balance_after
    return view


def list_redemptions(
    conn: sqlite3.Connection,
    *,
    member_code: str | None = None,
    reward_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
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


def cancel_redemption(
    store: Store, actor: str, redemption_code: str, *, reason: str | None = None
) -> dict[str, object]:
    """Cancel terminally, restoring the allocated lots."""
    clean_reason = require_reason(reason, "cancel a loyalty redemption")
    with store.write_transaction():
        redemption = get_redemption(store.conn, redemption_code)
        if redemption["status"] != "completed":
            raise ConflictError(
                f"loyalty redemption {redemption['code']} is "
                f"{redemption['status']} and cannot cancel",
                code="redemption_not_completed",
            )
        move_status(
            store,
            actor,
            "redemption",
            redemption,
            "cancelled",
            clean_reason,
            extra={
                "points": redemption["points_cost"],
                "member": redemption["member_code"],
            },
        )
    return get_redemption(store.conn, redemption_code)
