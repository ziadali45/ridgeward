"""Search operations: areas, probability, coverage, clues."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_search(cli: Cli) -> None:
    seed_zone(cli, "B-01", kind="bowl")
    seed_member(cli, "M-01")
    cli.ok("team", "add", "TEAM-01", "--name", "Search Team", "--kind", "search")
    cli.ok("team", "member-add", "TEAM-01", "M-01", "--role", "searcher")
    cli.ok(
        "search",
        "op-add",
        "SRCH-01",
        "--lead",
        "M-01",
        "--subject",
        "skier in red jacket",
    )
    cli.ok(
        "search",
        "area-add",
        "AREA-01",
        "--operation",
        "SRCH-01",
        "--name",
        "North Bowl",
        "--zone",
        "B-01",
        "--priority",
        "1",
        "--probability",
        "60",
    )
    cli.ok(
        "search",
        "area-add",
        "AREA-02",
        "--operation",
        "SRCH-01",
        "--name",
        "Glacier tongue",
        "--priority",
        "2",
        "--probability",
        "40",
    )


def test_probability_cannot_exceed_100(cli: Cli) -> None:
    seed_search(cli)
    error = cli.error(
        "search",
        "area-add",
        "AREA-03",
        "--operation",
        "SRCH-01",
        "--name",
        "Extra",
        "--probability",
        "1",
        exit_code=2,
    )
    assert error == "probability_over_100"


def test_area_assignment_and_coverage_rules(cli: Cli) -> None:
    seed_search(cli)
    # Pending areas cannot jump straight to searching.
    assert cli.error("search", "area-advance", "AREA-01", "searching") == (
        "invalid_state_transition"
    )
    assigned = cli.ok("search", "area-assign", "AREA-01", "TEAM-01")
    assert assigned["status"] == "assigned"
    assert assigned["assigned_team_code"] == "TEAM-01"
    cli.ok("search", "area-advance", "AREA-01", "searching", "--coverage", "50")
    # Coverage never goes backwards.
    assert (
        cli.error(
            "search",
            "area-advance",
            "AREA-01",
            "assigned",
            "--coverage",
            "40",
            exit_code=2,
        )
        == "coverage_regressed"
    )
    cleared = cli.ok("search", "area-advance", "AREA-01", "cleared")
    assert cleared["coverage_percent"] == 100

    summary = cli.ok("search", "summary", "SRCH-01")
    assert summary["probability_total_percent"] == 100
    # 60% probability fully covered, 40% untouched: weighted 60.0.
    assert summary["weighted_coverage_percent"] == 60.0
    assert summary["areas_by_status"] == {"cleared": 1, "pending": 1}


def test_operation_completion_gate_and_clues(cli: Cli) -> None:
    seed_search(cli)
    cli.ok("search", "op-advance", "SRCH-01", "active", "--at", "2026-12-23T08:00:00")
    assert cli.error("search", "op-advance", "SRCH-01", "completed") == "areas_open"

    clue = cli.ok(
        "search",
        "clue-add",
        "--operation",
        "SRCH-01",
        "--kind",
        "track",
        "--description",
        "single ski track heading east",
        "--area",
        "AREA-01",
        "--significance",
        "high",
        "--found-at",
        "2026-12-23T09:00:00",
        "--reported-by",
        "M-01",
        "--verified",
    )
    assert clue["area_code"] == "AREA-01"
    assert clue["verified"] is True
    assert len(cli.ok("search", "clue-list", "SRCH-01", "--significance", "high")) == 1

    cli.ok("search", "area-assign", "AREA-01", "TEAM-01")
    cli.ok("search", "area-advance", "AREA-01", "searching")
    cli.ok("search", "area-advance", "AREA-01", "cleared")
    cli.ok(
        "search",
        "area-advance",
        "AREA-02",
        "excluded",
        "--note",
        "crevasse field, no safe access",
    )
    done = cli.ok("search", "op-advance", "SRCH-01", "completed", "--at", "2026-12-23T12:00:00")
    assert done["status"] == "completed"
    assert done["areas_done"] == 2
    assert done["started_at"] == "2026-12-23T08:00:00"
    assert done["ended_at"] == "2026-12-23T12:00:00"
    summary = cli.ok("search", "summary", "SRCH-01")
    assert summary["weighted_coverage_percent"] == 100.0
    assert summary["clues_by_significance"] == {"high": 1}
