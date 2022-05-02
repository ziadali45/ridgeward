"""Targeted exact-behaviour tests for fleet, heli, safety, and radio.

These cover the refusal and filter paths the broader suites leave
thin: retired vehicles, landing zones with open flights, restricted
and retired radio channels, and sign inspections that change status.
Every assertion pins an exact value, error code, or exit code.
"""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone


def _answer(cli: Cli, expected: int, *args: str) -> object:
    """Run a command whose exit code is part of the answer."""
    code, payload, err = cli.json(*args)
    assert code == expected, f"expected exit {expected}, got {code}: {err}"
    return payload


def _vehicle(cli: Cli, code: str = "V-01", **overrides: str) -> object:
    values = {"name": f"Vehicle {code}", "kind": "snowcat", "odometer_km": "12000"}
    values.update(overrides)
    return cli.ok("fleet", "vehicle-add", code, *flags(**values))


def _maintenance(cli: Cli, vehicle: str = "V-01", **overrides: str) -> dict[str, object]:
    values = {"vehicle": vehicle, "kind": "service", "due_on": "2026-02-01"}
    values.update(overrides)
    payload = cli.ok("fleet", "maintenance-schedule", *flags(**values))
    assert isinstance(payload, dict)
    return payload


def _fuel(cli: Cli, vehicle: str = "V-01", **overrides: str) -> object:
    values = {
        "vehicle": vehicle,
        "litres_tenths": "450",
        "odometer_km": "12100",
        "cost_cents": "7200",
        "at": "2026-01-10T08:00:00",
    }
    values.update(overrides)
    return cli.ok("fleet", "fuel-log", *flags(**values))


def _fuel_refusal(cli: Cli, exit_code: int = 2, **overrides: str) -> str:
    values = {
        "vehicle": "V-01",
        "litres_tenths": "100",
        "odometer_km": "12100",
        "cost_cents": "900",
        "at": "2026-01-10T08:00:00",
    }
    values.update(overrides)
    return cli.error("fleet", "fuel-log", *flags(**values), exit_code=exit_code)


def _incident(cli: Cli, code: str = "INC-01") -> object:
    return cli.ok(
        "incident",
        "report",
        code,
        *flags(title="Skier down", severity="minor", zone="T-01"),
    )


def test_retired_vehicle_refuses_everything(cli: Cli) -> None:
    _vehicle(cli)
    retired = cli.ok("fleet", "vehicle-status", "V-01", "retired")
    assert retired["status"] == "retired"
    assert cli.error("fleet", "vehicle-status", "V-01", "in_service") == "vehicle_retired"
    assert cli.error("fleet", "vehicle-status", "V-01", "maintenance") == "vehicle_retired"
    assert cli.error("fleet", "vehicle-status", "V-01", "retired", exit_code=2) == "no_changes"
    schedule = cli.error(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="V-01", kind="repair", due_on="2026-03-01"),
    )
    assert schedule == "vehicle_retired"
    assert _fuel_refusal(cli, exit_code=1) == "vehicle_retired"
    shown = cli.ok("fleet", "vehicle-show", "V-01")
    assert shown["odometer_km"] == 12000
    assert cli.ok("fleet", "maintenance-list", "--vehicle", "V-01") == []


def test_vehicle_status_and_list_filters(cli: Cli) -> None:
    _vehicle(cli, "V-01")
    _vehicle(cli, "V-02", kind="truck", odometer_km="80000")
    _vehicle(cli, "V-03", kind="snowmobile", odometer_km="3000")
    assert cli.error("fleet", "vehicle-status", "V-01", "in_service", exit_code=2) == "no_changes"
    cli.ok("fleet", "vehicle-status", "V-02", "maintenance")
    cli.ok("fleet", "vehicle-status", "V-03", "out_of_service")
    in_service = cli.ok("fleet", "vehicle-list", "--status", "in_service")
    assert [row["code"] for row in in_service] == ["V-01"]
    trucks = cli.ok("fleet", "vehicle-list", "--kind", "truck")
    assert [row["code"] for row in trucks] == ["V-02"]
    assert trucks[0]["status"] == "maintenance"
    both = cli.ok("fleet", "vehicle-list", "--status", "maintenance", "--kind", "snowcat")
    assert both == []
    assert cli.error("fleet", "vehicle-show", "V-99") == "vehicle_not_found"


def test_maintenance_schedule_validation(cli: Cli) -> None:
    _vehicle(cli)
    no_due = cli.error(
        "fleet", "maintenance-schedule", *flags(vehicle="V-01", kind="service"), exit_code=2
    )
    assert no_due == "maintenance_due_required"
    behind = cli.error(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="V-01", kind="track", due_odometer_km="11999"),
        exit_code=2,
    )
    assert behind == "due_odometer_behind"
    at_current = _maintenance(cli, kind="track", due_on=None, due_odometer_km="12000")
    assert at_current["due_odometer_km"] == 12000
    assert at_current["due_on"] is None
    assert at_current["status"] == "scheduled"
    ghost = cli.error(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="V-99", kind="service", due_on="2026-02-01"),
    )
    assert ghost == "vehicle_not_found"


def test_maintenance_list_filters_and_due_flags(cli: Cli) -> None:
    _vehicle(cli, "V-01")
    _vehicle(cli, "V-02", kind="truck", odometer_km="50000")
    overdue_by_date = _maintenance(cli, due_on="2020-01-01")
    _maintenance(cli, "V-02", kind="inspection", due_on="2999-01-01")
    by_odometer = _maintenance(cli, kind="hydraulics", due_on=None, due_odometer_km="12000")
    mine = cli.ok("fleet", "maintenance-list", "--vehicle", "V-01")
    assert [row["id"] for row in mine] == [overdue_by_date["id"], by_odometer["id"]]
    scheduled = cli.ok("fleet", "maintenance-list", "--status", "scheduled")
    assert len(scheduled) == 3
    assert cli.ok("fleet", "maintenance-list", "--status", "completed") == []
    due = _answer(cli, 1, "fleet", "maintenance-due", "--within-days", "0")
    assert [row["id"] for row in due] == [overdue_by_date["id"], by_odometer["id"]]
    assert due[0]["overdue"] is True
    assert due[0]["vehicle_code"] == "V-01"
    assert due[1]["overdue"] is True
    assert due[1]["kind"] == "hydraulics"


def test_complete_maintenance_paths(cli: Cli) -> None:
    _vehicle(cli)
    record = _maintenance(cli)
    missing = cli.error("fleet", "maintenance-complete", "999", "--cost-cents", "1000")
    assert missing == "maintenance_not_found"
    future = cli.error(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        *flags(cost_cents="1000", completed_on="2999-01-01"),
        exit_code=2,
    )
    assert future == "date_in_future"
    backwards = cli.error(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        *flags(cost_cents="1000", completed_on="2026-01-20", odometer_km="11900"),
        exit_code=2,
    )
    assert backwards == "odometer_backwards"
    # Completing without an odometer leaves the vehicle reading untouched.
    done = cli.ok(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        *flags(cost_cents="45000", completed_on="2026-01-20"),
    )
    assert done["status"] == "completed"
    assert done["completed_on"] == "2026-01-20"
    assert done["cost_cents"] == 45000
    assert cli.ok("fleet", "vehicle-show", "V-01")["odometer_km"] == 12000
    again = cli.error("fleet", "maintenance-complete", str(record["id"]), "--cost-cents", "1")
    assert again == "maintenance_not_scheduled"
    second = _maintenance(cli, kind="safety_check", due_on="2026-03-01")
    cli.ok(
        "fleet",
        "maintenance-complete",
        str(second["id"]),
        *flags(cost_cents="5000", completed_on="2026-02-15", odometer_km="12500"),
    )
    assert cli.ok("fleet", "vehicle-show", "V-01")["odometer_km"] == 12500


def test_fuel_log_validation_and_summary(cli: Cli) -> None:
    _vehicle(cli)
    assert _fuel_refusal(cli, odometer_km="11999") == "odometer_backwards"
    assert _fuel_refusal(cli, at="2999-01-10T08:00:00") == "date_in_future"
    logged = _fuel(cli)
    assert logged["vehicle_code"] == "V-01"
    assert logged["litres_tenths"] == 450
    assert logged["cost_cents"] == 7200
    assert logged["odometer_km"] == 12100
    _fuel(
        cli, litres_tenths="300", odometer_km="12300", cost_cents="4800", at="2026-01-12T08:00:00"
    )
    summary = cli.ok("fleet", "summary")
    assert summary["fuel_litres_tenths"] == 750
    assert summary["fuel_cost_cents"] == 12000
    assert summary["vehicles_by_status"] == {"in_service": 1}
    assert summary["maintenance_spend_cents"] == 0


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


def test_flight_terminal_incident_and_medevac_patients(cli: Cli) -> None:
    seed_zone(cli)
    _landing_zone(cli, zone="T-01")
    _incident(cli)
    cli.ok("incident", "advance", "INC-01", "cancelled")
    terminal = cli.error(
        "heli", "flight-add", "FL-01", *flags(kind="rescue", incident="INC-01", pickup_lz="LZ-01")
    )
    assert terminal == "incident_terminal"
    no_patient = cli.error(
        "heli",
        "flight-add",
        "FL-02",
        *flags(kind="medevac", patient_count="0", pickup_lz="LZ-01"),
        exit_code=2,
    )
    assert no_patient == "patient_count_required"
    assert cli.ok("heli", "flight-list") == []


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
    summary = _answer(cli, 1, "heli", "summary")
    assert summary["flights_by_status"] == {"requested": 1, "approved": 1}
    assert summary["landing_zones_by_status"] == {"active": 2}
    assert summary["legs_by_kind"] == {}


def _launched(cli: Cli, code: str = "FL-01") -> None:
    _landing_zone(cli)
    _flight(cli, code)
    cli.ok("heli", "flight-advance", code, "approved")
    cli.ok("heli", "flight-advance", code, "launched")


def _leg_refusal(cli: Cli, **overrides: str) -> str:
    values = {"flight": "FL-01", "kind": "hoist", "started_at": "2026-01-10T10:00:00"}
    values.update(overrides)
    return cli.error("heli", "leg-add", *flags(**values), exit_code=2)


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


def _channel(cli: Cli, code: str = "CH-01", **overrides: str) -> object:
    values = {"name": f"Channel {code}", "frequency": "146.520"}
    values.update(overrides)
    return cli.ok("radio", "channel-add", code, *flags(**values))


def _message(cli: Cli, exit_code: int = 0, **overrides: str) -> object:
    values = {
        "channel": "CH-01",
        "from_call": "Summit",
        "to_call": "Base",
        "message": "All clear on the ridge",
        "at": "2026-01-10T09:00:00",
    }
    values.update(overrides)
    return _answer(cli, exit_code, "radio", "log-add", *flags(**values))


def _message_refusal(cli: Cli, exit_code: int = 2, **overrides: str) -> str:
    values = {
        "channel": "CH-01",
        "from_call": "Summit",
        "to_call": "Base",
        "message": "Refused traffic",
        "at": "2026-01-10T09:00:00",
    }
    values.update(overrides)
    return cli.error("radio", "log-add", *flags(**values), exit_code=exit_code)


def test_channel_status_filters_and_no_changes(cli: Cli) -> None:
    _channel(cli, "CH-01")
    _channel(cli, "CH-02", frequency="147.100", purpose="emergency", status="restricted")
    _channel(cli, "CH-03", frequency="148.250", purpose="lift")
    assert cli.error("radio", "channel-status", "CH-01", "active", exit_code=2) == "no_changes"
    restricted = cli.ok("radio", "channel-list", "--status", "restricted")
    assert [row["code"] for row in restricted] == ["CH-02"]
    lift = cli.ok("radio", "channel-list", "--purpose", "lift")
    assert [row["code"] for row in lift] == ["CH-03"]
    assert lift[0]["frequency"] == "148.250"
    patrol_active = cli.ok("radio", "channel-list", "--status", "active", "--purpose", "patrol")
    assert [row["code"] for row in patrol_active] == ["CH-01"]
    retired = cli.ok("radio", "channel-status", "CH-03", "retired")
    assert retired["status"] == "retired"


def test_retired_and_restricted_channel_traffic(cli: Cli) -> None:
    seed_zone(cli)
    _incident(cli)
    _channel(cli, "CH-01", status="restricted", purpose="emergency")
    _channel(cli, "CH-02", frequency="147.100")
    cli.ok("radio", "channel-status", "CH-02", "retired")
    routine = _message_refusal(cli, exit_code=1, message="Routine check")
    assert routine == "channel_restricted"
    emergency = _message(
        cli, exit_code=1, kind="emergency", incident="INC-01", message="Need a toboggan"
    )
    assert emergency["kind"] == "emergency"
    assert emergency["incident_code"] == "INC-01"
    retired_log = _message_refusal(
        cli, exit_code=1, channel="CH-02", message="Anyone there", at="2026-01-10T09:05:00"
    )
    assert retired_log == "channel_retired"
    seed_member(cli, "M-01", certs=())
    retired_check = cli.error(
        "radio",
        "check-add",
        *flags(channel="CH-02", member="M-01", result="clear", at="2026-01-10T09:10:00"),
    )
    assert retired_check == "channel_retired"


def test_radio_log_validation(cli: Cli) -> None:
    _channel(cli)
    assert _message_refusal(cli, to_call="summit") == "radio_self_call"
    assert _message_refusal(cli, at="2999-01-10T09:00:00") == "date_in_future"
    assert _message_refusal(cli, kind="medical") == "incident_required"
    assert cli.ok("radio", "log-list", "--channel", "CH-01") == []


def test_radio_log_and_check_filters(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())
    _incident(cli)
    _channel(cli, "CH-01")
    _channel(cli, "CH-02", frequency="147.100", purpose="dispatch")
    _message(cli, message="First routine")
    _message(cli, channel="CH-02", message="Dispatch copy", at="2026-01-10T09:05:00")
    _message(
        cli,
        exit_code=1,
        kind="emergency",
        incident="INC-01",
        message="Need help",
        at="2026-01-10T09:10:00",
    )
    by_channel = cli.ok("radio", "log-list", "--channel", "CH-02")
    assert [row["message"] for row in by_channel] == ["Dispatch copy"]
    by_incident = cli.ok("radio", "log-list", "--incident", "INC-01")
    assert [row["message"] for row in by_incident] == ["Need help"]
    by_kind = cli.ok("radio", "log-list", "--kind", "routine")
    assert [row["message"] for row in by_kind] == ["First routine", "Dispatch copy"]
    limited = cli.ok("radio", "log-list", "--limit", "2")
    assert [row["message"] for row in limited] == ["First routine", "Dispatch copy"]
    cli.ok(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-01",
            result="clear",
            location="Summit",
            at="2026-01-10T08:00:00",
        ),
    )
    cli.ok(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-02",
            result="weak",
            location="Cirque",
            at="2026-01-10T08:30:00",
        ),
    )
    mine = cli.ok("radio", "check-list", "--member", "M-01")
    assert len(mine) == 1
    assert mine[0]["result"] == "clear"
    assert mine[0]["location"] == "Summit"
    weak = cli.ok("radio", "check-list", "--result", "weak")
    assert [row["member_code"] for row in weak] == ["M-02"]
    future_check = cli.error(
        "radio",
        "check-add",
        *flags(channel="CH-01", member="M-01", result="clear", at="2999-01-10T08:00:00"),
        exit_code=2,
    )
    assert future_check == "date_in_future"


def test_radio_summary_stale_and_unreachable(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())
    seed_member(cli, "M-03", certs=())
    _channel(cli)
    _message(cli, message="Morning traffic")
    _answer(
        cli,
        1,
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-02",
            result="unreachable",
            location="North bowl",
            at="2026-01-10T08:00:00",
        ),
    )
    summary = _answer(cli, 1, "radio", "summary", "--stale-hours", "12")
    assert summary["traffic_by_kind"] == {"routine": 1}
    # Nobody has a clear check inside the window, so all three are stale.
    assert summary["members_without_clear_check"] == ["M-01", "M-02", "M-03"]
    assert summary["unreachable_members"] == [
        {"member_code": "M-02", "last_unreachable_at": "2026-01-10T08:00:00"}
    ]


def _sign(cli: Cli, code: str = "S-01", **overrides: str) -> object:
    values = {
        "zone": "T-01",
        "kind": "warning",
        "message": "Thin ice ahead",
        "installed_on": "2026-01-01",
        "interval_days": "30",
    }
    values.update(overrides)
    return cli.ok("safety", "sign-add", code, *flags(**values))


def _inspect(cli: Cli, sign: str = "S-01", exit_code: int = 0, **overrides: str) -> object:
    values = {"sign": sign, "condition": "good", "inspected_on": "2026-01-15"}
    values.update(overrides)
    return _answer(cli, exit_code, "safety", "sign-inspect", *flags(**values))


def test_sign_inspection_status_paths(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", certs=())
    sign = _sign(cli)
    assert sign["next_due_on"] == "2026-01-31"
    missing = _inspect(cli, exit_code=1, condition="missing", inspector="M-01", interval_days="45")
    assert missing["sign_status"] == "needs_repair"
    assert missing["inspector_code"] == "M-01"
    assert missing["condition"] == "missing"
    shown = _answer(cli, 1, "safety", "sign-show", "S-01")
    assert shown["status"] == "needs_repair"
    assert shown["last_inspected_on"] == "2026-01-15"
    assert shown["next_due_on"] == "2026-03-01"
    conflict = cli.error(
        "safety",
        "sign-inspect",
        *flags(sign="S-01", condition="damaged", action="repaired", inspected_on="2026-01-16"),
        exit_code=2,
    )
    assert conflict == "inspection_condition_conflict"
    repaired = _inspect(cli, condition="good", action="repaired", inspected_on="2026-01-20")
    assert repaired["sign_status"] == "in_place"
    history = cli.ok("safety", "sign-inspections", "--sign", "S-01")
    assert [row["inspected_on"] for row in history] == ["2026-01-20", "2026-01-15"]
    assert history[1]["inspector_code"] == "M-01"
    assert history[0]["inspector_code"] is None


def test_removed_sign_only_accepts_replacement(cli: Cli) -> None:
    seed_zone(cli)
    _sign(cli)
    removed = _inspect(cli, condition="damaged", action="removed")
    assert removed["sign_status"] == "removed"
    refused = cli.error(
        "safety",
        "sign-inspect",
        *flags(sign="S-01", condition="good", inspected_on="2026-01-16"),
    )
    assert refused == "sign_removed"
    replaced = _inspect(
        cli,
        condition="good",
        action="replaced",
        inspected_on="2026-01-18",
        interval_days="60",
    )
    assert replaced["sign_status"] == "in_place"
    shown = cli.ok("safety", "sign-show", "S-01")
    assert shown["status"] == "in_place"
    assert shown["next_due_on"] == "2026-03-19"
    assert cli.ok("safety", "sign-list", "--status", "removed") == []


def test_sign_overdue_and_summary(cli: Cli) -> None:
    seed_zone(cli)
    _sign(cli, "S-OLD", installed_on="2020-01-01", interval_days="30")
    _sign(
        cli,
        "S-FAR",
        kind="boundary",
        message="Boundary marker",
        installed_on="2026-01-01",
        interval_days="730",
    )
    _inspect(
        cli, "S-FAR", exit_code=1, condition="faded", inspected_on="2026-01-10", interval_days="730"
    )
    overdue = _answer(cli, 1, "safety", "sign-overdue")
    assert [row["code"] for row in overdue] == ["S-OLD"]
    assert overdue[0]["next_due_on"] == "2020-01-31"
    summary = _answer(cli, 1, "safety", "summary")
    assert summary["overdue_inspections"] == ["S-OLD"]
    assert summary["needs_repair"] == ["S-FAR"]
    assert summary["signs_by_status"] == {"in_place": 1, "needs_repair": 1}
    assert summary["campaigns_by_status"] == {}
