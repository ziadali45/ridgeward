"""Debrief scheduling rules, attendance, and the close gate."""

from __future__ import annotations

import json

from conftest import Cli, answer, flags
from debrief_support import (
    add_lesson,
    seat,
    seed_cancelled_incident,
    seed_debrief,
    seed_held_debrief,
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
    future = resolved.error(
        "debrief", "hold", "DB-01", "--held-at", "2999-01-12T10:05", exit_code=2
    )
    assert future == "date_in_future"
    held = resolved.ok("debrief", "hold", "DB-01", "--held-at", "2026-01-12T10:05")
    assert held["status"] == "held"
    assert held["held_at"] == "2026-01-12T10:05:00"
    assert resolved.error("debrief", "hold", "DB-01") == "invalid_state_transition"
    assert resolved.error("debrief", "show", "DB-99") == "debrief_not_found"


def test_attendees_seat_mark_and_duplicate(resolved: Cli) -> None:
    seed_debrief(resolved)
    seated = seat(resolved, "M-MED", "medic")
    assert seated == {
        "id": 1,
        "debrief_code": "DB-01",
        "member_code": "M-MED",
        "member_name": "Member M-MED",
        "role": "medic",
        "attended": False,
    }
    duplicate = resolved.error(
        "debrief",
        "attendee-add",
        *flags(debrief="DB-01", member="M-MED", role="observer"),
    )
    assert duplicate == "duplicate_attendee"
    marked = resolved.ok(
        "debrief", "attendee-mark", "--debrief", "DB-01", "--member", "M-MED", "--attended"
    )
    assert marked["attended"] is True
    unmarked = resolved.ok(
        "debrief", "attendee-mark", "--debrief", "DB-01", "--member", "M-MED", "--no-attended"
    )
    assert unmarked["attended"] is False
    stranger = resolved.error(
        "debrief", "attendee-mark", "--debrief", "DB-01", "--member", "M-DISP", "--attended"
    )
    assert stranger == "attendee_not_found"
    listed = resolved.ok("debrief", "attendee-list", "--debrief", "DB-01")
    assert [(row["member_code"], row["role"]) for row in listed] == [("M-MED", "medic")]


def test_attendees_refused_after_close(held: Cli) -> None:
    add_lesson(held)
    held.ok("debrief", "close", "DB-01")
    late_seat = held.error(
        "debrief",
        "attendee-add",
        *flags(debrief="DB-01", member="M-DISP", role="dispatcher"),
    )
    assert late_seat == "debrief_not_open_for_attendees"
    late_mark = held.error(
        "debrief", "attendee-mark", "--debrief", "DB-01", "--member", "M-FAC", "--no-attended"
    )
    assert late_mark == "debrief_not_open_for_attendees"


def test_close_gate_names_every_blocker(resolved: Cli) -> None:
    seed_debrief(resolved)
    seat(resolved, "M-LEAD", "lead", attended=True)
    resolved.ok("debrief", "hold", "DB-01", "--held-at", "2026-01-12T10:05")
    code, _, err = resolved.json("debrief", "close", "DB-01")
    assert code == 1
    payload = json.loads(err)
    assert payload["error"] == "debrief_close_blocked"
    assert payload["message"] == (
        "debrief DB-01 cannot close: summary is blank; "
        "quorum not met: 1 attended, need at least 2; "
        "facilitator M-FAC not marked attended; "
        "no lessons recorded and no no-lessons statement given"
    )
    shown = resolved.ok("debrief", "show", "DB-01")
    assert shown["status"] == "held"
    assert shown["closed_at"] is None


def test_close_with_no_lessons_statement(resolved: Cli) -> None:
    seed_held_debrief(resolved, summary="")
    blocked = resolved.error("debrief", "close", "DB-01", "--summary", "Clean response")
    assert blocked == "debrief_close_blocked"
    closed = resolved.ok(
        "debrief",
        "close",
        "DB-01",
        *flags(
            summary="Clean response, nothing to change",
            no_lessons="The crew identified no lessons",
        ),
    )
    assert closed["status"] == "closed"
    assert closed["summary"] == "Clean response, nothing to change"
    assert closed["no_lessons_statement"] == "The crew identified no lessons"
    assert closed["lesson_count"] == 0
    assert closed["attended_count"] == 2
    assert resolved.error("debrief", "close", "DB-01") == "invalid_state_transition"


def test_close_from_scheduled_refused(resolved: Cli) -> None:
    seed_debrief(resolved)
    assert resolved.error("debrief", "close", "DB-01") == "invalid_state_transition"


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


def test_show_composes_attendees_lessons_actions(held: Cli) -> None:
    add_lesson(held)
    shown = held.ok("debrief", "show", "DB-01")
    assert shown["attendee_count"] == 2
    assert shown["attended_count"] == 2
    assert shown["lesson_count"] == 1
    assert [row["member_code"] for row in shown["attendees"]] == ["M-FAC", "M-LEAD"]
    assert shown["lessons"][0]["category"] == "communication"
    assert shown["actions"] == []
    code, out, _ = held.run("debrief", "show", "DB-01")
    assert code == 0
    assert "DB-01" in out
    assert "communication" in out


def test_debrief_mutations_are_audited(held: Cli) -> None:
    entries = held.ok("audit", "list", "--entity", "debrief")
    actions = [(entry["action"], entry["actor"]) for entry in entries]
    assert actions[:4] == [
        ("mark_attendance", "dispatch"),
        ("mark_attendance", "dispatch"),
        ("hold", "dispatch"),
        ("add_attendee", "dispatch"),
    ]
    assert actions[-1] == ("create", "dispatch")
    assert entries[-1]["detail"] == {
        "code": "DB-01",
        "incident": "INC-01",
        "facilitator": "M-FAC",
    }
