"""Candidate verdicts for the schedule planner.

Split from schedule_candidates: loading inputs and expanding
slots stay there; whether one member may take one seat, and
the stable rejection category when not, is judged here.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import schedule_clock, timeutil, vocab
from ridgeward.schedule_candidates import Interval, PlannerInputs, Slot


def _declaration_covers(declaration: dict[str, object], slot: Slot) -> bool:
    if declaration["start_time"] is None:
        return True
    start = schedule_clock.parse_clock(str(declaration["start_time"]), "start_time")
    end = schedule_clock.parse_clock(str(declaration["end_time"]), "end_time")
    return start <= slot.starts.time() and slot.ends.time() <= end

def _declaration_overlaps(declaration: dict[str, object], slot: Slot) -> bool:
    if declaration["start_time"] is None:
        return True
    start = schedule_clock.parse_clock(str(declaration["start_time"]), "start_time")
    end = schedule_clock.parse_clock(str(declaration["end_time"]), "end_time")
    return start < slot.ends.time() and slot.starts.time() < end

def _availability_verdict(
    inputs: PlannerInputs, member_pk: int, slot: Slot
) -> tuple[str | None, bool, str]:
    """(rejection category, preferred, detail) from declared availability."""
    for block in inputs.blocks.get(member_pk, []):
        if block.starts < slot.ends and slot.starts < block.ends:
            return "unavailable", False, f"covered by a {block.label}"
    declared = inputs.declarations.get((member_pk, timeutil.format_date(slot.on_date)), [])
    for declaration in declared:
        if declaration["kind"] == "unavailable" and _declaration_overlaps(declaration, slot):
            return "unavailable", False, "declared unavailable for this window"
    positive = [item for item in declared if item["kind"] in ("available", "preferred")]
    covering = [item for item in positive if _declaration_covers(item, slot)]
    if positive and not covering:
        return "unavailable", False, "declared window does not cover this slot"
    preferred = any(item["kind"] == "preferred" for item in covering)
    detail = "declared preferred" if preferred else "available"
    return None, preferred, detail

def _rest_verdict(intervals: list[Interval], slot: Slot, rule: dict[str, object]) -> str | None:
    min_rest = timedelta(hours=int(str(rule["min_rest_hours"])))
    for interval in intervals:
        if interval.ends <= slot.starts and slot.starts - interval.ends < min_rest:
            gap = (slot.starts - interval.ends).total_seconds() / 3600
            return f"only {gap:g}h rest after {interval.label}"
        if slot.ends <= interval.starts and interval.starts - slot.ends < min_rest:
            gap = (interval.starts - slot.ends).total_seconds() / 3600
            return f"only {gap:g}h rest before {interval.label}"
    work_dates = {interval.starts.date() for interval in intervals}
    work_dates.add(slot.on_date)
    run = 1
    cursor = slot.on_date - timedelta(days=1)
    while cursor in work_dates:
        run += 1
        cursor -= timedelta(days=1)
    cursor = slot.on_date + timedelta(days=1)
    while cursor in work_dates:
        run += 1
        cursor += timedelta(days=1)
    if run > int(str(rule["max_consecutive_days"])):
        return f"would be day {run} in a row (max {rule['max_consecutive_days']})"
    return None

def _hours_verdict(intervals: list[Interval], slot: Slot, rule: dict[str, object]) -> str | None:
    limit_minutes = int(str(rule["max_hours_7d"])) * 60
    for offset in range(7):
        window_start = slot.on_date - timedelta(days=offset)
        window_end = window_start + timedelta(days=6)
        total = slot.minutes + sum(
            interval.minutes
            for interval in intervals
            if window_start <= interval.starts.date() <= window_end
        )
        if total > limit_minutes:
            return (
                f"{total / 60:g}h in 7 days from {window_start.isoformat()} "
                f"(max {rule['max_hours_7d']}h)"
            )
    return None

def evaluate_candidate(
    inputs: PlannerInputs, member: dict[str, object], slot: Slot, rule: dict[str, object]
) -> tuple[str | None, bool, str]:
    member_pk = int(str(member["id"]))
    if member["status"] != "active":
        return "unavailable", False, f"member is {member['status']}, not active"
    role = str(slot.requirement["role"])
    held = {
        kind
        for kind, issued, expires in inputs.certificates.get(member_pk, [])
        if issued <= timeutil.format_date(slot.on_date) <= expires
    }
    missing = [kind for kind in vocab.ROLE_REQUIRED_CERTIFICATIONS[role] if kind not in held]
    if missing:
        return "no_cert", False, f"lacks valid {', '.join(missing)} for role {role}"
    category, preferred, detail = _availability_verdict(inputs, member_pk, slot)
    if category is not None:
        return category, False, detail
    intervals = inputs.rostered.get(member_pk, []) + inputs.planned.get(member_pk, [])
    for interval in intervals:
        if interval.starts < slot.ends and slot.starts < interval.ends:
            return "overlap", False, f"already rostered on {interval.label}"
    rest_detail = _rest_verdict(intervals, slot, rule)
    if rest_detail is not None:
        return "rest", False, rest_detail
    hours_detail = _hours_verdict(intervals, slot, rule)
    if hours_detail is not None:
        return "max_hours", False, hours_detail
    return None, preferred, detail
