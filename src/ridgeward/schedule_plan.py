"""Reading patrol schedule plans and their seat assignments.

A plan records every seat its coverage requirements demanded,
filled or not, with the verdicts behind each outcome. This
module reads that record back; filling the seats greedily
lives in ``schedule_plan_generate``.
"""

from __future__ import annotations

from ridgeward import (
    records,
    validation,
    vocab,
)
from ridgeward.records_core import field_tuple

PLAN_FIELDS: tuple[str, ...] = field_tuple(
    "id code starts_on ends_on status force_approved notes approved_at slots "
    "filled unfilled blocking_unfilled"
)
ASSIGNMENT_FIELDS: tuple[str, ...] = field_tuple(
    "requirement_code zone_code role priority on_date seat starts_at ends_at "
    "status member_code shift_code"
)
_PLAN_SELECT = (
    "SELECT p.*, COUNT(a.id) AS slots, "
    "COALESCE(SUM(a.status = 'filled'), 0) AS filled, "
    "COALESCE(SUM(a.status = 'unfilled'), 0) AS unfilled, "
    "COALESCE(SUM(a.status = 'unfilled' AND a.priority IN ('high', 'critical')), 0) "
    "AS blocking_unfilled "
    "FROM schedule_plans p LEFT JOIN plan_assignments a ON a.plan_id = p.id "
)
_ASSIGNMENT_SELECT = (
    "SELECT a.*, r.code AS requirement_code, z.code AS zone_code, "
    "m.code AS member_code FROM plan_assignments a "
    "JOIN coverage_requirements r ON r.id = a.requirement_id "
    "JOIN zones z ON z.id = a.zone_id "
    "LEFT JOIN members m ON m.id = a.member_id "
)


def _plan_dict(row: records.Row) -> dict[str, object]:
    record = records.row_dict(row, PLAN_FIELDS)
    record["force_approved"] = bool(record["force_approved"])
    return record


def get_plan(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _PLAN_SELECT + "WHERE p.code = ? GROUP BY p.id",
        code,
        "schedule plan",
        "plan_not_found",
    )
    return _plan_dict(row)


def list_plans(conn: records.Connection, *, status: str | None = None) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.PLAN_STATUSES)
    rows = conn.execute(
        _PLAN_SELECT
        + "WHERE (? IS NULL OR p.status = ?) GROUP BY p.id ORDER BY p.starts_on, p.code",
        (clean_status, clean_status),
    ).fetchall()
    return [_plan_dict(row) for row in rows]


def plan_assignments(conn: records.Connection, plan_id: int) -> list[dict[str, object]]:
    return records.list_rows(
        conn,
        _ASSIGNMENT_SELECT
        + "WHERE a.plan_id = ? ORDER BY a.on_date, a.starts_at, a.requirement_id, a.seat",
        (plan_id,),
        ASSIGNMENT_FIELDS,
    )


def show_plan(conn: records.Connection, code: str) -> dict[str, object]:
    plan = get_plan(conn, code)
    plan["assignments"] = plan_assignments(conn, records.record_id(plan))
    return plan
