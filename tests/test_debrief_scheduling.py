"""Debrief scheduling: facilitator rules, hold/cancel, and listing."""

from conftest import Cli, answer, flags
from debrief_support import (
    seed_cancelled_incident,
    seed_debrief,
    seed_resolved_incident,
)


def test_schedule_debrief_exact_record(resolved: Cli) -> None:
    created = seed_debrief(resolved)
    assert created == {
        "id": 1,
        "code": "DB-01",
        "incident_code": "INC-01",
        "incident_severity": "serious",
        "incident_status": "resolved",
        "facilitator_code": "M-FAC",
        "scheduled_at": "2026-01-12T10:00:00",
        "status": "scheduled",
        "summary": "",
        "no_lessons_statement": "",
        "held_at": None,
        "closed_at": None,
        "cancelled_at": None,
        "cancel_reason": "",
        "attendee_count": 0,
        "attended_count": 0,
        "lesson_count": 0,
        "action_count": 0,
        "open_action_count": 0,
    }


def test_debrief_of_cancelled_incident(people: Cli) -> None:
    seed_cancelled_incident(people)
    created = seed_debrief(people, "DB-09", incident="INC-09")
    assert created["incident_status"] == "cancelled"
    assert created["status"] == "scheduled"


def test_open_incident_cannot_be_debriefed(people: Cli) -> None:
    people.ok(
        "incident",
        "report",
        "INC-02",
        *flags(title="Still working", severity="moderate", zone="T-01", lead="M-LEAD"),
    )
    code = people.error(
        "debrief",
        "add",
        "DB-02",
        *flags(incident="INC-02", facilitator="M-FAC", scheduled_at="2026-01-12T10:00"),
    )
    assert code == "incident_not_debriefable"
    assert people.ok("debrief", "list") == []


def test_facilitator_must_not_be_incident_lead(resolved: Cli) -> None:
    code = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-LEAD", scheduled_at="2026-01-12T10:00"),
    )
    assert code == "facilitator_is_incident_lead"


def test_facilitator_must_be_active_and_exist(resolved: Cli) -> None:
    resolved.ok(
        "member",
        "add",
        "M-OLD",
        *flags(name="Retired Patroller", role="patroller", status="inactive"),
    )
    inactive = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-OLD", scheduled_at="2026-01-12T10:00"),
    )
    assert inactive == "member_not_active"
    missing = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-NOPE", scheduled_at="2026-01-12T10:00"),
    )
    assert missing == "member_not_found"
    no_incident = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-99", facilitator="M-FAC", scheduled_at="2026-01-12T10:00"),
    )
    assert no_incident == "incident_not_found"


def test_one_live_debrief_per_incident(resolved: Cli) -> None:
    seed_debrief(resolved)
    duplicate_code = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-MED", scheduled_at="2026-01-13T10:00"),
    )
    assert duplicate_code == "duplicate_debrief_code"
    second = resolved.error(
        "debrief",
        "add",
        "DB-02",
        *flags(incident="INC-01", facilitator="M-MED", scheduled_at="2026-01-13T10:00"),
    )
    assert second == "duplicate_debrief_for_incident"
    resolved.ok("debrief", "cancel", "DB-01", "--reason", "Facilitator ill")
    replacement = seed_debrief(resolved, "DB-02", facilitator="M-MED")
    assert replacement["facilitator_code"] == "M-MED"
    assert replacement["status"] == "scheduled"


def test_cancel_only_from_scheduled(held: Cli) -> None:
    assert held.error("debrief", "cancel", "DB-01", "--reason", "Too late") == (
        "invalid_state_transition"
    )
    shown = held.ok("debrief", "show", "DB-01")
    assert shown["status"] == "held"
    assert shown["cancel_reason"] == ""


def test_hold_requires_scheduled_and_past_time(resolved: Cli) -> None:
    seed_debrief(resolved)
    future = resolved.validation_error("debrief", "hold", "DB-01", "--held-at", "2999-01-12T10:05")
    assert future == "date_in_future"
    held = resolved.ok("debrief", "hold", "DB-01", "--held-at", "2026-01-12T10:05")
    assert held["status"] == "held"
    assert held["held_at"] == "2026-01-12T10:05:00"
    assert resolved.error("debrief", "hold", "DB-01") == "invalid_state_transition"
    assert resolved.error("debrief", "show", "DB-99") == "debrief_not_found"


def test_list_filters_and_overdue(resolved: Cli) -> None:
    seed_resolved_incident(resolved, "INC-02", severity="minor", day="11")
    seed_debrief(resolved, "DB-01", scheduled_at="2026-01-12T10:00")
    seed_debrief(
        resolved, "DB-02", incident="INC-02", facilitator="M-MED", scheduled_at="2026-01-20T10:00"
    )
    overdue = answer(resolved, 1, "debrief", "list", "--overdue-only", "--as-of", "2026-01-15")
    assert [(row["code"], row["overdue"]) for row in overdue] == [("DB-01", True)]
    by_facilitator = resolved.ok(
        "debrief", "list", "--facilitator", "M-MED", "--as-of", "2026-01-15"
    )
    assert [row["code"] for row in by_facilitator] == ["DB-02"]
    assert by_facilitator[0]["overdue"] is False
    by_incident = resolved.ok("debrief", "list", "--incident", "INC-01")
    assert [row["code"] for row in by_incident] == ["DB-01"]
    scheduled = resolved.ok("debrief", "list", "--status", "scheduled")
    assert [row["code"] for row in scheduled] == ["DB-01", "DB-02"]
    assert resolved.ok("debrief", "list", "--status", "closed") == []
    on_the_day = answer(resolved, 0, "debrief", "list", "--overdue-only", "--as-of", "2026-01-12")
    assert on_the_day == []
