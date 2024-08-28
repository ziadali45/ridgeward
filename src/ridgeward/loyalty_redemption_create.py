"""Loyalty redemption creation: tier gate and FIFO allocation.

Split from ``loyalty_redemptions``, which keeps the redemption
register reads. A redemption is earned only when the member
is active, the reward is active, the member's derived tier
at the redemption date meets the reward's snapshotted gate,
and unexpired lots cover the exact points cost. Lots are
consumed earliest-expiry first and every allocation is
recorded, so the balance after is exact.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.loyalty_common import account_state, fifo_plan, register, require_active_member
from ridgeward.loyalty_members import get_member
from ridgeward.loyalty_redemptions import get_redemption
from ridgeward.loyalty_rewards import require_active_reward
from ridgeward.store import Store
from ridgeward.ticketing_common import num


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
            columns="code member_id reward_id points_cost value_cents redeemed_on status notes",
            literals={"status": "completed"},
            values=(
                clean_code,
                member["id"],
                reward["id"],
                cost,
                reward["value_cents"],
                timeutil.format_date(redeemed),
                dc.clean_notes(notes),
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
