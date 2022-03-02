"""Teams, dispatch assignments, and mutual aid behaviour."""

from __future__ import annotations

import json

from conftest import Cli, seed_member, seed_zone


def seed_incident(cli: Cli, code: str = "INC-01") -> None:
    seed_zone(cli)
    cli.ok(
        "incident",
        "report",
        code,
        "--title",
        "Skier down",
        "--severity",
        "serious",
        "--zone",
        "T-01",
        "--reported-at",
        "2026-12-23T06:00:00",
    )


def seed_team(cli: Cli, code: str = "TEAM-01") -> None:
    seed_member(cli, "M-01")
    cli.ok("team", "add", code, "--name", "Summit Rescue", "--kind", "rescue")
    cli.ok("team", "member-add", code, "M-01", "--role", "lead")


def test_team_roster_and_certification_rules(cli: Cli) -> None:
    seed_member(cli, "M-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    team = cli.ok("team", "add", "TEAM-01", "--name", "Summit Rescue", "--kind", "rescue")
    assert team["status"] == "standby"
    assert team["member_count"] == 0

    code, _, err = cli.json("team", "add", "TEAM-01", "--name", "Copy", "--kind", "patrol")
    assert code == 1
    assert json.loads(err)["error"] == "duplicate_team_code"

    added = cli.ok("team", "member-add", "TEAM-01", "M-01", "--role", "lead")
    assert added == {
        "id": 1,
        "team_code": "TEAM-01",
        "member_code": "M-01",
        "team_role": "lead",
        "status": "active",
    }
    # M-02 lacks rope_rescue and first_aid for the rope_tech role.
    code, _, err = cli.json("team", "member-add", "TEAM-01", "M-02", "--role", "rope_tech")
    assert code == 1
    assert json.loads(err)["error"] == "certification_not_valid"
    # Duplicate active membership is refused.
    code, _, err = cli.json("team", "member-add", "TEAM-01", "M-01", "--role", "patroller")
    assert code == 1
    assert json.loads(err)["error"] == "duplicate_team_member"

    shown = cli.ok("team", "show", "TEAM-01")
    assert shown["member_count"] == 1
    assert [row["member_code"] for row in shown["roster"]] == ["M-01"]

    removed = cli.ok("team", "member-remove", "TEAM-01", "M-01")
    assert removed["status"] == "removed"
    code, _, err = cli.json("team", "member-remove", "TEAM-01", "M-01")
    assert code == 1
    assert json.loads(err)["error"] == "team_member_not_found"
    # A removed member can rejoin in a new role.
    rejoined = cli.ok("team", "member-add", "TEAM-01", "M-01", "--role", "patroller")
    assert rejoined["team_role"] == "patroller"
    assert cli.ok("team", "show", "TEAM-01")["member_count"] == 1


def test_dispatch_lifecycle_and_busy_team(cli: Cli) -> None:
    seed_incident(cli)
    cli.ok(
        "incident",
        "report",
        "INC-02",
        "--title",
        "Second call",
        "--severity",
        "moderate",
        "--reported-at",
        "2026-12-23T06:05:00",
    )
    cli.ok("team", "add", "TEAM-01", "--name", "Summit Rescue", "--kind", "rescue")
    # An empty team cannot be dispatched.
    code, _, err = cli.json(
        "dispatch", "assign", "DSP-01", "--incident", "INC-01", "--team", "TEAM-01"
    )
    assert code == 1
    assert json.loads(err)["error"] == "team_empty"

    seed_member(cli, "M-01")
    cli.ok("team", "member-add", "TEAM-01", "M-01", "--role", "lead")
    assigned = cli.ok(
        "dispatch",
        "assign",
        "DSP-01",
        "--incident",
        "INC-01",
        "--team",
        "TEAM-01",
        "--assigned-at",
        "2026-12-23T06:10:00",
    )
    assert assigned["status"] == "assigned"
    assert assigned["incident_code"] == "INC-01"

    # The same team cannot take a second open dispatch.
    code, _, err = cli.json(
        "dispatch", "assign", "DSP-02", "--incident", "INC-02", "--team", "TEAM-01"
    )
    assert code == 1
    assert json.loads(err)["error"] == "team_busy"
    # Nor go off duty mid-dispatch.
    code, _, err = cli.json("team", "status", "TEAM-01", "off_duty")
    assert code == 1
    assert json.loads(err)["error"] == "team_dispatched"

    # Skipping en_route is an illegal transition.
    code, _, err = cli.json("dispatch", "advance", "DSP-01", "on_scene")
    assert code == 1
    assert json.loads(err)["error"] == "invalid_state_transition"

    cli.ok("dispatch", "advance", "DSP-01", "en_route", "--at", "2026-12-23T06:12:00")
    on_scene = cli.ok("dispatch", "advance", "DSP-01", "on_scene", "--at", "2026-12-23T06:30:00")
    assert on_scene["en_route_at"] == "2026-12-23T06:12:00"
    assert on_scene["on_scene_at"] == "2026-12-23T06:30:00"

    summary = cli.ok("dispatch", "summary")
    assert summary["open_dispatches"] == 1
    assert summary["avg_response_minutes"] == 20.0
    assert summary["dispatches_by_status"] == {"on_scene": 1}

    completed = cli.ok("dispatch", "advance", "DSP-01", "completed", "--at", "2026-12-23T07:00:00")
    assert completed["completed_at"] == "2026-12-23T07:00:00"
    # After completion the team is free for the second incident.
    second = cli.ok("dispatch", "assign", "DSP-02", "--incident", "INC-02", "--team", "TEAM-01")
    assert second["status"] == "assigned"
    assert len(cli.ok("dispatch", "list", "--team", "TEAM-01")) == 2
    assert len(cli.ok("dispatch", "list", "--status", "assigned")) == 1

    timeline = cli.ok("incident", "show", "INC-01")["timeline"]
    kinds = [event["kind"] for event in timeline]
    assert "team_dispatched" in kinds
    assert "dispatch_on_scene" in kinds


def test_dispatch_to_terminal_incident_refused(cli: Cli) -> None:
    seed_incident(cli)
    seed_team(cli)
    cli.ok("incident", "advance", "INC-01", "cancelled")
    code, _, err = cli.json(
        "dispatch", "assign", "DSP-01", "--incident", "INC-01", "--team", "TEAM-01"
    )
    assert code == 1
    assert json.loads(err)["error"] == "incident_terminal"


def test_mutual_aid_lifecycle(cli: Cli) -> None:
    seed_incident(cli)
    request = cli.ok(
        "mutual-aid",
        "request",
        "MA-01",
        "--incident",
        "INC-01",
        "--agency",
        "County Rescue",
        "--kind",
        "search_dogs",
        "--count",
        "2",
        "--needed-by",
        "2026-12-23T08:00:00",
    )
    assert request["status"] == "requested"
    assert request["requested_count"] == 2

    code, _, err = cli.json("mutual-aid", "advance", "MA-01", "arrived")
    assert code == 1
    assert json.loads(err)["error"] == "invalid_state_transition"

    cli.ok("mutual-aid", "advance", "MA-01", "approved")
    cli.ok("mutual-aid", "advance", "MA-01", "arrived")
    done = cli.ok("mutual-aid", "advance", "MA-01", "completed")
    assert done["status"] == "completed"
    assert cli.ok("dispatch", "summary")["mutual_aid_by_status"] == {"completed": 1}
    assert len(cli.ok("mutual-aid", "list", "--incident", "INC-01")) == 1

    code, _, err = cli.json(
        "mutual-aid",
        "request",
        "MA-02",
        "--incident",
        "INC-01",
        "--agency",
        "County Rescue",
        "--kind",
        "personnel",
        "--count",
        "0",
    )
    assert code == 2
    assert json.loads(err)["error"] == "out_of_range"
