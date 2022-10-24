"""Helicopter operations: landing zones, minima, legs, load limits."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_open_incident, seed_zone


def seed_landing_zones(cli: Cli) -> None:
    seed_zone(cli)
    cli.ok(
        "heli",
        "lz-add",
        "LZ-01",
        *flags(name="Summit pad", zone="T-01", elevation_m="3200", max_weight_kg="5000"),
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
        *flags(
            kind="rescue",
            pickup_lz="LZ-01",
            aircraft_weight_kg="6500",
            wind_kph="10",
            visibility_m="9000",
            ceiling_m="1200",
        ),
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
            "heli", "leg-add", *flags(flight="FL-01", kind="hoist", load_kg="300"), exit_code=2
        )
        == "leg_load_exceeded"
    )
    leg = cli.ok(
        "heli",
        "leg-add",
        *flags(flight="FL-01", kind="hoist", load_kg="180", started_at="2026-12-23T10:00:00"),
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
        *flags(
            flight="FL-01",
            kind="landing",
            started_at="2026-12-23T10:40:00",
            ended_at="2026-12-23T10:45:00",
        ),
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


def _landing_zone(cli: Cli, code: str = "LZ-01", **overrides: str) -> object:
    values = {"name": f"Pad {code}", "max_weight_kg": "5000"}
    values.update(overrides)
    return cli.ok("heli", "lz-add", code, *flags(**values))


def _flight(cli: Cli, code: str = "FL-01", **overrides: str) -> object:
    values: dict[str, str | bool | None] = {
        "kind": "rescue",
        "pickup_lz": "LZ-01",
        "aircraft_weight_kg": "4500",
        "wind_kph": "10",
        "visibility_m": "9000",
        "ceiling_m": "1200",
    }
    values.update(overrides)
    return cli.ok("heli", "flight-add", code, *flags(**values))


def _launched(cli: Cli, code: str = "FL-01") -> None:
    _landing_zone(cli)
    _flight(cli, code)
    cli.ok("heli", "flight-advance", code, "approved")
    cli.ok("heli", "flight-advance", code, "launched")


def _leg_refusal(cli: Cli, **overrides: str) -> str:
    values = {"flight": "FL-01", "kind": "hoist", "started_at": "2026-01-10T10:00:00"}
    values.update(overrides)
    return cli.error("heli", "leg-add", *flags(**values), exit_code=2)


def test_landing_zone_close_blocked_by_open_flight(cli: Cli) -> None:
    _landing_zone(cli)
    assert cli.error("heli", "lz-status", "LZ-01", "active", exit_code=2) == "no_changes"
    _flight(cli)
    blocked = cli.error("heli", "lz-status", "LZ-01", "closed")
    assert blocked == "landing_zone_in_use"
    assert cli.ok("heli", "lz-show", "LZ-01")["status"] == "active"
    cli.ok("heli", "flight-advance", "FL-01", "declined", "--reason", "weather closing in")
    closed = cli.ok("heli", "lz-status", "LZ-01", "closed")
    assert closed["status"] == "closed"
    assert [row["code"] for row in cli.ok("heli", "lz-list", "--status", "closed")] == ["LZ-01"]
    assert cli.ok("heli", "lz-list", "--status", "active") == []
    refused = cli.error("heli", "flight-add", "FL-02", *flags(kind="recon", pickup_lz="LZ-01"))
    assert refused == "landing_zone_closed"
    reopened = cli.ok("heli", "lz-status", "LZ-01", "restricted")
    assert reopened["status"] == "restricted"


def test_flight_terminal_incident_and_medevac_patients(zone_cli: Cli) -> None:
    _landing_zone(zone_cli, zone="T-01")
    seed_open_incident(zone_cli)
    zone_cli.ok("incident", "advance", "INC-01", "cancelled")
    terminal = zone_cli.error(
        "heli", "flight-add", "FL-01", *flags(kind="rescue", incident="INC-01", pickup_lz="LZ-01")
    )
    assert terminal == "incident_terminal"
    no_patient = zone_cli.error(
        "heli",
        "flight-add",
        "FL-02",
        *flags(kind="medevac", patient_count="0", pickup_lz="LZ-01"),
        exit_code=2,
    )
    assert no_patient == "patient_count_required"
    assert zone_cli.ok("heli", "flight-list") == []


def test_flight_overweight_at_dropoff_only(cli: Cli) -> None:
    _landing_zone(cli, "LZ-BIG", max_weight_kg="9000")
    _landing_zone(cli, "LZ-SMALL", max_weight_kg="4000", surface="gravel")
    _flight(cli, pickup_lz="LZ-BIG", dropoff_lz="LZ-SMALL", aircraft_weight_kg="4500")
    refused = cli.error("heli", "flight-advance", "FL-01", "approved")
    assert refused == "landing_zone_overweight"
    assert cli.ok("heli", "flight-show", "FL-01")["status"] == "requested"
    _flight(cli, "FL-02", pickup_lz="LZ-BIG", dropoff_lz="LZ-BIG", aircraft_weight_kg="4500")
    approved = cli.ok("heli", "flight-advance", "FL-02", "approved")
    assert approved["status"] == "approved"
    summary = answer(cli, 1, "heli", "summary")
    assert summary["flights_by_status"] == {"requested": 1, "approved": 1}
    assert summary["landing_zones_by_status"] == {"active": 2}
    assert summary["legs_by_kind"] == {}


def test_leg_window_and_load_validation(cli: Cli) -> None:
    _launched(cli)
    assert _leg_refusal(cli, started_at="2999-01-01T10:00:00") == "date_in_future"
    assert _leg_refusal(cli, ended_at="2026-01-10T09:00:00") == "leg_window_invalid"
    assert _leg_refusal(cli, load_kg="271") == "leg_load_exceeded"
    at_limit = cli.ok(
        "heli",
        "leg-add",
        *flags(
            flight="FL-01",
            kind="hoist",
            started_at="2026-01-10T10:00:00",
            ended_at="2026-01-10T10:20:00",
            load_kg="270",
        ),
    )
    assert at_limit["load_kg"] == 270
    assert at_limit["ended_at"] == "2026-01-10T10:20:00"


def test_leg_open_close_cycle(cli: Cli) -> None:
    _launched(cli)
    no_open = cli.error("heli", "leg-close", "--flight", "FL-01")
    assert no_open == "flight_leg_not_open"
    opened = cli.ok(
        "heli",
        "leg-add",
        *flags(flight="FL-01", kind="landing", started_at="2026-01-10T11:00:00"),
    )
    assert opened["ended_at"] is None
    second_open = cli.error(
        "heli",
        "leg-add",
        *flags(flight="FL-01", kind="hover", started_at="2026-01-10T11:10:00"),
    )
    assert second_open == "flight_leg_open"
    early_close = cli.error(
        "heli",
        "leg-close",
        *flags(flight="FL-01", ended_at="2026-01-10T10:59:00"),
        exit_code=2,
    )
    assert early_close == "leg_window_invalid"
    closed = cli.ok("heli", "leg-close", *flags(flight="FL-01", ended_at="2026-01-10T11:30:00"))
    assert closed["id"] == opened["id"]
    assert closed["ended_at"] == "2026-01-10T11:30:00"
    legs = cli.ok("heli", "leg-list", "--flight", "FL-01")
    assert [leg["kind"] for leg in legs] == ["landing"]
    completed = cli.ok("heli", "flight-advance", "FL-01", "completed")
    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None
