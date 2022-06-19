"""Shared seed builders for the snowmaking test suites.

Every scenario starts from the same hill: trail zone T-01, lead
member M-01, fan gun GUN-01 rated 400 litres/minute, and reservoir
SRC-01 holding 800,000 of 1,000,000 litres refilling at 500
litres/minute. All dates sit in January 2026 or earlier.
"""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("snowmaking", leaf, code, *flags(**{**defaults, **overrides}))


def seed_gun(cli: Cli, code: str = "GUN-01", **overrides: str | None) -> object:
    defaults = {
        "zone": "T-01",
        "name": f"Gun {code}",
        "kind": "fan",
        "rated_flow_lpm": "400",
        "installed_on": "2025-11-01",
    }
    return _seed(cli, "gun-add", code, defaults, overrides)


def seed_source(cli: Cli, code: str = "SRC-01", **overrides: str | None) -> object:
    defaults = {
        "name": f"Source {code}",
        "capacity_litres": "1000000",
        "level_litres": "800000",
        "refill_lpm": "500",
    }
    return _seed(cli, "source-add", code, defaults, overrides)


def seed_window(cli: Cli, code: str = "WIN-01", **overrides: str | None) -> object:
    defaults = {
        "starts_at": "2026-01-10T20:00",
        "ends_at": "2026-01-11T06:00",
        "wet_bulb_c_x10": "-45",
        "wind_kmh": "12",
    }
    return _seed(cli, "window-add", code, defaults, overrides)


def seed_snow_base(cli: Cli) -> None:
    """Zone, member, gun GUN-01, and source SRC-01, nothing else."""
    seed_zone(cli)
    seed_member(cli)
    seed_gun(cli)
    seed_source(cli)


def snow_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One snowmaking command must fail with exactly this stable code."""
    assert cli.error("snowmaking", *args, exit_code=exit_code) == expected


def record_run(cli: Cli, code: str = "RUN-01", **overrides: str | None) -> object:
    """A completed four-hour run: 96,000 litres at exactly rated flow."""
    defaults = {
        "gun": "GUN-01",
        "source": "SRC-01",
        "operator": "M-01",
        "started_at": "2026-01-10T22:00",
        "ended_at": "2026-01-11T02:00",
        "wet_bulb_c_x10": "-45",
        "water_litres": "96000",
        "energy_kwh_x10": "4800",
        "snow_depth_cm": "12",
    }
    return _seed(cli, "run-record", code, defaults, overrides)


def plan_run(cli: Cli, code: str = "RUN-01", **overrides: str | None) -> object:
    defaults = {
        "gun": "GUN-01",
        "source": "SRC-01",
        "operator": "M-01",
        "starts_at": "2026-01-10T22:00",
        "ends_at": "2026-01-11T02:00",
    }
    return _seed(cli, "run-plan", code, defaults, overrides)


def seed_service(cli: Cli, code: str = "SVC-01", **overrides: str | None) -> object:
    defaults = {
        "gun": "GUN-01",
        "title": f"Service {code}",
        "priority": "normal",
        "opened_on": "2026-01-05",
        "due_on": "2026-01-20",
    }
    return _seed(cli, "service-add", code, defaults, overrides)
