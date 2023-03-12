"""Loyalty reward catalogue: exact points cost, cent value.

A reward is what points buy: a kind, an exact points cost, an
exact cent value for liability and redemption reporting, and
optionally a minimum tier whose threshold is snapshotted at
catalogue time, so retuning a tier never silently re-gates a
reward already on sale. Redemption snapshots cost and value,
so repricing here changes future redemptions only. Retiring
is terminal; redemptions already completed keep their terms.
The implied cents per point travel as an exact scaled figure,
never a float.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.loyalty_common import (
    apply_register_update,
    clean_name,
    clean_notes,
    num,
    ratio_round,
    register,
    require_reason,
)
from ridgeward.loyalty_tiers import require_active_tier
from ridgeward.store import Store
from ridgeward.vocab_loyalty import (
    MAX_POINTS_COST,
    MAX_VALUE_CENTS,
    REWARD_KINDS,
    REWARD_STATUSES,
    TIER_TRANSITIONS,
)

_REWARD_SELECT = (
    "SELECT r.*, t.code AS min_tier_code, "
    "(SELECT COUNT(*) FROM loyalty_redemptions d WHERE d.reward_id = r.id "
    "AND d.status = 'completed') AS redemptions_count, "
    "(SELECT COALESCE(SUM(d.points_cost), 0) FROM loyalty_redemptions d "
    "WHERE d.reward_id = r.id AND d.status = 'completed') AS points_redeemed, "
    "(SELECT COALESCE(SUM(d.value_cents), 0) FROM loyalty_redemptions d "
    "WHERE d.reward_id = r.id AND d.status = 'completed') AS value_redeemed_cents "
    "FROM loyalty_rewards r LEFT JOIN loyalty_tiers t ON t.id = r.min_tier_id "
)
_REWARD_FIELDS_TEXT = (
    "id code name kind points_cost value_cents min_tier_code "
    "min_threshold_points status status_reason redemptions_count "
    "points_redeemed value_redeemed_cents notes"
)
_REWARD_FIELDS: tuple[str, ...] = tuple(_REWARD_FIELDS_TEXT.split())


def _reward_dict(row: sqlite3.Row) -> dict[str, object]:
    reward = records.row_dict(row, _REWARD_FIELDS)
    cost = num(reward, "points_cost")
    # Hundredths of a cent per point, half up: 8,000 cents for
    # 300 points is 26.67 cents a point, stated as 2667.
    reward["cents_per_point_x100"] = (
        ratio_round(num(reward, "value_cents") * 100, cost) if cost else None
    )
    return reward


get_reward = mapped_getter(
    _REWARD_SELECT + "WHERE r.code = ?",
    "loyalty reward",
    "loyalty_reward_not_found",
    _reward_dict,
)


def create_reward(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    points_cost: int,
    value_cents: int,
    min_tier_code: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "reward code")
    head = (
        clean_code,
        clean_name(name),
        validation.require_choice(kind, "kind", REWARD_KINDS),
        validation.require_int(
            points_cost, "points_cost", minimum=1, maximum=MAX_POINTS_COST
        ),
        validation.require_int(
            value_cents, "value_cents", minimum=0, maximum=MAX_VALUE_CENTS
        ),
    )
    with store.write_transaction():
        tier = require_active_tier(store.conn, min_tier_code) if min_tier_code else None
        register(
            store,
            actor,
            "reward",
            clean_code,
            sql=(
                "INSERT INTO loyalty_rewards(code, name, kind, points_cost, "
                "value_cents, min_tier_id, min_threshold_points, status, notes, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=(
                *head,
                tier["id"] if tier else None,
                tier["threshold_points"] if tier else 0,
                clean_notes(notes),
            ),
        )
    return get_reward(store.conn, clean_code)


def list_rewards(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    return records.filtered_rows(
        conn,
        _REWARD_SELECT,
        _REWARD_FIELDS,
        (
            ("r.kind", validation.optional_choice(kind, "kind", REWARD_KINDS)),
            ("r.status", validation.optional_choice(status, "status", REWARD_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("r.code", "r.name"),
        order_by="r.code",
        mapper=_reward_dict,
    )


def update_reward(
    store: Store,
    actor: str,
    reward_code: str,
    *,
    name: str | None = None,
    points_cost: int | None = None,
    value_cents: int | None = None,
    min_tier_code: str | None = None,
    clear_min_tier: bool = False,
    status: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Reprice, re-gate, or retire a reward; kind is identity."""
    if clear_min_tier and min_tier_code:
        raise ValidationError(
            "state only one of --min-tier or --clear-min-tier", code="invalid_min_tier"
        )
    clean_status = (
        validation.require_choice(status, "status", REWARD_STATUSES) if status else None
    )
    clean_reason = (
        require_reason(reason, "retire a loyalty reward")
        if clean_status == "retired"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name),
        ("points_cost", points_cost, validation.bounded("points_cost", MAX_POINTS_COST, 1)),
        ("value_cents", value_cents, validation.bounded("value_cents", MAX_VALUE_CENTS)),
        ("notes", notes, clean_notes),
    )
    with store.write_transaction():
        reward = get_reward(store.conn, reward_code)
        if clear_min_tier:
            updates["min_tier_id"] = None
            updates["min_threshold_points"] = 0
        elif min_tier_code:
            tier = require_active_tier(store.conn, min_tier_code)
            updates["min_tier_id"] = tier["id"]
            updates["min_threshold_points"] = tier["threshold_points"]
        comparable = dict(reward)
        # The view names the gate by code; compare the stored id
        # and threshold so restating the same gate is a no-op.
        row = store.conn.execute(
            "SELECT min_tier_id FROM loyalty_rewards WHERE id = ?", (reward["id"],)
        ).fetchone()
        comparable["min_tier_id"] = row["min_tier_id"]
        apply_register_update(
            store,
            actor,
            "reward",
            comparable,
            updates,
            status=clean_status,
            reason=clean_reason,
            transitions=TIER_TRANSITIONS,
            label="loyalty reward",
        )
    return get_reward(store.conn, reward_code)


def require_active_reward(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A reward that may be redeemed: exists and still active."""
    reward = get_reward(conn, code)
    if reward["status"] != "active":
        raise ConflictError(
            f"loyalty reward {reward['code']} is retired and redeems nothing",
            code="loyalty_reward_retired",
        )
    return reward
