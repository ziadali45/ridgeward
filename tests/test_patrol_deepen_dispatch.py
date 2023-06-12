"""Patrol-core deepening: dispatch load and response-time reports."""

from conftest import Cli, seed_member, seed_zone


def seed_dispatches(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol", "first_aid"))
    for code, member in [("TEAM-01", "M-01"), ("TEAM-02", "M-02"), ("TEAM-03", "M-01")]:
        cli.ok("team", "add", code, "--name", f"Team {code}", "--kind", "rescue")
        cli.ok("team", "member-add", code, member, "--role", "lead")
    for code, severity, at in [
        ("INC-01", "serious", "2026-01-10T10:00:00"),
        ("INC-02", "minor", "2026-01-10T11:00:00"),
        ("INC-03", "serious", "2026-01-10T12:00:00"),
    ]:
        cli.ok(
            "incident",
            "report",
            code,
            "--title",
            f"Dispatch case {code}",
            "--severity",
            severity,
            "--zone",
            "T-01",
            "--reported-at",
            at,
        )
    plan = [
        (
            "DSP-01",
            "INC-01",
            "TEAM-01",
            "2026-01-10T10:05:00",
            [
                ("en_route", "2026-01-10T10:07:00"),
                ("on_scene", "2026-01-10T10:25:00"),
                ("returning", "2026-01-10T11:00:00"),
                ("completed", "2026-01-10T11:10:00"),
            ],
        ),
        (
            "DSP-02",
            "INC-02",
            "TEAM-01",
            "2026-01-10T11:20:00",
            [
                ("en_route", "2026-01-10T11:22:00"),
                ("on_scene", "2026-01-10T11:30:00"),
                ("completed", "2026-01-10T11:50:00"),
            ],
        ),
        (
            "DSP-03",
            "INC-03",
            "TEAM-02",
            "2026-01-10T12:05:00",
            [("en_route", "2026-01-10T12:10:00"), ("on_scene", "2026-01-10T12:45:00")],
        ),
    ]
    for code, incident, team, assigned, moves in plan:
        cli.ok(
            "dispatch",
            "assign",
            code,
            "--incident",
            incident,
            "--team",
            team,
            "--assigned-at",
            assigned,
        )
        for status, at in moves:
            cli.ok("dispatch", "advance", code, status, "--at", at)


def test_dispatch_load_balancing(cli: Cli) -> None:
    seed_dispatches(cli)
    payload = cli.ok("dispatch", "load")
    assert payload["total_dispatches"] == 3
    assert payload["busiest_team"] == "TEAM-01"
    assert payload["idle_teams"] == ["TEAM-03"]
    assert payload["load_spread"] == 2
    rows = {row["team_code"]: row for row in payload["teams"]}
    assert rows["TEAM-01"]["dispatches"] == 2
    assert rows["TEAM-01"]["completed"] == 2
    assert rows["TEAM-01"]["share_pct_x100"] == 6667
    assert rows["TEAM-01"]["avg_response_minutes_x100"] == 1500
    assert rows["TEAM-01"]["scene_minutes_total"] == 45 + 20
    assert rows["TEAM-02"]["open"] == 1
    assert rows["TEAM-02"]["avg_response_minutes_x100"] == 4000
    assert rows["TEAM-03"]["idle"] is True
    assert rows["TEAM-03"]["avg_response_minutes_x100"] is None
    windowed = cli.ok(
        "dispatch", "load", "--from", "2026-01-10T11:00:00", "--to", "2026-01-10T12:00:00"
    )
    assert windowed["total_dispatches"] == 1
    assert windowed["idle_teams"] == ["TEAM-02", "TEAM-03"]


def test_dispatch_response_times_by_severity(cli: Cli) -> None:
    seed_dispatches(cli)
    code, payload, _ = cli.json("dispatch", "response-times")
    assert code == 1  # DSP-03 took 40 minutes against a 20 target
    assert payload["samples"] == 3
    assert payload["within_target"] == 2
    assert payload["within_target_pct_x100"] == 6667
    assert payload["breach_count"] == 1
    assert payload["breaches"][0]["dispatch_code"] == "DSP-03"
    assert payload["breaches"][0]["response_minutes"] == 40
    serious = payload["by_severity"]["serious"]
    assert serious == {
        "samples": 2,
        "avg_minutes_x100": 3000,
        "median_minutes": 20,
        "p90_minutes": 40,
        "max_minutes": 40,
        "breaches": 1,
    }
    assert payload["by_severity"]["minor"]["avg_minutes_x100"] == 1000
    # Exactly at target is within target, not a breach.
    relaxed = cli.ok("dispatch", "response-times", "--target-minutes", "40")
    assert relaxed["breach_count"] == 0
    assert relaxed["within_target_pct_x100"] == 10000


def test_dispatch_reports_empty(cli: Cli) -> None:
    load = cli.ok("dispatch", "load")
    assert load["total_dispatches"] == 0
    assert load["teams"] == []
    assert load["idle_teams"] == []
    assert load["busiest_team"] is None
    assert load["load_spread"] == 0
    times = cli.ok("dispatch", "response-times", "--target-minutes", "15")
    assert times["samples"] == 0
    assert times["within_target_pct_x100"] == 0
    assert times["breach_count"] == 0
    assert times["by_severity"] == {}
    assert times["breaches"] == []
    assert load["from_at"] is None
    assert load["to_at"] is None
    assert times["target_minutes"] == 15
    assert times["within_target"] == 0
    assert times["from_at"] is None
