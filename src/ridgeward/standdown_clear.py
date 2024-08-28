"""Clearing a stand-down order before its end date.

Split from ``standdowns``, which keeps ordering members
off duty and reading active orders back. Clearing needs
a lead other than the member themselves, and only an
order still active on the cleared date can be cleared:
an expired order stays expired, never backdated.
"""

from __future__ import annotations

from ridgeward import records, timeutil
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.standdowns import _SELECT, _dict, _require_lead, get_standdown
from ridgeward.store import Store


def clear_standdown(
    store: Store,
    actor: str,
    code: str,
    *,
    cleared_by_code: str,
    cleared_on: str | None = None,
) -> dict[str, object]:
    day = timeutil.parse_date(cleared_on, "cleared_on") if cleared_on else timeutil.today_utc()
    with store.write_transaction():
        row = records.fetch_by_code(
            store.conn, _SELECT + "WHERE d.code = ?", code, "stand-down", "standdown_not_found"
        )
        current = _dict(row, day)
        if current["status"] != "active":
            raise ConflictError(
                f"stand-down {current['code']} is {current['status']} and cannot be cleared",
                code="standdown_not_active",
            )
        if day < timeutil.parse_stored_date(str(row["starts_on"])):
            raise ValidationError(
                "cleared_on must not be before starts_on", code="standdown_window_invalid"
            )
        cleared_by = _require_lead(store.conn, cleared_by_code, "clear a stand-down")
        if cleared_by["id"] == row["member_id"]:
            raise ConflictError(
                f"member {cleared_by['code']} cannot clear their own stand-down",
                code="standdown_self_clear",
            )
        store.execute_audited(
            actor,
            "clear",
            "stand_down",
            int(row["id"]),
            "UPDATE stand_downs SET status = 'cleared', cleared_by_id = ?, cleared_on = ?, "
            "updated_at = ? WHERE id = ?",
            (cleared_by["id"], day.isoformat(), timeutil.now_stamp(), row["id"]),
            {
                "code": current["code"],
                "member": current["member_code"],
                "cleared_by": cleared_by["code"],
            },
        )
    return get_standdown(store.conn, code, as_of=day.isoformat())
