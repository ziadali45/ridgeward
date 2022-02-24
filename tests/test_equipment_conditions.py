"""Equipment checks, observations, and closures."""

from __future__ import annotations

import json

from conftest import Cli, seed_member, seed_zone


def test_equipment_check_cycle(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    item = cli.ok(
        "equipment",
        "add",
        "EQ-01",
        "--name",
        "Rescue toboggan 1",
        "--kind",
        "toboggan",
        "--zone",
        "T-01",
        "--last-checked-on",
        "2026-01-01",
    )
    # Toboggans are checked every 30 days.
    assert item["next_due_on"] == "2026-01-31"
    assert item["status"] == "in_service"

    code, payload, _ = cli.json(
        "equipment",
        "check",
        "EQ-01",
        "fail",
        "--checked-on",
        "2026-01-20",
        "--checker",
        "M-01",
        "--note",
        "Cracked runner",
    )
    assert code == 1  # a failed check is a negative answer
    assert payload["status"] == "out_of_service"

    code, payload, _ = cli.json(
        "equipment",
        "check",
        "EQ-01",
        "pass",
        "--checked-on",
        "2026-01-22",
        "--checker",
        "M-01",
    )
    assert code == 0
    assert payload["status"] == "in_service"
    assert payload["next_due_on"] == "2026-02-21"

    shown = cli.ok("equipment", "show", "EQ-01")
    assert [check["result"] for check in shown["checks"]] == ["pass", "fail"]


def test_equipment_retire_blocks_checks(cli: Cli) -> None:
    cli.ok("equipment", "add", "EQ-02", "--name", "Old radio", "--kind", "radio")
    retired = cli.ok("equipment", "retire", "EQ-02")
    assert retired["status"] == "retired"
    code, _, err = cli.json("equipment", "check", "EQ-02", "pass")
    assert code == 1
    assert json.loads(err)["error"] == "equipment_retired"
    code, _, err = cli.json("equipment", "retire", "EQ-02")
    assert code == 2
    assert json.loads(err)["error"] == "no_changes"


def test_observation_rules(cli: Cli) -> None:
    seed_zone(cli)
    code, _, err = cli.json(
        "observation",
        "add",
        "--kind",
        "avalanche",
        "--summary",
        "Wind slab",
        "--observer",
        "M-01",
    )
    assert code == 2
    assert json.loads(err)["error"] == "danger_level_required"

    code, _, err = cli.json(
        "observation",
        "add",
        "--kind",
        "weather",
        "--summary",
        "Calm",
        "--observer",
        "M-01",
    )
    assert code == 2
    assert json.loads(err)["error"] == "weather_reading_required"

    code, _, err = cli.json(
        "observation",
        "add",
        "--kind",
        "avalanche",
        "--summary",
        "Extreme",
        "--observer",
        "M-01",
        "--danger-level",
        "9",
    )
    assert code == 2
    assert json.loads(err)["error"] == "out_of_range"

    observation = cli.ok(
        "observation",
        "add",
        "--kind",
        "avalanche",
        "--summary",
        "Wind slab on lee slopes",
        "--observer",
        "M-01",
        "--zone",
        "T-01",
        "--danger-level",
        "3",
        "--observed-at",
        "2026-01-10T07:00",
        "--temperature-c",
        "-8",
        "--wind-kph",
        "45",
        "--new-snow-cm",
        "18",
    )
    assert observation["danger_level"] == 3
    assert observation["zone_code"] == "T-01"
    listed = cli.ok("observation", "list", "--kind", "avalanche")
    assert len(listed) == 1
    assert listed[0]["summary"] == "Wind slab on lee slopes"


def test_closure_drives_zone_status(cli: Cli) -> None:
    seed_zone(cli)
    closure = cli.ok(
        "closure",
        "add",
        "--zone",
        "T-01",
        "--reason",
        "avalanche_risk",
        "--starts-at",
        "2026-01-10T06:00",
        "--note",
        "Control work pending",
    )
    assert closure["status"] == "active"
    assert cli.ok("zone", "show", "T-01")["status"] == "closed"

    code, _, err = cli.json(
        "closure",
        "add",
        "--zone",
        "T-01",
        "--reason",
        "weather",
        "--starts-at",
        "2026-01-10T08:00",
    )
    assert code == 1
    assert json.loads(err)["error"] == "closure_overlap"

    lifted = cli.ok("closure", "lift", str(closure["id"]))
    assert lifted["status"] == "lifted"
    assert cli.ok("zone", "show", "T-01")["status"] == "open"

    code, _, err = cli.json("closure", "lift", str(closure["id"]))
    assert code == 2
    assert json.loads(err)["error"] == "no_changes"

    code, _, err = cli.json("closure", "lift", "999")
    assert code == 1
    assert json.loads(err)["error"] == "closure_not_found"

    active = cli.ok("closure", "list", "--status", "active")
    assert active == []
