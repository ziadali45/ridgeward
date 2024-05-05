"""Boundary repair flow: assignment and recheck-gated advance.

Split from terrain_repairs: opening and listing repairs stay
there; assigning a member and advancing status live here.
"""

from __future__ import annotations

from ridgeward import (
    members,
    records,
    terrain_boundary,
    terrain_boundary_checks,
    terrain_common,
    timeutil,
    validation,
    vocab_terrain,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.terrain_repairs import get_repair


def advance_repair(
    store: Store, actor: str, code: str, status: str, *, on: str | None = None
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.REPAIR_STATUSES)
    when = terrain_common.past_date(on, "on")
    with store.write_transaction():
        repair = get_repair(store.conn, code)
        records.require_transition(vocab_terrain.REPAIR_TRANSITIONS, repair, clean_status, "repair")
        if when < timeutil.parse_stored_date(str(repair["opened_on"])):
            raise ValidationError(
                f"on {timeutil.format_date(when)} is before opened_on {repair['opened_on']}",
                code="date_before_opened",
            )
        if clean_status == "done":
            segment = terrain_boundary.get_segment(store.conn, str(repair["segment_code"]))
            latest = terrain_boundary_checks.latest_check(store.conn, records.record_id(segment))
            rechecked = (
                latest is not None
                and latest["result"] == "pass"
                and str(latest["checked_at"])[:10] >= str(repair["opened_on"])
            )
            if not rechecked:
                raise ConflictError(
                    f"repair {repair['code']} cannot complete: segment "
                    f"{segment['code']} has no passing check on or after "
                    f"{repair['opened_on']}",
                    code="repair_recheck_required",
                )
        store.execute_audited(
            actor,
            "advance",
            "boundary_repair",
            records.record_id(repair),
            "UPDATE boundary_repairs SET status = ?, completed_on = ?, updated_at = ? WHERE id = ?",
            (
                clean_status,
                timeutil.format_date(when) if clean_status == "done" else None,
                timeutil.now_stamp(),
                repair["id"],
            ),
            {"code": repair["code"], "from": repair["status"], "to": clean_status},
        )
    return get_repair(store.conn, code)

def assign_repair(
    store: Store, actor: str, code: str, *, assigned_member_code: str
) -> dict[str, object]:
    """Hand an open repair to an active member; finished work stays put."""
    with store.write_transaction():
        repair = get_repair(store.conn, code)
        if repair["status"] not in vocab_terrain.REPAIR_OPEN_STATUSES:
            raise ConflictError(
                f"repair {repair['code']} is {repair['status']} and cannot be assigned",
                code="repair_not_open",
            )
        assignee_pk = members.active_member_id(store.conn, assigned_member_code, "assignee")
        if repair["assigned_member_code"] == assigned_member_code.upper():
            raise ValidationError(
                f"repair {repair['code']} is already assigned to {repair['assigned_member_code']}",
                code="no_changes",
            )
        store.execute_audited(
            actor,
            "assign",
            "boundary_repair",
            records.record_id(repair),
            "UPDATE boundary_repairs SET assigned_member_id = ?, updated_at = ? WHERE id = ?",
            (assignee_pk, timeutil.now_stamp(), repair["id"]),
            {"code": repair["code"], "assigned": assigned_member_code.upper()},
        )
    return get_repair(store.conn, code)
