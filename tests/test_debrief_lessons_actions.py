"""Lessons while held, follow-up actions, overdue aging, workload."""

from __future__ import annotations

from conftest import Cli, answer, flags
from debrief_support import (
    add_action,
    add_lesson,
    seed_debrief,
    seed_held_debrief,
    seed_people,
    seed_resolved_incident,
)


def test_lesson_exact_record(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    lesson = add_lesson(
        cli, category="terrain", severity="critical", text="Cornice was undercut above the traverse"
    )
    assert lesson["id"] == 1
    assert lesson["debrief_code"] == "DB-01"
    assert lesson["incident_code"] == "INC-01"
    assert lesson["incident_severity"] == "serious"
    assert lesson["category"] == "terrain"
    assert lesson["severity"] == "critical"
    assert lesson["text"] == "Cornice was undercut above the traverse"
    assert lesson["recorded_by_code"] == "M-FAC"


def test_lessons_only_while_held(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_debrief(cli)
    early = cli.error(
        "debrief",
        "lesson-add",
        *flags(
            debrief="DB-01",
            category="medical",
            severity="minor",
            text="Splint took two attempts",
            recorded_by="M-MED",
        ),
    )
    assert early == "lessons_require_held_debrief"
    cli.ok("debrief", "cancel", "DB-01", "--reason", "Crew unavailable")
    cancelled = cli.error(
        "debrief",
        "lesson-add",
        *flags(
            debrief="DB-01",
            category="medical",
            severity="minor",
            text="Splint took two attempts",
            recorded_by="M-MED",
        ),
    )
    assert cancelled == "lessons_require_held_debrief"
    assert cli.ok("debrief", "lesson-list") == []


def test_lesson_after_close_refused(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_lesson(cli)
    cli.ok("debrief", "close", "DB-01")
    late = cli.error(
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
    assert len(cli.ok("debrief", "lesson-list", "--debrief", "DB-01")) == 1


def test_lesson_filters_and_search(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_resolved_incident(cli, "INC-02", severity="minor", day="11")
    seed_held_debrief(cli)
    seed_held_debrief(cli, "DB-02", incident="INC-02", facilitator="M-MED")
    add_lesson(cli, category="communication", severity="major", text="Radio channel was congested")
    add_lesson(
        cli,
        category="equipment",
        severity="minor",
        text="Toboggan brake iced over",
        recorded_by="M-LEAD",
    )
    add_lesson(
        cli,
        debrief="DB-02",
        category="communication",
        severity="info",
        text="Dispatch log was complete",
        recorded_by="M-MED",
    )
    comms = cli.ok("debrief", "lesson-list", "--category", "communication")
    assert [row["text"] for row in comms] == [
        "Radio channel was congested",
        "Dispatch log was complete",
    ]
    serious = cli.ok("debrief", "lesson-list", "--incident-severity", "serious")
    assert [row["category"] for row in serious] == ["communication", "equipment"]
    minor = cli.ok("debrief", "lesson-list", "--severity", "minor")
    assert [row["incident_code"] for row in minor] == ["INC-01"]
    found = cli.ok("debrief", "lesson-list", "--search", "toboggan")
    assert [row["id"] for row in found] == [2]
    escaped = cli.ok("debrief", "lesson-list", "--search", "%")
    assert escaped == []


def test_lesson_summary_counts(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_lesson(cli, category="communication", severity="major")
    add_lesson(
        cli, category="communication", severity="critical", text="No repeater coverage in the bowl"
    )
    add_lesson(cli, category="staffing", severity="minor", text="Second medic arrived late")
    summary = cli.ok("debrief", "lesson-summary", "--debrief", "DB-01")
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
    overall = cli.ok("debrief", "lesson-summary")
    assert overall["debrief_code"] is None
    assert overall["total"] == 3


def test_action_exact_record_and_lesson_link(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    lesson = add_lesson(cli)
    action = add_action(cli, priority="high", lesson_id=str(lesson["id"]))
    assert action["code"] == "ACT-01"
    assert action["debrief_code"] == "DB-01"
    assert action["incident_code"] == "INC-01"
    assert action["lesson_id"] == 1
    assert action["owner_code"] == "M-OWN"
    assert action["due_on"] == "2026-02-01"
    assert action["priority"] == "high"
    assert action["status"] == "open"
    assert action["completed_on"] is None
    assert action["evidence"] == ""
    assert action["latest_verdict"] is None
    assert action["review_count"] == 0
    assert action["blocked"] is False


def test_action_creation_rules(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_debrief(cli)
    early = cli.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Too soon", owner="M-OWN", due_on="2026-02-01"),
    )
    assert early == "action_requires_held_debrief"
    cli.ok("debrief", "hold", "DB-01", "--held-at", "2026-01-12T10:05")
    cli.ok(
        "member",
        "add",
        "M-OLD",
        *flags(name="Retired Patroller", role="patroller", status="leave"),
    )
    inactive_owner = cli.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Owned by nobody", owner="M-OLD", due_on="2026-02-01"),
    )
    assert inactive_owner == "member_not_active"
    missing_lesson = cli.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(
            debrief="DB-01",
            title="Ghost lesson",
            owner="M-OWN",
            due_on="2026-02-01",
            lesson_id="99",
        ),
    )
    assert missing_lesson == "lesson_not_found"
    add_action(cli)
    duplicate = cli.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Again", owner="M-MED", due_on="2026-02-02"),
    )
    assert duplicate == "duplicate_action_code"


def test_action_lesson_must_belong_to_debrief(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_resolved_incident(cli, "INC-02", severity="minor", day="11")
    seed_held_debrief(cli)
    seed_held_debrief(cli, "DB-02", incident="INC-02", facilitator="M-MED")
    foreign = add_lesson(cli, debrief="DB-02", recorded_by="M-MED")
    code = cli.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(
            debrief="DB-01",
            title="Wrong lesson",
            owner="M-OWN",
            due_on="2026-02-01",
            lesson_id=str(foreign["id"]),
        ),
    )
    assert code == "lesson_not_in_debrief"


def test_action_done_requires_evidence(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_action(cli)
    started = cli.ok("debrief", "action-advance", "ACT-01", "in_progress")
    assert started["status"] == "in_progress"
    refused = cli.error("debrief", "action-advance", "ACT-01", "done", exit_code=2)
    assert refused == "evidence_required"
    done = cli.ok(
        "debrief",
        "action-advance",
        "ACT-01",
        "done",
        *flags(evidence="Repeater installed, photo filed", completed_on="2026-01-28"),
    )
    assert done["status"] == "done"
    assert done["completed_on"] == "2026-01-28"
    assert done["evidence"] == "Repeater installed, photo filed"
    assert done["overdue"] is False
    terminal = cli.error("debrief", "action-advance", "ACT-01", "open")
    assert terminal == "invalid_state_transition"


def test_action_dropped_requires_reason(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_action(cli)
    refused = cli.error("debrief", "action-advance", "ACT-01", "dropped", exit_code=2)
    assert refused == "drop_reason_required"
    dropped = cli.ok(
        "debrief",
        "action-advance",
        "ACT-01",
        "dropped",
        "--reason",
        "Superseded by the radio replacement programme",
    )
    assert dropped["status"] == "dropped"
    assert dropped["drop_reason"] == "Superseded by the radio replacement programme"
    assert dropped["completed_on"] is None


def test_action_list_filters(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_action(cli, "ACT-01", owner="M-OWN", due_on="2026-01-20", priority="low")
    add_action(
        cli,
        "ACT-02",
        owner="M-MED",
        due_on="2026-01-20",
        priority="critical",
        title="Restock splints",
    )
    add_action(
        cli,
        "ACT-03",
        owner="M-OWN",
        due_on="2026-03-01",
        priority="high",
        title="Rewrite the radio SOP",
    )
    cli.ok("debrief", "action-advance", "ACT-03", "in_progress")
    listed = cli.ok("debrief", "action-list", "--as-of", "2026-01-15")
    assert [row["code"] for row in listed] == ["ACT-02", "ACT-01", "ACT-03"]
    by_owner = cli.ok("debrief", "action-list", "--owner", "M-OWN")
    assert [row["code"] for row in by_owner] == ["ACT-01", "ACT-03"]
    in_progress = cli.ok("debrief", "action-list", "--status", "in_progress")
    assert [row["code"] for row in in_progress] == ["ACT-03"]
    critical = cli.ok("debrief", "action-list", "--priority", "critical")
    assert [row["code"] for row in critical] == ["ACT-02"]


def test_overdue_actions_and_aging_buckets(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_action(cli, "ACT-01", due_on="2026-01-28", title="Three days late")
    add_action(cli, "ACT-02", due_on="2026-01-10", title="Three weeks late")
    add_action(cli, "ACT-03", due_on="2025-12-01", title="Two months late")
    add_action(cli, "ACT-04", due_on="2026-02-15", title="Not yet due")
    add_action(cli, "ACT-05", due_on="2026-01-05", title="Done late is not overdue")
    cli.ok(
        "debrief",
        "action-advance",
        "ACT-05",
        "done",
        *flags(evidence="Finished", completed_on="2026-01-20"),
    )
    report = answer(cli, 1, "debrief", "action-overdue", "--as-of", "2026-01-31")
    assert report["as_of"] == "2026-01-31"
    assert report["overdue_count"] == 3
    assert report["at_risk_count"] == 0
    assert report["aging"] == {"0-7": 1, "8-30": 1, "31+": 1}
    assert [(row["code"], row["days_overdue"]) for row in report["overdue"]] == [
        ("ACT-03", 61),
        ("ACT-02", 21),
        ("ACT-01", 3),
    ]
    overdue_only = answer(
        cli, 1, "debrief", "action-list", "--overdue-only", "--as-of", "2026-01-31"
    )
    assert [row["code"] for row in overdue_only] == ["ACT-03", "ACT-02", "ACT-01"]
    clean = answer(cli, 0, "debrief", "action-overdue", "--as-of", "2025-11-30")
    assert clean["overdue_count"] == 0
    assert clean["aging"] == {"0-7": 0, "8-30": 0, "31+": 0}


def test_owner_workload_report(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_action(cli, "ACT-01", owner="M-OWN", due_on="2026-01-20")
    add_action(cli, "ACT-02", owner="M-OWN", due_on="2026-03-01", title="Later work")
    add_action(cli, "ACT-03", owner="M-MED", due_on="2026-01-25", title="Medic work")
    add_action(cli, "ACT-04", owner="M-MED", due_on="2026-01-26", title="Finished work")
    cli.ok("debrief", "action-advance", "ACT-02", "in_progress")
    cli.ok(
        "debrief",
        "action-advance",
        "ACT-04",
        "done",
        *flags(evidence="Done", completed_on="2026-01-27"),
    )
    workload = cli.ok("debrief", "owner-workload", "--as-of", "2026-01-31")
    assert workload == [
        {
            "owner_code": "M-OWN",
            "owner_name": "Member M-OWN",
            "open_count": 1,
            "in_progress_count": 1,
            "overdue_count": 1,
            "done_count": 0,
            "dropped_count": 0,
            "next_due_on": "2026-01-20",
            "active_count": 2,
        },
        {
            "owner_code": "M-MED",
            "owner_name": "Member M-MED",
            "open_count": 1,
            "in_progress_count": 0,
            "overdue_count": 1,
            "done_count": 1,
            "dropped_count": 0,
            "next_due_on": "2026-01-25",
            "active_count": 1,
        },
    ]


def test_action_after_debrief_close(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_lesson(cli)
    cli.ok("debrief", "close", "DB-01")
    late = add_action(cli, title="Raised after closing")
    assert late["status"] == "open"
    shown = cli.ok("debrief", "show", "DB-01")
    assert shown["action_count"] == 1
    assert shown["open_action_count"] == 1
    assert [row["code"] for row in shown["actions"]] == ["ACT-01"]
