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

from ridgeward import schedule_clock, scheduling, timeutil, vocab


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
            start_clock = schedule_clock.parse_clock(str(requirement["start_time"]), "start_time")
            end_clock = schedule_clock.parse_clock(str(requirement["end_time"]), "end_time")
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
