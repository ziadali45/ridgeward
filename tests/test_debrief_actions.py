"""Debrief actions: evidence, ageing, and owner workload."""

from conftest import Cli, answer, flags
from debrief_support import (
    add_action,
    add_lesson,
    seed_debrief,
    seed_held_debrief,
    seed_resolved_incident,
)


def test_action_exact_record_and_lesson_link(held: Cli) -> None:
    lesson = add_lesson(held)
    action = add_action(held, priority="high", lesson_id=str(lesson["id"]))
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


def test_action_creation_rules(resolved: Cli) -> None:
    seed_debrief(resolved)
    early = resolved.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Too soon", owner="M-OWN", due_on="2026-02-01"),
    )
    assert early == "action_requires_held_debrief"
    resolved.ok("debrief", "hold", "DB-01", "--held-at", "2026-01-12T10:05")
    resolved.ok(
        "member",
        "add",
        "M-OLD",
        *flags(name="Retired Patroller", role="patroller", status="leave"),
    )
    inactive_owner = resolved.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Owned by nobody", owner="M-OLD", due_on="2026-02-01"),
    )
    assert inactive_owner == "member_not_active"
    missing_lesson = resolved.error(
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
    add_action(resolved)
    duplicate = resolved.error(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Again", owner="M-MED", due_on="2026-02-02"),
    )
    assert duplicate == "duplicate_action_code"


def test_action_lesson_must_belong_to_debrief(resolved: Cli) -> None:
    seed_resolved_incident(resolved, "INC-02", severity="minor", day="11")
    seed_held_debrief(resolved)
    seed_held_debrief(resolved, "DB-02", incident="INC-02", facilitator="M-MED")
    foreign = add_lesson(resolved, debrief="DB-02", recorded_by="M-MED")
    code = resolved.error(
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


def test_action_done_requires_evidence(held: Cli) -> None:
    add_action(held)
    started = held.ok("debrief", "action-advance", "ACT-01", "in_progress")
    assert started["status"] == "in_progress"
    refused = held.validation_error("debrief", "action-advance", "ACT-01", "done")
    assert refused == "evidence_required"
    done = held.ok(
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
    terminal = held.error("debrief", "action-advance", "ACT-01", "open")
    assert terminal == "invalid_state_transition"


def test_action_dropped_requires_reason(held: Cli) -> None:
    add_action(held)
    refused = held.validation_error("debrief", "action-advance", "ACT-01", "dropped")
    assert refused == "drop_reason_required"
    dropped = held.ok(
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


def test_action_list_filters(held: Cli) -> None:
    add_action(held, "ACT-01", owner="M-OWN", due_on="2026-01-20", priority="low")
    add_action(
        held,
        "ACT-02",
        owner="M-MED",
        due_on="2026-01-20",
        priority="critical",
        title="Restock splints",
    )
    add_action(
        held,
        "ACT-03",
        owner="M-OWN",
        due_on="2026-03-01",
        priority="high",
        title="Rewrite the radio SOP",
    )
    held.ok("debrief", "action-advance", "ACT-03", "in_progress")
    listed = held.ok("debrief", "action-list", "--as-of", "2026-01-15")
    assert [row["code"] for row in listed] == ["ACT-02", "ACT-01", "ACT-03"]
    by_owner = held.ok("debrief", "action-list", "--owner", "M-OWN")
    assert [row["code"] for row in by_owner] == ["ACT-01", "ACT-03"]
    in_progress = held.ok("debrief", "action-list", "--status", "in_progress")
    assert [row["code"] for row in in_progress] == ["ACT-03"]
    critical = held.ok("debrief", "action-list", "--priority", "critical")
    assert [row["code"] for row in critical] == ["ACT-02"]


def test_overdue_actions_and_aging_buckets(held: Cli) -> None:
    add_action(held, "ACT-01", due_on="2026-01-28", title="Three days late")
    add_action(held, "ACT-02", due_on="2026-01-10", title="Three weeks late")
    add_action(held, "ACT-03", due_on="2025-12-01", title="Two months late")
    add_action(held, "ACT-04", due_on="2026-02-15", title="Not yet due")
    add_action(held, "ACT-05", due_on="2026-01-05", title="Done late is not overdue")
    held.ok(
        "debrief",
        "action-advance",
        "ACT-05",
        "done",
        *flags(evidence="Finished", completed_on="2026-01-20"),
    )
    report = answer(held, 1, "debrief", "action-overdue", "--as-of", "2026-01-31")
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
        held, 1, "debrief", "action-list", "--overdue-only", "--as-of", "2026-01-31"
    )
    assert [row["code"] for row in overdue_only] == ["ACT-03", "ACT-02", "ACT-01"]
    clean = answer(held, 0, "debrief", "action-overdue", "--as-of", "2025-11-30")
    assert clean["overdue_count"] == 0
    assert clean["aging"] == {"0-7": 0, "8-30": 0, "31+": 0}


def test_owner_workload_report(held: Cli) -> None:
    add_action(held, "ACT-01", owner="M-OWN", due_on="2026-01-20")
    add_action(held, "ACT-02", owner="M-OWN", due_on="2026-03-01", title="Later work")
    add_action(held, "ACT-03", owner="M-MED", due_on="2026-01-25", title="Medic work")
    add_action(held, "ACT-04", owner="M-MED", due_on="2026-01-26", title="Finished work")
    held.ok("debrief", "action-advance", "ACT-02", "in_progress")
    held.ok(
        "debrief",
        "action-advance",
        "ACT-04",
        "done",
        *flags(evidence="Done", completed_on="2026-01-27"),
    )
    workload = held.ok("debrief", "owner-workload", "--as-of", "2026-01-31")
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


def test_action_after_debrief_close(held: Cli) -> None:
    add_lesson(held)
    held.ok("debrief", "close", "DB-01")
    late = add_action(held, title="Raised after closing")
    assert late["status"] == "open"
    shown = held.ok("debrief", "show", "DB-01")
    assert shown["action_count"] == 1
    assert shown["open_action_count"] == 1
    assert [row["code"] for row in shown["actions"]] == ["ACT-01"]
