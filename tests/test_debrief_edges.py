"""Debrief edge cases: actor, validation, metrics, empty reports."""

from __future__ import annotations

import pytest

from conftest import Cli, answer, flags
from debrief_support import add_action, add_lesson, seat, seed_debrief
from ridgeward.cli import main


def test_mutations_require_actor_reads_do_not(resolved: Cli) -> None:
    refused = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-FAC", scheduled_at="2026-01-12T10:00"),
        actor=None,
        exit_code=2,
    )
    assert refused == "actor_required"
    code, payload, _ = resolved.json("debrief", "list", actor=None)
    assert code == 0
    assert payload == []


def test_invalid_inputs_exit_2(resolved: Cli) -> None:
    bad_code = resolved.error(
        "debrief",
        "add",
        "x",
        *flags(incident="INC-01", facilitator="M-FAC", scheduled_at="2026-01-12T10:00"),
        exit_code=2,
    )
    assert bad_code == "invalid_code"
    bad_time = resolved.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-FAC", scheduled_at="next Tuesday"),
        exit_code=2,
    )
    assert bad_time == "invalid_datetime"
    with pytest.raises(SystemExit) as excinfo:
        main(
            [
                "--db",
                str(resolved.db_path),
                "--actor",
                "dispatch",
                "debrief",
                "lesson-add",
                "--debrief",
                "DB-01",
                "--category",
                "weather",
                "--severity",
                "major",
                "--text",
                "Bad category",
                "--recorded-by",
                "M-FAC",
            ]
        )
    assert excinfo.value.code == 2


def test_completed_on_must_not_be_future(held: Cli) -> None:
    add_action(held)
    code = held.error(
        "debrief",
        "action-advance",
        "ACT-01",
        "done",
        *flags(evidence="Claimed", completed_on="2999-01-01"),
        exit_code=2,
    )
    assert code == "date_in_future"
    listed = held.ok("debrief", "action-list")
    assert listed[0]["status"] == "open"
    assert listed[0]["evidence"] == ""


def test_empty_programme_reports(cli: Cli) -> None:
    summary = cli.ok("debrief", "summary", "--as-of", "2026-01-31")
    assert summary["debriefs_total"] == 0
    assert summary["lessons_total"] == 0
    assert summary["actions_total"] == 0
    assert summary["overdue_actions"] == 0
    assert summary["scheduled_overdue"] == 0
    assert cli.ok("debrief", "facilitator-load") == []
    assert cli.ok("debrief", "owner-workload") == []
    assert answer(cli, 0, "debrief", "stale", "--as-of", "2026-01-31") == []
    lesson_summary = cli.ok("debrief", "lesson-summary")
    assert lesson_summary["total"] == 0
    assert lesson_summary["critical_lessons"] == 0


def test_metrics_count_debrief_tables(held: Cli) -> None:
    add_lesson(held)
    add_action(held)
    held.ok(
        "debrief",
        "review-add",
        *flags(action="ACT-01", reviewer="M-FAC", verdict="on_track"),
    )
    metrics = held.ok("metrics")
    counts = metrics["table_counts"]
    assert counts["debriefs"] == 1
    assert counts["debrief_attendees"] == 2
    assert counts["debrief_lessons"] == 1
    assert counts["debrief_actions"] == 1
    assert counts["debrief_action_reviews"] == 1
    health = held.ok("health")
    assert health["schema_version"] == 37
    assert health["status"] == "ok"


def test_agency_rep_attendee_and_lowercase_codes(resolved: Cli) -> None:
    created = seed_debrief(resolved, "db-01")
    assert created["code"] == "DB-01"
    seated = seat(resolved, "M-DISP", "agency_rep", attended=True)
    assert seated["role"] == "agency_rep"
    assert seated["attended"] is True
    shown = resolved.ok("debrief", "show", "db-01")
    assert shown["code"] == "DB-01"
    assert shown["attended_count"] == 1


def test_at_risk_review_and_text_list(held: Cli) -> None:
    add_lesson(held, category="procedure", severity="info", text="SOP was followed")
    add_action(held, "ACT-01", due_on="2026-02-10", title="Print the SOP cards")
    review_flags = flags(action="ACT-01", reviewer="M-DISP", verdict="at_risk")
    review = held.ok("debrief", "review-add", *review_flags, "--note", "Printer booked out")
    assert review["reviewer_code"] == "M-DISP"
    listed = held.ok("debrief", "action-list", "--as-of", "2026-01-31")
    assert (listed[0]["latest_verdict"], listed[0]["blocked"]) == ("at_risk", False)
    assert (listed[0]["overdue"], listed[0]["due_in_days"]) == (False, 10)
    code, out, _ = held.run("debrief", "list", "--status", "held")
    assert code == 0 and "DB-01" in out and "M-FAC" in out
    drop = ("debrief", "action-advance", "ACT-01", "dropped")
    dropped = held.ok(*drop, "--reason", "Cards are now printed centrally")
    assert dropped["drop_reason"] == "Cards are now printed centrally"
    workload = held.ok("debrief", "owner-workload", "--as-of", "2026-01-31")
    assert workload[0]["dropped_count"] == 1
    assert workload[0]["active_count"] == 0
    assert workload[0]["next_due_on"] is None
