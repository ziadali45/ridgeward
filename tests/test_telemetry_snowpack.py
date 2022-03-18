"""Weather telemetry alerts and snowpack profile rules."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_station(cli: Cli, code: str = "WS-01") -> None:
    cli.ok("weather", "station-add", code, "--name", "Summit station", "--zone", "T-01")


def test_reading_raises_threshold_alerts_and_lifecycle(cli: Cli) -> None:
    seed_zone(cli)
    seed_station(cli)
    code, payload, _ = cli.json(
        "weather",
        "reading-add",
        "--station",
        "WS-01",
        "--at",
        "2026-01-10T06:00",
        "--temperature-c",
        "-28",
        "--wind-kph",
        "90",
        "--gust-kph",
        "120",
        "--battery-pct",
        "15",
        "--new-snow-cm",
        "35",
    )
    assert code == 1  # alerts raised: answered, but negative
    assert isinstance(payload, dict)
    raised = payload["alerts_raised"]
    assert [(a["kind"], a["severity"]) for a in raised] == [
        ("high_wind", "critical"),
        ("extreme_cold", "warning"),
        ("low_battery", "watch"),
        ("heavy_snowfall", "warning"),
    ]
    code, alerts, _ = cli.json("weather", "alert-list", "--status", "open")
    assert code == 1
    assert isinstance(alerts, list) and len(alerts) == 4
    first = alerts[-1]["id"]
    acked = cli.ok("weather", "alert-ack", str(first))
    assert isinstance(acked, dict) and acked["status"] == "acknowledged"
    assert acked["acknowledged_by"] == "dispatch"
    # acknowledged cannot go back to open; resolved is terminal
    resolved = cli.ok("weather", "alert-resolve", str(first))
    assert isinstance(resolved, dict) and resolved["status"] == "resolved"
    assert cli.error("weather", "alert-ack", str(first)) == "invalid_state_transition"
    assert cli.error("weather", "alert-resolve", "999") == "alert_not_found"


def test_reading_validation_and_duplicates(cli: Cli) -> None:
    seed_zone(cli)
    seed_station(cli)
    assert cli.error("weather", "reading-add", "--station", "WS-01", exit_code=2) == "reading_empty"
    assert (
        cli.error(
            "weather",
            "reading-add",
            "--station",
            "WS-01",
            "--wind-kph",
            "50",
            "--gust-kph",
            "40",
            exit_code=2,
        )
        == "gust_below_wind"
    )
    cli.ok(
        "weather",
        "reading-add",
        "--station",
        "WS-01",
        "--at",
        "2026-01-10T06:00",
        "--temperature-c",
        "-5",
    )
    assert (
        cli.error(
            "weather",
            "reading-add",
            "--station",
            "WS-01",
            "--at",
            "2026-01-10T06:00",
            "--temperature-c",
            "-6",
        )
        == "duplicate_reading"
    )
    cli.ok("weather", "station-status", "WS-01", "retired")
    assert (
        cli.error("weather", "reading-add", "--station", "WS-01", "--temperature-c", "-6")
        == "station_retired"
    )
    latest = cli.ok("weather", "reading-latest")
    assert isinstance(latest, list) and latest[0]["temperature_c"] == -5
    summary = cli.ok("weather", "summary")
    assert isinstance(summary, dict)
    assert summary["stations_by_status"] == {"retired": 1}


def test_snow_pit_layers_must_tile_the_profile(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    pit = cli.ok(
        "snowpack",
        "pit-add",
        "PIT-01",
        "--aspect",
        "northeast",
        "--slope-degrees",
        "35",
        "--total-depth-cm",
        "180",
        "--zone",
        "T-01",
        "--observer",
        "M-01",
        "--at",
        "2026-01-10T09:00",
    )
    assert isinstance(pit, dict) and pit["observer_code"] == "M-01"
    cli.ok(
        "snowpack",
        "layer-add",
        "--pit",
        "PIT-01",
        "--depth-top-cm",
        "0",
        "--thickness-cm",
        "40",
        "--hardness",
        "fist",
        "--grain-type",
        "new_snow",
    )
    cli.ok(
        "snowpack",
        "layer-add",
        "--pit",
        "PIT-01",
        "--depth-top-cm",
        "40",
        "--thickness-cm",
        "20",
        "--hardness",
        "four_finger",
        "--grain-type",
        "faceted",
    )
    assert (
        cli.error(
            "snowpack",
            "layer-add",
            "--pit",
            "PIT-01",
            "--depth-top-cm",
            "50",
            "--thickness-cm",
            "20",
            "--hardness",
            "pencil",
            "--grain-type",
            "rounded",
        )
        == "layer_overlap"
    )
    assert (
        cli.error(
            "snowpack",
            "layer-add",
            "--pit",
            "PIT-01",
            "--depth-top-cm",
            "170",
            "--thickness-cm",
            "20",
            "--hardness",
            "knife",
            "--grain-type",
            "ice",
            exit_code=2,
        )
        == "layer_below_pit"
    )
    summary = cli.ok("snowpack", "summary", "--pit", "PIT-01")
    assert isinstance(summary, dict)
    assert summary["covered_cm"] == 60
    assert summary["coverage_percent"] == 33
    assert len(summary["weak_layers"]) == 2
    assert summary["worst_result"] is None


def test_stability_test_result_rules(cli: Cli) -> None:
    cli.ok(
        "snowpack",
        "pit-add",
        "PIT-02",
        "--aspect",
        "east",
        "--slope-degrees",
        "30",
        "--total-depth-cm",
        "150",
        "--at",
        "2026-01-10T09:00",
    )
    assert (
        cli.error(
            "snowpack",
            "test-add",
            "--pit",
            "PIT-02",
            "--kind",
            "extended_column",
            "--result",
            "propagation",
            exit_code=2,
        )
        == "fracture_depth_required"
    )
    assert (
        cli.error(
            "snowpack",
            "test-add",
            "--pit",
            "PIT-02",
            "--kind",
            "compression",
            "--result",
            "no_fracture",
            "--fracture-depth-cm",
            "40",
            exit_code=2,
        )
        == "fracture_depth_unexpected"
    )
    code, payload, _ = cli.json(
        "snowpack",
        "test-add",
        "--pit",
        "PIT-02",
        "--kind",
        "extended_column",
        "--result",
        "propagation",
        "--fracture-depth-cm",
        "55",
        "--score",
        "12",
    )
    assert code == 1
    assert isinstance(payload, dict) and payload["fracture_depth_cm"] == 55
    code, summary, _ = cli.json("snowpack", "summary", "--pit", "PIT-02")
    assert code == 1
    assert isinstance(summary, dict) and summary["propagation_seen"] is True
    assert summary["worst_result"] == "propagation"
