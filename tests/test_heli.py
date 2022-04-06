"""Helicopter operations: landing zones, minima, legs, load limits."""

from __future__ import annotations

from conftest import Cli, seed_zone


def seed_landing_zones(cli: Cli) -> None:
    seed_zone(cli)
    cli.ok(
        "heli",
        "lz-add",
        "LZ-01",
        "--name",
        "Summit pad",
        "--zone",
        "T-01",
        "--elevation-m",
        "3200",
        "--max-weight-kg",
        "5000",
    )
    cli.ok("heli", "lz-add", "LZ-02", "--name", "Base pad", "--surface", "paved")


def request_flight(cli: Cli, code: str = "FL-01", **weather: str) -> dict[str, object]:
    args = [
        "heli",
        "flight-add",
        code,
        "--kind",
        "medevac",
        "--patient-count",
        "1",
        "--pickup-lz",
        "LZ-01",
        "--dropoff-lz",
        "LZ-02",
        "--aircraft-weight-kg",
        "4500",
    ]
    for flag, value in weather.items():
        args += [f"--{flag.replace('_', '-')}", value]
    payload = cli.ok(*args)
    assert isinstance(payload, dict)
    return payload


def test_weather_minima_gate_approval(cli: Cli) -> None:
    seed_landing_zones(cli)
    # No weather recorded: approval refused, not assumed.
    request_flight(cli, "FL-01")
    assert cli.error("heli", "flight-advance", "FL-01", "approved") == "weather_not_recorded"
    # Wind over the limit.
    request_flight(cli, "FL-02", wind_kph="75", visibility_m="5000", ceiling_m="900")
    assert cli.error("heli", "flight-advance", "FL-02", "approved") == "weather_below_minima"
    # Visibility under the minimum.
    request_flight(cli, "FL-03", wind_kph="20", visibility_m="400", ceiling_m="900")
    assert cli.error("heli", "flight-advance", "FL-03", "approved") == "weather_below_minima"
    # Ceiling under the minimum.
    request_flight(cli, "FL-04", wind_kph="20", visibility_m="5000", ceiling_m="150")
    assert cli.error("heli", "flight-advance", "FL-04", "approved") == "weather_below_minima"
    # Declining needs a reason; with one it is terminal.
    assert (
        cli.error("heli", "flight-advance", "FL-04", "declined", exit_code=2)
        == "decision_reason_required"
    )
    declined = cli.ok(
        "heli", "flight-advance", "FL-04", "declined", "--reason", "ceiling below minima"
    )
    assert declined["decision_reason"] == "ceiling below minima"
    assert cli.error("heli", "flight-advance", "FL-04", "approved") == "invalid_state_transition"


def test_overweight_aircraft_refused_for_landing_zone(cli: Cli) -> None:
    seed_landing_zones(cli)
    cli.ok(
        "heli",
        "flight-add",
        "FL-01",
        "--kind",
        "rescue",
        "--pickup-lz",
        "LZ-01",
        "--aircraft-weight-kg",
        "6500",
        "--wind-kph",
        "10",
        "--visibility-m",
        "9000",
        "--ceiling-m",
        "1200",
    )
    assert cli.error("heli", "flight-advance", "FL-01", "approved") == "landing_zone_overweight"
    # Closing a landing zone with an open flight is refused too.
    assert cli.error("heli", "lz-status", "LZ-01", "closed") == "landing_zone_in_use"
    assert cli.ok("heli", "lz-show", "LZ-01")["max_weight_kg"] == 5000
    assert [lz["code"] for lz in cli.ok("heli", "lz-list")] == ["LZ-01", "LZ-02"]


def test_flight_legs_and_completion_rule(cli: Cli) -> None:
    seed_landing_zones(cli)
    request_flight(cli, "FL-01", wind_kph="25", visibility_m="8000", ceiling_m="1000")
    cli.ok("heli", "flight-advance", "FL-01", "approved")
    # Legs need a launched flight.
    assert (
        cli.error("heli", "leg-add", "--flight", "FL-01", "--kind", "hoist")
        == "flight_not_launched"
    )
    launched = cli.ok("heli", "flight-advance", "FL-01", "launched")
    assert launched["launched_at"] is not None
    # Medevac cannot complete without a recorded leg.
    assert cli.error("heli", "flight-advance", "FL-01", "completed") == "flight_leg_required"
    # Hoist load limit is exact.
    assert (
        cli.error(
            "heli",
            "leg-add",
            "--flight",
            "FL-01",
            "--kind",
            "hoist",
            "--load-kg",
            "300",
            exit_code=2,
        )
        == "leg_load_exceeded"
    )
    leg = cli.ok(
        "heli",
        "leg-add",
        "--flight",
        "FL-01",
        "--kind",
        "hoist",
        "--load-kg",
        "180",
        "--started-at",
        "2026-12-23T10:00:00",
    )
    assert leg["load_kg"] == 180
    assert leg["ended_at"] is None
    # One open leg at a time.
    assert cli.error("heli", "leg-add", "--flight", "FL-01", "--kind", "ferry") == "flight_leg_open"
    closed = cli.ok("heli", "leg-close", "--flight", "FL-01", "--ended-at", "2026-12-23T10:20:00")
    assert closed["ended_at"] == "2026-12-23T10:20:00"
    cli.ok(
        "heli",
        "leg-add",
        "--flight",
        "FL-01",
        "--kind",
        "landing",
        "--started-at",
        "2026-12-23T10:40:00",
        "--ended-at",
        "2026-12-23T10:45:00",
    )
    legs = cli.ok("heli", "leg-list", "--flight", "FL-01")
    assert [leg["kind"] for leg in legs] == ["hoist", "landing"]
    completed = cli.ok("heli", "flight-advance", "FL-01", "completed")
    assert completed["completed_at"] is not None
    code, payload, _ = cli.json("heli", "summary")
    assert code == 0
    assert payload["flights_by_status"] == {"completed": 1}
    assert payload["legs_by_kind"]["hoist"] == {"count": 1, "load_kg": 180}
    assert cli.ok("heli", "flight-show", "FL-01")["status"] == "completed"
    assert cli.ok("heli", "flight-list", "--status", "completed")[0]["code"] == "FL-01"


def test_medevac_needs_a_patient(cli: Cli) -> None:
    seed_landing_zones(cli)
    assert (
        cli.error("heli", "flight-add", "FL-01", "--kind", "medevac", exit_code=2)
        == "patient_count_required"
    )
