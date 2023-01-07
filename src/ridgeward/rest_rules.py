"""Rest rules for patrol scheduling, per role with a global fallback.

The global row is seeded by migration 20. A role row replaces it whole;
partial CLI updates merge onto the effective values so setting one limit
never silently resets the others.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil, validation, vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store


def _stored_rest_rule(conn: sqlite3.Connection, scope: str) -> dict[str, object] | None:
    row = conn.execute("SELECT * FROM rest_rules WHERE role = ?", (scope,)).fetchone()
    if row is None:
        return None
    return {
        "role": scope,
        "min_rest_hours": int(row["min_rest_hours"]),
        "max_consecutive_days": int(row["max_consecutive_days"]),
        "max_hours_7d": int(row["max_hours_7d"]),
        "source": "stored",
    }


def effective_rest_rule(conn: sqlite3.Connection, role: str) -> dict[str, object]:
    """Role row if present, else the global row, else seeded defaults."""
    clean_role = validation.require_choice(role, "role", vocab.REST_RULE_SCOPES)
    if clean_role != "global":
        role_rule = _stored_rest_rule(conn, clean_role)
        if role_rule is not None:
            return role_rule
    global_rule = _stored_rest_rule(conn, "global")
    if global_rule is not None:
        if clean_role != "global":
            global_rule = {**global_rule, "role": clean_role, "source": "global"}
        return global_rule
    return {
        "role": clean_role,
        "min_rest_hours": vocab.REST_DEFAULT_MIN_HOURS,
        "max_consecutive_days": vocab.REST_DEFAULT_MAX_CONSECUTIVE_DAYS,
        "max_hours_7d": vocab.REST_DEFAULT_MAX_HOURS_7D,
        "source": "default",
    }


def list_rest_rules(conn: sqlite3.Connection) -> list[dict[str, object]]:
    return [effective_rest_rule(conn, scope) for scope in vocab.REST_RULE_SCOPES]


def set_rest_rule(
    store: Store,
    actor: str,
    *,
    role: str = "global",
    min_rest_hours: int | None = None,
    max_consecutive_days: int | None = None,
    max_hours_7d: int | None = None,
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.REST_RULE_SCOPES)
    if min_rest_hours is None and max_consecutive_days is None and max_hours_7d is None:
        raise ValidationError(
            "pass at least one of --min-rest-hours, --max-consecutive-days, --max-hours-7d",
            code="no_changes",
        )
    clean_rest = validation.optional_int(min_rest_hours, "min_rest_hours", minimum=0, maximum=72)
    clean_days = validation.optional_int(
        max_consecutive_days, "max_consecutive_days", minimum=1, maximum=14
    )
    clean_hours = validation.optional_int(max_hours_7d, "max_hours_7d", minimum=1, maximum=112)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        current = effective_rest_rule(store.conn, clean_role)
        merged = {
            "min_rest_hours": clean_rest
            if clean_rest is not None
            else int(str(current["min_rest_hours"])),
            "max_consecutive_days": clean_days
            if clean_days is not None
            else int(str(current["max_consecutive_days"])),
            "max_hours_7d": clean_hours
            if clean_hours is not None
            else int(str(current["max_hours_7d"])),
        }
        if all(int(str(current[key])) == value for key, value in merged.items()) and (
            current["source"] == "stored"
        ):
            raise ValidationError(
                f"rest rule for {clean_role} already has those values", code="no_changes"
            )
        store.execute_audited(
            actor,
            "set",
            "rest_rule",
            None,
            "INSERT INTO rest_rules(role, min_rest_hours, max_consecutive_days, "
            "max_hours_7d, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(role) DO UPDATE SET min_rest_hours = excluded.min_rest_hours, "
            "max_consecutive_days = excluded.max_consecutive_days, "
            "max_hours_7d = excluded.max_hours_7d, updated_at = excluded.updated_at",
            (
                clean_role,
                merged["min_rest_hours"],
                merged["max_consecutive_days"],
                merged["max_hours_7d"],
                stamp,
                stamp,
            ),
            {"role": clean_role, **merged},
        )
    return effective_rest_rule(store.conn, clean_role)
