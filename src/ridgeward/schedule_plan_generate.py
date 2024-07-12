"""Generating a patrol schedule plan seat by seat.

Split from ``schedule_plan``, which keeps reading plans back.
Generation expands coverage requirements into seats in a
deterministic order and fills each one greedily, recording a
verdict for every member considered so an unfilled seat can
explain itself instead of merely being empty.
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
from ridgeward.schedule_plan import show_plan
from ridgeward.store import Store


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
        plan_id = store.insert_stamped(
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
            ),
            {
                "code": clean_code,
                "starts_on": timeutil.format_date(range_start),
                "ends_on": timeutil.format_date(range_end),
            },
            stamp=stamp,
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
