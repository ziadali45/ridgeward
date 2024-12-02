"""Debrief lessons: capture rules, filters, and summaries."""

from conftest import Cli, flags
from debrief_support import (
    add_lesson,
    seed_debrief,
    seed_held_debrief,
    seed_resolved_incident,
)


def test_lesson_exact_record(held: Cli) -> None:
    lesson = add_lesson(
        held,
        category="terrain",
        severity="critical",
        text="Cornice was undercut above the traverse",
    )
    assert lesson["id"] == 1
    assert lesson["debrief_code"] == "DB-01"
    assert lesson["incident_code"] == "INC-01"
    assert lesson["incident_severity"] == "serious"
    assert lesson["category"] == "terrain"
    assert lesson["severity"] == "critical"
    assert lesson["text"] == "Cornice was undercut above the traverse"
    assert lesson["recorded_by_code"] == "M-FAC"


def test_lessons_only_while_held(resolved: Cli) -> None:
    seed_debrief(resolved)
    lesson_args = flags(
        debrief="DB-01",
        category="medical",
        severity="minor",
        text="Splint took two attempts",
        recorded_by="M-MED",
    )
    early = resolved.error("debrief", "lesson-add", *lesson_args)
    assert early == "lessons_require_held_debrief"
    resolved.ok("debrief", "cancel", "DB-01", "--reason", "Crew unavailable")
    cancelled = resolved.error("debrief", "lesson-add", *lesson_args)
    assert cancelled == "lessons_require_held_debrief"
    assert resolved.ok("debrief", "lesson-list") == []


def test_lesson_after_close_refused(held: Cli) -> None:
    add_lesson(held)
    held.ok("debrief", "close", "DB-01")
    late = held.error(
        "debrief",
        "lesson-add",
        *flags(
            debrief="DB-01",
            category="procedure",
            severity="info",
            text="Remembered afterwards",
            recorded_by="M-FAC",
        ),
    )
    assert late == "lessons_require_held_debrief"
    assert len(held.ok("debrief", "lesson-list", "--debrief", "DB-01")) == 1


def test_lesson_filters_and_search(resolved: Cli) -> None:
    seed_resolved_incident(resolved, "INC-02", severity="minor", day="11")
    seed_held_debrief(resolved)
    seed_held_debrief(resolved, "DB-02", incident="INC-02", facilitator="M-MED")
    add_lesson(
        resolved, category="communication", severity="major", text="Radio channel was congested"
    )
    add_lesson(
        resolved,
        category="equipment",
        severity="minor",
        text="Toboggan brake iced over",
        recorded_by="M-LEAD",
    )
    add_lesson(
        resolved,
        debrief="DB-02",
        category="communication",
        severity="info",
        text="Dispatch log was complete",
        recorded_by="M-MED",
    )
    comms = resolved.ok("debrief", "lesson-list", "--category", "communication")
    assert [row["text"] for row in comms] == [
        "Radio channel was congested",
        "Dispatch log was complete",
    ]
    serious = resolved.ok("debrief", "lesson-list", "--incident-severity", "serious")
    assert [row["category"] for row in serious] == ["communication", "equipment"]
    minor = resolved.ok("debrief", "lesson-list", "--severity", "minor")
    assert [row["incident_code"] for row in minor] == ["INC-01"]
    found = resolved.ok("debrief", "lesson-list", "--search", "toboggan")
    assert [row["id"] for row in found] == [2]
    escaped = resolved.ok("debrief", "lesson-list", "--search", "%")
    assert escaped == []


def test_lesson_summary_counts(held: Cli) -> None:
    add_lesson(held, category="communication", severity="major")
    add_lesson(
        held, category="communication", severity="critical", text="No repeater coverage in the bowl"
    )
    add_lesson(held, category="staffing", severity="minor", text="Second medic arrived late")
    summary = held.ok("debrief", "lesson-summary", "--debrief", "DB-01")
    assert summary == {
        "debrief_code": "DB-01",
        "total": 3,
        "by_category": {
            "communication": 2,
            "equipment": 0,
            "medical": 0,
            "terrain": 0,
            "staffing": 1,
            "procedure": 0,
            "other": 0,
        },
        "by_severity": {"info": 0, "minor": 1, "major": 1, "critical": 1},
        "critical_lessons": 1,
    }
    overall = held.ok("debrief", "lesson-summary")
    assert overall["debrief_code"] is None
    assert overall["total"] == 3
