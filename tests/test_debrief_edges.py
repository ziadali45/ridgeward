"""Debrief edge cases: actor, validation, metrics, empty reports."""

from __future__ import annotations

import pytest

from conftest import Cli, answer, flags
from debrief_support import (
    add_action,
    add_lesson,
    seat,
    seed_debrief,
    seed_held_debrief,
    seed_people,
    seed_resolved_incident,
)
from ridgeward.cli import main


def test_mutations_require_actor_reads_do_not(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    refused = cli.error(
        "debrief",
        "add",
        "DB-01",
        *flags(incident="INC-01", facilitator="M-FAC", scheduled_at="2026-01-12T10:00"),
        actor=None,
        exit_code=2,
    )
    assert refused == "actor_required"
    code, payload, _ = cli.json("debrief", "list", actor=None)
    assert code == 0
    assert payload == []


def test_invalid_inputs_exit_2(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    bad_code = cli.error(
        "debrief",
        "add",
        "x",
        *flags(incident="INC-01", facilitator="M-FAC", scheduled_at="2026-01-12T10:00"),
        exit_code=2,
    )
    assert bad_code == "invalid_code"
    bad_time = cli.error(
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
                str(cli.db_path),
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


def test_completed_on_must_not_be_future(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_action(cli)
    code = cli.error(
        "debrief",
        "action-advance",
        "ACT-01",
        "done",
        *flags(evidence="Claimed", completed_on="2999-01-01"),
        exit_code=2,
    )
    assert code == "date_in_future"
    listed = cli.ok("debrief", "action-list")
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


def test_metrics_count_debrief_tables(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    seed_held_debrief(cli)
    add_lesson(cli)
    add_action(cli)
    cli.ok(
        "debrief",
        "review-add",
        *flags(action="ACT-01", reviewer="M-FAC", verdict="on_track"),
    )
    metrics = cli.ok("metrics")
    counts = metrics["table_counts"]
    assert counts["debriefs"] == 1
    assert counts["debrief_attendees"] == 2
    assert counts["debrief_lessons"] == 1
    assert counts["debrief_actions"] == 1
    assert counts["debrief_action_reviews"] == 1
    health = cli.ok("health")
    assert health["schema_version"] == 23
    assert health["status"] == "ok"


def test_agency_rep_attendee_and_lowercase_codes(cli: Cli) -> None:
    seed_people(cli)
    seed_resolved_incident(cli)
    created = seed_debrief(cli, "db-01")
    assert created["code"] == "DB-01"
    seated = seat(cli, "M-DISP", "agency_rep", attended=True)
    assert seated["role"] == "agency_rep"
    assert seated["attended"] is True
    shown = cli.ok("debrief", "show", "db-01")
    assert shown["code"] == "DB-01"
    assert shown["attended_count"] == 1
