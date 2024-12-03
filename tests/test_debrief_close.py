"""Debrief attendees, close gates, composition, and audit."""

import json

from conftest import Cli, flags
from debrief_support import (
    add_lesson,
    seat,
    seed_debrief,
    seed_held_debrief,
)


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
