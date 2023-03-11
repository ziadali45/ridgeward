"""Loyalty tiers: exact thresholds, multipliers, benefits.

A tier is a rung a member earns by rolling twelve-month earn
activity, never a label anyone assigns. Its threshold is exact
points, its earn multiplier exact basis points applied to
future earns while the member holds the tier, and its benefits
a validated set. Two active tiers never share a threshold, so
derivation is unambiguous; retiring a tier is terminal and
members who held it fall to the next rung they still meet.
Repricing a threshold or multiplier changes future derivation
and future earns only: earn lots snapshot the multiplier they
were posted under.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.loyalty_common import (
    account_states,
    apply_register_update,
    as_of_date,
    clean_name,
    clean_notes,
    clean_set,
    register,
    require_reason,
    stored_list,
)
from ridgeward.store import Store
from ridgeward.vocab_loyalty import (
    BENEFITS,
    MAX_MULTIPLIER_BPS,
    MAX_THRESHOLD_POINTS,
    MIN_MULTIPLIER_BPS,
    TIER_STATUSES,
    TIER_TRANSITIONS,
)

_TIER_SELECT = (
    "SELECT t.*, "
    "(SELECT COUNT(*) FROM loyalty_rewards r WHERE r.min_tier_id = t.id "
    "AND r.status = 'active') AS gated_rewards, "
    "(SELECT COUNT(*) FROM loyalty_earns e WHERE e.tier_code = t.code "
    "AND e.status = 'posted') AS earns_posted, "
    "(SELECT COALESCE(SUM(e.points), 0) FROM loyalty_earns e "
    "WHERE e.tier_code = t.code AND e.status = 'posted') AS points_posted "
    "FROM loyalty_tiers t "
)
_TIER_FIELDS_TEXT = (
    "id code name threshold_points earn_multiplier_bps status status_reason "
    "gated_rewards earns_posted points_posted notes"
)
_TIER_FIELDS: tuple[str, ...] = tuple(_TIER_FIELDS_TEXT.split())


def _tier_dict(row: sqlite3.Row) -> dict[str, object]:
    tier = records.row_dict(row, _TIER_FIELDS)
    tier["benefits"] = stored_list(row["benefits"])
    return tier


get_tier = mapped_getter(
    _TIER_SELECT + "WHERE t.code = ?", "loyalty tier", "loyalty_tier_not_found", _tier_dict
)


def _require_threshold_free(
    conn: sqlite3.Connection, threshold: int, exclude_code: str | None
) -> None:
    """No second active tier may claim an exact threshold."""
    row = conn.execute(
        "SELECT code FROM loyalty_tiers WHERE status = 'active' "
        "AND threshold_points = ? AND (? IS NULL OR code != ?)",
        (threshold, exclude_code, exclude_code),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            f"active loyalty tier {row['code']} already holds threshold {threshold}",
            code="tier_threshold_taken",
        )


def create_tier(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    threshold_points: int,
    earn_multiplier_bps: int,
    benefits: tuple[str, ...] = (),
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "tier code")
    threshold = validation.require_int(
        threshold_points, "threshold_points", minimum=0, maximum=MAX_THRESHOLD_POINTS
    )
    values = (
        clean_code,
        clean_name(name),
        threshold,
        validation.require_int(
            earn_multiplier_bps,
            "earn_multiplier_bps",
            minimum=MIN_MULTIPLIER_BPS,
            maximum=MAX_MULTIPLIER_BPS,
        ),
        clean_set(benefits, "benefits", BENEFITS),
        clean_notes(notes),
    )
    with store.write_transaction():
        _require_threshold_free(store.conn, threshold, None)
        register(
            store,
            actor,
            "tier",
            clean_code,
            sql=(
                "INSERT INTO loyalty_tiers(code, name, threshold_points, "
                "earn_multiplier_bps, benefits, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=values,
        )
    return get_tier(store.conn, clean_code)


def list_tiers(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    search: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    """Tiers by threshold, with derived member counts on a date."""
    rows = records.filtered_rows(
        conn,
        _TIER_SELECT,
        _TIER_FIELDS,
        (("t.status", validation.optional_choice(status, "status", TIER_STATUSES)),),
        search_pattern=validation.search_pattern(search),
        search_columns=("t.code", "t.name"),
        order_by="t.threshold_points",
        mapper=_tier_dict,
    )
    # filtered_rows orders by one identifier; code breaks ties in
    # Python so retired rungs at one threshold stay stable.
    rows.sort(key=lambda tier: (int(str(tier["threshold_points"])), str(tier["code"])))
    states = account_states(conn, as_of_date(as_of))
    for tier in rows:
        tier["members_count"] = sum(
            1 for state in states.values() if state["tier_code"] == tier["code"]
        )
    return rows


def update_tier(
    store: Store,
    actor: str,
    tier_code: str,
    *,
    name: str | None = None,
    threshold_points: int | None = None,
    earn_multiplier_bps: int | None = None,
    benefits: tuple[str, ...] | None = None,
    status: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a tier or retire it terminally, stating why."""
    clean_status = (
        validation.require_choice(status, "status", TIER_STATUSES) if status else None
    )
    clean_reason = (
        require_reason(reason, "retire a loyalty tier")
        if clean_status == "retired"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name),
        (
            "threshold_points",
            threshold_points,
            validation.bounded("threshold_points", MAX_THRESHOLD_POINTS),
        ),
        (
            "earn_multiplier_bps",
            earn_multiplier_bps,
            validation.bounded(
                "earn_multiplier_bps", MAX_MULTIPLIER_BPS, MIN_MULTIPLIER_BPS
            ),
        ),
        ("notes", notes, clean_notes),
    )
    if benefits is not None:
        updates["benefits"] = clean_set(benefits, "benefits", BENEFITS)
    with store.write_transaction():
        tier = get_tier(store.conn, tier_code)
        comparable = dict(tier)
        stored = tier["benefits"]
        comparable["benefits"] = ",".join(stored) if isinstance(stored, list) else ""
        resulting_status = clean_status or str(tier["status"])
        resulting_threshold = updates.get("threshold_points", tier["threshold_points"])
        if resulting_status == "active" and isinstance(resulting_threshold, int):
            _require_threshold_free(store.conn, resulting_threshold, str(tier["code"]))
        apply_register_update(
            store,
            actor,
            "tier",
            comparable,
            updates,
            status=clean_status,
            reason=clean_reason,
            transitions=TIER_TRANSITIONS,
            label="loyalty tier",
        )
    return get_tier(store.conn, tier_code)


def require_active_tier(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A tier that may gate a reward: exists and still active."""
    tier = get_tier(conn, code)
    if tier["status"] != "active":
        raise ConflictError(
            f"loyalty tier {tier['code']} is retired and gates nothing",
            code="loyalty_tier_retired",
        )
    return tier
