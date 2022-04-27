"""Candidate evaluation for the schedule planner.

Loads every input the greedy planner needs in a handful of batched
queries (members, certificates, declarations, roster blocks, existing
rostered shifts) and answers, for one member and one seat, whether the
member may take it and if not, under which stable rejection category.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ridgeward import scheduling, timeutil, vocab


@dataclass(frozen=True)
class Interval:
    starts: datetime
    ends: datetime
    label: str

    @property
    def minutes(self) -> int:
        return int((self.ends - self.starts).total_seconds()) // 60


@dataclass(frozen=True)
class Slot:
    requirement: dict[str, object]
    on_date: date
    seat: int
    starts: datetime
    ends: datetime

    @property
    def minutes(self) -> int:
        return int((self.ends - self.starts).total_seconds()) // 60


@dataclass
class PlannerInputs:
    members: list[dict[str, object]]
    certificates: dict[int, list[tuple[str, str, str]]]
    declarations: dict[tuple[int, str], list[dict[str, object]]]
    blocks: dict[int, list[Interval]]
    rostered: dict[int, list[Interval]] = field(default_factory=dict)
    planned: dict[int, list[Interval]] = field(default_factory=dict)
    planned_minutes: dict[int, int] = field(default_factory=dict)
    rostered_minutes: dict[int, int] = field(default_factory=dict)


def load_inputs(conn: sqlite3.Connection, starts_on: date, ends_on: date) -> PlannerInputs:
    member_rows = conn.execute("SELECT id, code, status FROM members ORDER BY code").fetchall()
    inputs = PlannerInputs(
        members=[dict(row) for row in member_rows],
        certificates={},
        declarations={},
        blocks={},
    )
    for row in conn.execute(
        "SELECT member_id, kind, issued_on, expires_on FROM certifications"
    ).fetchall():
        inputs.certificates.setdefault(int(row["member_id"]), []).append(
            (str(row["kind"]), str(row["issued_on"]), str(row["expires_on"]))
        )
    for row in conn.execute(
        "SELECT * FROM schedule_availability WHERE on_date BETWEEN ? AND ?",
        (timeutil.format_date(starts_on), timeutil.format_date(ends_on)),
    ).fetchall():
        key = (int(row["member_id"]), str(row["on_date"]))
        inputs.declarations.setdefault(key, []).append(dict(row))
    window_start = datetime.combine(starts_on, datetime.min.time())
    window_end = datetime.combine(ends_on + timedelta(days=1), datetime.min.time())
    for row in conn.execute(
        "SELECT member_id, kind, starts_at, ends_at FROM availability_blocks "
        "WHERE kind IN ('time_off', 'unavailable') AND starts_at < ? AND ends_at > ?",
        (timeutil.format_datetime(window_end), timeutil.format_datetime(window_start)),
    ).fetchall():
        inputs.blocks.setdefault(int(row["member_id"]), []).append(
            Interval(
                timeutil.parse_stored_datetime(str(row["starts_at"])),
                timeutil.parse_stored_datetime(str(row["ends_at"])),
                f"{row['kind']} block",
            )
        )
    # Rest, consecutive-day, and 7-day-hour rules all look beyond the plan
    # window, so rostered shifts are loaded with a three-week margin.
    margin_start = window_start - timedelta(days=21)
    margin_end = window_end + timedelta(days=21)
    for row in conn.execute(
        "SELECT a.member_id, s.code AS shift_code, s.starts_at, s.ends_at "
        "FROM assignments a JOIN shifts s ON s.id = a.shift_id "
        "WHERE a.status IN ('assigned', 'confirmed') AND s.status != 'cancelled' "
        "AND s.starts_at < ? AND s.ends_at > ? ORDER BY s.starts_at",
        (timeutil.format_datetime(margin_end), timeutil.format_datetime(margin_start)),
    ).fetchall():
        interval = Interval(
            timeutil.parse_stored_datetime(str(row["starts_at"])),
            timeutil.parse_stored_datetime(str(row["ends_at"])),
            f"shift {row['shift_code']}",
        )
        member_pk = int(row["member_id"])
        inputs.rostered.setdefault(member_pk, []).append(interval)
        if window_start <= interval.starts < window_end:
            inputs.rostered_minutes[member_pk] = (
                inputs.rostered_minutes.get(member_pk, 0) + interval.minutes
            )
    return inputs


def expand_slots(
    requirements: list[dict[str, object]], starts_on: date, ends_on: date
) -> list[Slot]:
    slots: list[Slot] = []
    for offset in range((ends_on - starts_on).days + 1):
        on_date = starts_on + timedelta(days=offset)
        for requirement in requirements:
            if not scheduling.requirement_applies(requirement, on_date):
                continue
            start_clock = scheduling.parse_clock(str(requirement["start_time"]), "start_time")
            end_clock = scheduling.parse_clock(str(requirement["end_time"]), "end_time")
            for seat in range(1, int(str(requirement["min_count"])) + 1):
                slots.append(
                    Slot(
                        requirement=requirement,
                        on_date=on_date,
                        seat=seat,
                        starts=datetime.combine(on_date, start_clock),
                        ends=datetime.combine(on_date, end_clock),
                    )
                )
    slots.sort(
        key=lambda slot: (
            slot.on_date,
            vocab.SCHEDULE_PRIORITY_RANK[str(slot.requirement["priority"])],
            slot.starts,
            str(slot.requirement["zone_code"]),
            str(slot.requirement["code"]),
            slot.seat,
        )
    )
    return slots


def _declaration_covers(declaration: dict[str, object], slot: Slot) -> bool:
    if declaration["start_time"] is None:
        return True
    start = scheduling.parse_clock(str(declaration["start_time"]), "start_time")
    end = scheduling.parse_clock(str(declaration["end_time"]), "end_time")
    return start <= slot.starts.time() and slot.ends.time() <= end


def _declaration_overlaps(declaration: dict[str, object], slot: Slot) -> bool:
    if declaration["start_time"] is None:
        return True
    start = scheduling.parse_clock(str(declaration["start_time"]), "start_time")
    end = scheduling.parse_clock(str(declaration["end_time"]), "end_time")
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
