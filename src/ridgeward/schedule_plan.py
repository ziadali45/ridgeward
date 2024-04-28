"""Greedy patrol schedule planner with first-class explanations.

Seats are filled in a deterministic order (date, priority, start time,
zone, requirement, seat). For each seat every member is evaluated and
the outcome stored: assigned, eligible but ranked behind the pick, or
rejected under one stable category. An unfilled seat therefore explains
itself instead of merely being empty. Ranking prefers a ``preferred``
declaration, then fewest minutes already planned (fairness), then
fewest existing rostered minutes in the plan window, then member code.
"""

from __future__ import annotations

import json

from ridgeward import (
    records,
    rest_rules,
    schedule_candidates,
    schedule_verdicts,
    scheduling,
    timeutil,
    validation,
    vocab,
)
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_PLAN_FIELDS_TEXT = (
    "id code starts_on ends_on status force_approved notes approved_at slots "
    "filled unfilled blocking_unfilled"
)
PLAN_FIELDS: tuple[str, ...] = tuple(_PLAN_FIELDS_TEXT.split())
_ASSIGNMENT_FIELDS_TEXT = (
    "requirement_code zone_code role priority on_date seat starts_at ends_at "
    "status member_code shift_code"
)
ASSIGNMENT_FIELDS: tuple[str, ...] = tuple(_ASSIGNMENT_FIELDS_TEXT.split())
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


def generate_plan(
    store: Store,
    actor: str,
    *,
    code: str,
    starts_on: str,
    ends_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "plan code")
    range_start = timeutil.parse_date(starts_on, "starts_on")
    range_end = timeutil.parse_date(ends_on, "ends_on") if ends_on else range_start
    if range_end < range_start:
        raise ValidationError("ends_on must not be before starts_on", code="date_range_invalid")
    if (range_end - range_start).days + 1 > vocab.MAX_PLAN_DAYS:
        raise ValidationError(
            f"a plan may span at most {vocab.MAX_PLAN_DAYS} days", code="plan_range_too_long"
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn,
            "schedule_plans",
            clean_code,
            label="schedule plan",
            error_code="duplicate_plan_code",
        )
        plan_id = store.insert_audited(
            actor,
            "generate",
            "schedule_plan",
            "INSERT INTO schedule_plans(code, starts_on, ends_on, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, 'draft', ?, ?, ?)",
            (
                clean_code,
                timeutil.format_date(range_start),
                timeutil.format_date(range_end),
                clean_notes,
                stamp,
                stamp,
            ),
            {
                "code": clean_code,
                "starts_on": timeutil.format_date(range_start),
                "ends_on": timeutil.format_date(range_end),
            },
        )
        inputs = schedule_candidates.load_inputs(store.conn, range_start, range_end)
        rules = {
            role: rest_rules.effective_rest_rule(store.conn, role) for role in vocab.SCHEDULE_ROLES
        }
        slots = schedule_candidates.expand_slots(
            scheduling.active_requirements(store.conn), range_start, range_end
        )
        for slot in slots:
            _fill_slot(store, plan_id, inputs, slot, rules[str(slot.requirement["role"])], stamp)
    return show_plan(store.conn, clean_code)


def _fill_slot(
    store: Store,
    plan_id: int,
    inputs: schedule_candidates.PlannerInputs,
    slot: schedule_candidates.Slot,
    rule: dict[str, object],
    stamp: str,
) -> None:
    verdicts: list[dict[str, object]] = []
    eligible: list[tuple[tuple[int, int, int, str], dict[str, object]]] = []
    planned_before: dict[str, int] = {}
    counts = dict.fromkeys(vocab.PLAN_REJECTION_CATEGORIES, 0)
    for member in inputs.members:
        category, preferred, detail = schedule_verdicts.evaluate_candidate(
            inputs, member, slot, rule
        )
        member_pk = int(str(member["id"]))
        if category is None:
            rank = (
                0 if preferred else 1,
                inputs.planned_minutes.get(member_pk, 0),
                inputs.rostered_minutes.get(member_pk, 0),
                str(member["code"]),
            )
            eligible.append((rank, member))
            planned_before[str(member["code"])] = rank[1]
            verdicts.append({"member": member["code"], "result": "eligible", "detail": detail})
        else:
            counts[category] += 1
            verdicts.append({"member": member["code"], "result": category, "detail": detail})
    eligible.sort(key=lambda item: item[0])
    chosen = eligible[0][1] if eligible else None
    for verdict in verdicts:
        if verdict["result"] != "eligible":
            continue
        minutes_before = planned_before[str(verdict["member"])]
        if chosen is not None and verdict["member"] == chosen["code"]:
            verdict["result"] = "assigned"
            verdict["detail"] = (
                f"{verdict['detail']}; {inputs.planned_minutes.get(int(str(chosen['id'])), 0)}"
                " planned minutes before this seat"
            )
        else:
            verdict["result"] = "eligible_not_chosen"
            verdict["detail"] = (
                f"{verdict['detail']}; ranked behind the pick ({minutes_before} planned minutes)"
            )
    requirement = slot.requirement
    records.insert(
        store.conn,
        "INSERT INTO plan_assignments(plan_id, requirement_id, member_id, zone_id, role, "
        "priority, on_date, seat, starts_at, ends_at, status, explanation, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            plan_id,
            requirement["id"],
            int(str(chosen["id"])) if chosen is not None else None,
            requirement["zone_id"],
            requirement["role"],
            requirement["priority"],
            timeutil.format_date(slot.on_date),
            slot.seat,
            timeutil.format_datetime(slot.starts),
            timeutil.format_datetime(slot.ends),
            "filled" if chosen is not None else "unfilled",
            json.dumps({"counts": counts, "candidates": verdicts}, sort_keys=True),
            stamp,
        ),
    )
    if chosen is not None:
        chosen_pk = int(str(chosen["id"]))
        label = f"plan seat {requirement['code']} {timeutil.format_date(slot.on_date)}"
        inputs.planned.setdefault(chosen_pk, []).append(
            schedule_candidates.Interval(slot.starts, slot.ends, label)
        )
        inputs.planned_minutes[chosen_pk] = inputs.planned_minutes.get(chosen_pk, 0) + slot.minutes
