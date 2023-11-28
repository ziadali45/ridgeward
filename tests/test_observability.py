"""Health, metrics, structured logging, and container guards."""

import json
from pathlib import Path

import pytest

from conftest import Cli, answer, flags, seed_member
from ridgeward.config import resolve_settings
from ridgeward.errors import ValidationError
from ridgeward.migrations import SCHEMA_VERSION

REPO_ROOT = Path(__file__).parent.parent


def test_health_reports_ok_with_evidence(zone_cli: Cli) -> None:
    payload = answer(zone_cli, 0, "health")
    assert payload["status"] == "ok"
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["supported_schema_version"] == SCHEMA_VERSION
    assert payload["integrity"] == ["ok"]
    assert payload["foreign_key_violations"] == 0
    assert payload["checks"] == {
        "database_exists": True,
        "integrity_ok": True,
        "foreign_keys_ok": True,
        "schema_current": True,
    }


def test_metrics_counts_and_gauges(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", certs=("patrol",))
    zone_cli.ok(
        "incident", "report", "INC-01", *flags(title="Skier down", severity="minor", zone="T-01")
    )
    metrics = zone_cli.ok("metrics")
    assert metrics["table_counts"]["members"] == 1
    assert metrics["table_counts"]["certifications"] == 1
    assert metrics["table_counts"]["zones"] == 1
    assert metrics["table_counts"]["incidents"] == 1
    assert metrics["gauges"] == {
        "open_incidents": 1,
        "active_members": 1,
        "closed_zones": 0,
        "equipment_out_of_service": 0,
        "active_closures": 0,
        "segments_needs_repair": 0,
        "debrief_actions_open": 0,
        "standdowns_active": 0,
        "error_events_7d": 0,
        "error_events_24h": 0,
        "internal_errors_7d": 0,
        "snow_guns_running": 0,
        "facilities_closed": 0,
        "work_orders_open": 0,
        "dogs_operational": 0,
        "lifts_operating": 0,
        "rentals_overdue": 0,
        "passes_active": 0,
        "events_running": 0,
        "venues_open": 0,
        "complaints_open": 0,
        "parking_incidents_open": 0,
        "low_stock_products": 0,
        "tour_weather_holds_today": 0,
        "kids_unnotified_incidents_today": 0,
        "spa_pools_open_without_check": 0,
        "fleet_work_orders_open": 0,
        "fleet_service_overdue": 0,
        "lodge_housekeeping_overdue": 0,
        "banquet_milestones_overdue": 0,
        "loyalty_points_expiring_soon": 0,
        "loyalty_suspended_balance_points": 0,
    }


def test_structured_logging_on_stderr(zone_cli: Cli) -> None:
    code, out, err = zone_cli.run("--log-level", "info", "zone", "list")
    assert code == 0
    assert "T-01" in out
    events = [json.loads(line) for line in err.strip().splitlines()]
    assert [event["event"] for event in events] == ["command_started", "command_finished"]
    assert events[0]["command"] == "zone list"
    assert events[0]["level"] == "info"
    assert events[1]["exit_code"] == 0
    # Default level keeps stderr clean for the JSON error contract.
    assert zone_cli.error("zone", "show", "NOPE-01") == "zone_not_found"


def test_log_level_resolution_and_validation() -> None:
    settings = resolve_settings(None, None, False, {"RIDGEWARD_LOG_LEVEL": "INFO"})
    assert settings.log_level == "info"
    settings = resolve_settings(
        None, None, False, {"RIDGEWARD_LOG_LEVEL": "info"}, log_level="debug"
    )
    assert settings.log_level == "debug"
    with pytest.raises(ValidationError) as excinfo:
        resolve_settings(None, None, False, {"RIDGEWARD_LOG_LEVEL": "verbose"})
    assert excinfo.value.code == "invalid_choice"


def test_container_and_env_example_guards() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER ridgeward" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert '"ridgeward", "health"' in dockerfile
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for key in ("RIDGEWARD_DB", "RIDGEWARD_ACTOR", "RIDGEWARD_LOG_LEVEL"):
        assert key in env_example
    assert "password" not in env_example.lower()
    assert "api_key" not in env_example.lower()


def test_metrics_prometheus_format(zone_cli: Cli) -> None:
    code, out, _ = zone_cli.run("metrics", "--format", "prometheus")
    assert code == 0
    assert "# TYPE ridgeward_table_rows gauge" in out
    assert 'ridgeward_table_rows{table="zones"} 1' in out
    assert "ridgeward_open_incidents 0" in out
    assert "ridgeward_active_members 0" in out
    assert "ridgeward_internal_errors_7d 0" in out


def test_health_carries_error_tracking_evidence(zone_cli: Cli) -> None:
    assert zone_cli.error("member", "show", "M-99") == "member_not_found"
    payload = answer(zone_cli, 0, "health")
    tracking = payload["error_tracking"]
    assert tracking["journal_present"] is True
    assert tracking["events_7d"] == 1
    assert tracking["internal_errors_24h"] == 0
    assert tracking["last_internal_error_at"] is None
