"""Progress reviews, stale actions, and debrief programme reports."""

from __future__ import annotations

from conftest import Cli, answer, flags
from debrief_support import (
    add_action,
    add_lesson,
    seed_held_debrief,
    seed_resolved_incident,
)
from debrief_support import seed_debrief as schedule_debrief


def _review(
    cli: Cli,
    *,
    action: str = "ACT-01",
    reviewer: str = "M-FAC",
    verdict: str = "on_track",
    reviewed_at: str = "2026-01-20T10:00",
    note: str | None = None,
) -> object:
    return cli.ok(
        "debrief",
        "review-add",
        *flags(
            action=action,
            reviewer=reviewer,
            verdict=verdict,
            reviewed_at=reviewed_at,
            note=note,
        ),
    )


def test_review_exact_record_and_history(held: Cli) -> None:
    add_action(held)
    first = _review(held, verdict="at_risk", note="Waiting on the vendor")
    assert first == {
        "id": 1,
        "action_code": "ACT-01",
        "reviewer_code": "M-FAC",
        "reviewed_at": "2026-01-20T10:00:00",
        "verdict": "at_risk",
        "note": "Waiting on the vendor",
    }
    _review(
        held,
        reviewer="M-LEAD",
        verdict="on_track",
        reviewed_at="2026-01-27T10:00",
        note="Vendor shipped",
    )
    history = held.ok("debrief", "review-list", "--action", "ACT-01")
    assert [(row["reviewer_code"], row["verdict"]) for row in history] == [
        ("M-FAC", "at_risk"),
        ("M-LEAD", "on_track"),
    ]
    listed = held.ok("debrief", "action-list", "--debrief", "DB-01")
    assert listed[0]["latest_verdict"] == "on_track"
    assert listed[0]["last_reviewed_at"] == "2026-01-27T10:00:00"
    assert listed[0]["review_count"] == 2
    assert listed[0]["blocked"] is False


def test_reviewer_must_not_be_owner(held: Cli) -> None:
    add_action(held, owner="M-OWN")
    code = held.error(
        "debrief",
        "review-add",
        *flags(action="ACT-01", reviewer="M-OWN", verdict="on_track"),
    )
    assert code == "reviewer_is_owner"
    assert held.ok("debrief", "review-list", "--action", "ACT-01") == []


def test_review_of_terminal_action_refused(held: Cli) -> None:
    add_action(held)
    held.ok(
        "debrief",
        "action-advance",
        "ACT-01",
        "done",
        *flags(evidence="Installed", completed_on="2026-01-28"),
    )
    code = held.error(
        "debrief",
        "review-add",
        *flags(action="ACT-01", reviewer="M-FAC", verdict="on_track"),
    )
    assert code == "action_terminal"
    missing = held.error("debrief", "review-list", "--action", "ACT-99")
    assert missing == "action_not_found"
    future = held.error(
        "debrief",
        "review-add",
        *flags(
            action="ACT-01",
            reviewer="M-FAC",
            verdict="blocked",
            reviewed_at="2999-01-20T10:00",
        ),
        exit_code=2,
    )
    assert future == "date_in_future"


def test_blocked_verdict_flags_at_risk(held: Cli) -> None:
    add_action(held, "ACT-01", due_on="2026-03-01", title="Blocked but not overdue")
    add_action(held, "ACT-02", due_on="2026-03-01", title="Healthy action")
    _review(held, verdict="blocked", note="Permit refused")
    _review(held, action="ACT-02", verdict="on_track")
    report = answer(held, 1, "debrief", "action-overdue", "--as-of", "2026-01-31")
    assert report["overdue_count"] == 0
    assert report["at_risk_count"] == 1
    assert [row["code"] for row in report["at_risk"]] == ["ACT-01"]
    assert report["at_risk"][0]["blocked"] is True
    assert report["at_risk"][0]["latest_verdict"] == "blocked"
    _review(
        held, verdict="on_track", reviewed_at="2026-01-30T10:00", note="Permit granted on appeal"
    )
    cleared = answer(held, 0, "debrief", "action-overdue", "--as-of", "2026-01-31")
    assert cleared["at_risk_count"] == 0
    assert cleared["at_risk"] == []


def test_stale_actions_report(held: Cli) -> None:
    add_action(held, "ACT-01", due_on="2026-02-03", title="Due soon, silent")
    add_action(held, "ACT-02", due_on="2026-02-03", title="Due soon, reviewed")
    add_action(held, "ACT-03", due_on="2026-03-15", title="Silent but not due")
    add_action(held, "ACT-04", due_on="2026-01-20", title="Overdue and silent")
    _review(held, action="ACT-01", reviewed_at="2026-01-10T10:00")
    _review(held, action="ACT-02", reviewed_at="2026-01-29T10:00")
    _review(held, action="ACT-03", reviewed_at="2026-01-05T10:00")
    _review(held, action="ACT-04", reviewed_at="2026-01-12T10:00")
    stale = answer(held, 1, "debrief", "stale", "--as-of", "2026-01-31")
    assert [(row["code"], row["days_since_review"]) for row in stale] == [
        ("ACT-04", 19),
        ("ACT-01", 21),
    ]
    assert stale[0]["overdue"] is True
    assert stale[1]["due_in_days"] == 3
    fresh = answer(held, 0, "debrief", "stale", "--as-of", "2026-01-15")
    assert fresh == []


def test_summary_report_exact(resolved: Cli) -> None:
    seed_resolved_incident(resolved, "INC-02", severity="minor", day="11")
    seed_held_debrief(resolved)
    schedule_debrief(
        resolved, "DB-02", incident="INC-02", facilitator="M-MED", scheduled_at="2026-01-14T10:00"
    )
    add_lesson(resolved, category="communication", severity="major")
    add_lesson(resolved, category="medical", severity="critical", text="Oxygen bottle was empty")
    add_action(resolved, "ACT-01", due_on="2026-01-20")
    add_action(resolved, "ACT-02", due_on="2026-03-01", title="Later")
    _review(resolved, action="ACT-02", verdict="blocked", reviewed_at="2026-01-25T10:00")
    resolved.ok("debrief", "close", "DB-01")
    summary = resolved.ok("debrief", "summary", "--as-of", "2026-01-31")
    assert summary == {
        "as_of": "2026-01-31",
        "debriefs_total": 2,
        "debriefs_by_status": {
            "scheduled": 1,
            "held": 0,
            "closed": 1,
            "cancelled": 0,
        },
        "scheduled_overdue": 1,
        "attendees_seated": 2,
        "attendees_present": 2,
        "lessons_total": 2,
        "lessons_by_category": {
            "communication": 1,
            "equipment": 0,
            "medical": 1,
            "terrain": 0,
            "staffing": 0,
            "procedure": 0,
            "other": 0,
        },
        "lessons_by_severity": {"info": 0, "minor": 0, "major": 1, "critical": 1},
        "actions_total": 2,
        "actions_by_status": {"open": 2, "in_progress": 0, "done": 0, "dropped": 0},
        "overdue_actions": 1,
        "at_risk_actions": 1,
        "action_aging": {"0-7": 0, "8-30": 1, "31+": 0},
    }


def test_coverage_report_and_exit_code(people: Cli) -> None:
    seed_resolved_incident(people, "INC-01", day="10")
    seed_resolved_incident(people, "INC-02", severity="minor", day="11")
    seed_resolved_incident(people, "INC-03", severity="moderate", day="12")
    seed_held_debrief(people, "DB-01", incident="INC-01")
    add_lesson(people, debrief="DB-01")
    people.ok("debrief", "close", "DB-01")
    schedule_debrief(people, "DB-02", incident="INC-02", facilitator="M-MED")
    report = answer(
        people,
        1,
        "debrief",
        "coverage",
        "--from-on",
        "2026-01-01",
        "--to-on",
        "2026-01-31",
    )
    assert report["resolved_incidents"] == 3
    assert report["covered"] == 1
    assert report["missing_count"] == 2
    assert report["coverage_percent"] == 33.3
    assert report["missing"] == [
        {
            "incident_code": "INC-02",
            "incident_severity": "minor",
            "resolved_at": "2026-01-11T11:00:00",
            "debrief_code": "DB-02",
            "debrief_status": "scheduled",
        },
        {
            "incident_code": "INC-03",
            "incident_severity": "moderate",
            "resolved_at": "2026-01-12T11:00:00",
            "debrief_code": None,
            "debrief_status": None,
        },
    ]
    narrow = answer(
        people,
        0,
        "debrief",
        "coverage",
        "--from-on",
        "2026-01-10",
        "--to-on",
        "2026-01-10",
    )
    assert narrow["coverage_percent"] == 100.0
    assert narrow["missing"] == []
    empty = answer(
        people,
        0,
        "debrief",
        "coverage",
        "--from-on",
        "2025-01-01",
        "--to-on",
        "2025-01-31",
    )
    assert empty["resolved_incidents"] == 0
    assert empty["coverage_percent"] == 100.0
    backwards = people.error(
        "debrief",
        "coverage",
        "--from-on",
        "2026-02-01",
        "--to-on",
        "2026-01-01",
        exit_code=2,
    )
    assert backwards == "invalid_window"


def test_facilitator_load_report(people: Cli) -> None:
    seed_resolved_incident(people, "INC-01", day="10")
    seed_resolved_incident(people, "INC-02", severity="minor", day="11")
    seed_resolved_incident(people, "INC-03", severity="moderate", day="12")
    seed_held_debrief(people, "DB-01", incident="INC-01", facilitator="M-FAC")
    schedule_debrief(people, "DB-02", incident="INC-02", facilitator="M-FAC")
    schedule_debrief(people, "DB-03", incident="INC-03", facilitator="M-MED")
    people.ok("debrief", "cancel", "DB-03", "--reason", "Reassigning")
    load = people.ok("debrief", "facilitator-load")
    assert load == [
        {
            "facilitator_code": "M-FAC",
            "facilitator_name": "Member M-FAC",
            "scheduled_count": 1,
            "held_count": 1,
            "closed_count": 0,
            "cancelled_count": 0,
            "incidents_reviewed": 2,
            "open_count": 2,
            "total_count": 2,
        },
        {
            "facilitator_code": "M-MED",
            "facilitator_name": "Member M-MED",
            "scheduled_count": 0,
            "held_count": 0,
            "closed_count": 0,
            "cancelled_count": 1,
            "incidents_reviewed": 1,
            "open_count": 0,
            "total_count": 1,
        },
    ]


def test_reports_text_output(held: Cli) -> None:
    add_action(held, due_on="2026-01-20")
    code, out, _ = held.run("debrief", "action-overdue", "--as-of", "2026-01-31")
    assert code == 1
    assert "ACT-01" in out
    assert "overdue_count" in out
    code, out, _ = held.run("debrief", "summary", "--as-of", "2026-01-31")
    assert code == 0
    assert "debriefs_total" in out
    code, out, err = held.run(
        "debrief", "coverage", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    assert code == 1
    assert "INC-01" in out
    assert err == ""
