"""Weather telemetry alerts and snowpack profile rules."""

from __future__ import annotations

from conftest import Cli, flags


def seed_station(cli: Cli, code: str = "WS-01") -> None:
    cli.ok("weather", "station-add", code, "--name", "Summit station", "--zone", "T-01")


def test_reading_raises_threshold_alerts_and_lifecycle(zone_cli: Cli) -> None:
    seed_station(zone_cli)
    code, payload, _ = zone_cli.json(
        "weather",
        "reading-add",
        *flags(
            station="WS-01",
            at="2026-01-10T06:00",
            temperature_c="-28",
            wind_kph="90",
            gust_kph="120",
            battery_pct="15",
            new_snow_cm="35",
        ),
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
    code, alerts, _ = zone_cli.json("weather", "alert-list", "--status", "open")
    assert code == 1
    assert isinstance(alerts, list) and len(alerts) == 4
    first = alerts[-1]["id"]
    acked = zone_cli.ok("weather", "alert-ack", str(first))
    assert isinstance(acked, dict) and acked["status"] == "acknowledged"
    assert acked["acknowledged_by"] == "dispatch"
    # acknowledged cannot go back to open; resolved is terminal
    resolved = zone_cli.ok("weather", "alert-resolve", str(first))
    assert isinstance(resolved, dict) and resolved["status"] == "resolved"
    assert zone_cli.error("weather", "alert-ack", str(first)) == "invalid_state_transition"
    assert zone_cli.error("weather", "alert-resolve", "999") == "alert_not_found"


def test_reading_validation_and_duplicates(zone_cli: Cli) -> None:
    seed_station(zone_cli)
    assert (
        zone_cli.error("weather", "reading-add", "--station", "WS-01", exit_code=2)
        == "reading_empty"
    )
    assert (
        zone_cli.error(
            "weather",
            "reading-add",
            *flags(station="WS-01", wind_kph="50", gust_kph="40"),
            exit_code=2,
        )
        == "gust_below_wind"
    )
    zone_cli.ok(
        "weather", "reading-add", *flags(station="WS-01", at="2026-01-10T06:00", temperature_c="-5")
    )
    assert (
        zone_cli.error(
            "weather",
            "reading-add",
            *flags(station="WS-01", at="2026-01-10T06:00", temperature_c="-6"),
        )
        == "duplicate_reading"
    )
    zone_cli.ok("weather", "station-status", "WS-01", "retired")
    assert (
        zone_cli.error("weather", "reading-add", "--station", "WS-01", "--temperature-c", "-6")
        == "station_retired"
    )
    latest = zone_cli.ok("weather", "reading-latest")
    assert isinstance(latest, list) and latest[0]["temperature_c"] == -5
    summary = zone_cli.ok("weather", "summary")
    assert isinstance(summary, dict)
    assert summary["stations_by_status"] == {"retired": 1}


def layer_error(
    cli: Cli, expected: str, depth_top_cm: str, hardness: str, grain_type: str, exit_code: int = 1
) -> None:
    """One snowpack layer-add must fail with exactly this stable code."""
    assert (
        cli.error(
            "snowpack",
            "layer-add",
            *flags(
                pit="PIT-01",
                depth_top_cm=depth_top_cm,
                thickness_cm="20",
                hardness=hardness,
                grain_type=grain_type,
            ),
            exit_code=exit_code,
        )
        == expected
    )


def test_snow_pit_layers_must_tile_the_profile(zone_member_cli: Cli) -> None:
    pit = zone_member_cli.ok(
        "snowpack",
        "pit-add",
        "PIT-01",
        *flags(
            aspect="northeast",
            slope_degrees="35",
            total_depth_cm="180",
            zone="T-01",
            observer="M-01",
            at="2026-01-10T09:00",
        ),
    )
    assert isinstance(pit, dict) and pit["observer_code"] == "M-01"
    zone_member_cli.ok(
        "snowpack",
        "layer-add",
        *flags(
            pit="PIT-01",
            depth_top_cm="0",
            thickness_cm="40",
            hardness="fist",
            grain_type="new_snow",
        ),
    )
    zone_member_cli.ok(
        "snowpack",
        "layer-add",
        *flags(
            pit="PIT-01",
            depth_top_cm="40",
            thickness_cm="20",
            hardness="four_finger",
            grain_type="faceted",
        ),
    )
    layer_error(zone_member_cli, "layer_overlap", "50", "pencil", "rounded")
    layer_error(zone_member_cli, "layer_below_pit", "170", "knife", "ice", exit_code=2)
    summary = zone_member_cli.ok("snowpack", "summary", "--pit", "PIT-01")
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
        *flags(aspect="east", slope_degrees="30", total_depth_cm="150", at="2026-01-10T09:00"),
    )
    assert (
        cli.error(
            "snowpack",
            "test-add",
            *flags(pit="PIT-02", kind="extended_column", result="propagation"),
            exit_code=2,
        )
        == "fracture_depth_required"
    )
    assert (
        cli.error(
            "snowpack",
            "test-add",
            *flags(pit="PIT-02", kind="compression", result="no_fracture", fracture_depth_cm="40"),
            exit_code=2,
        )
        == "fracture_depth_unexpected"
    )
    code, payload, _ = cli.json(
        "snowpack",
        "test-add",
        *flags(
            pit="PIT-02",
            kind="extended_column",
            result="propagation",
            fracture_depth_cm="55",
            score="12",
        ),
    )
    assert code == 1
    assert isinstance(payload, dict) and payload["fracture_depth_cm"] == 55
    code, summary, _ = cli.json("snowpack", "summary", "--pit", "PIT-02")
    assert code == 1
    assert isinstance(summary, dict) and summary["propagation_seen"] is True
    assert summary["worst_result"] == "propagation"
