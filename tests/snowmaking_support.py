"""Shared seed builders for the snowmaking test suites.

Every scenario starts from the same hill: trail zone T-01, lead
member M-01, fan gun GUN-01 rated 400 litres/minute, and reservoir
SRC-01 holding 800,000 of 1,000,000 litres refilling at 500
litres/minute. All dates sit in January 2026 or earlier.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, coded_seed, flags, seed_member, seed_zone


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("snowmaking", leaf, code, *flags(**{**defaults, **overrides}))


seed_gun = coded_seed(
    "snowmaking",
    "gun-add",
    "GUN-01",
    zone="T-01",
    name="Gun {code}",
    kind="fan",
    rated_flow_lpm="400",
    installed_on="2025-11-01",
)


seed_source = coded_seed(
    "snowmaking",
    "source-add",
    "SRC-01",
    name="Source {code}",
    capacity_litres="1000000",
    level_litres="800000",
    refill_lpm="500",
)


seed_window = coded_seed(
    "snowmaking",
    "window-add",
    "WIN-01",
    starts_at="2026-01-10T20:00",
    ends_at="2026-01-11T06:00",
    wet_bulb_c_x10="-45",
    wind_kmh="12",
)


def seed_snow_base(cli: Cli) -> None:
    """Zone, member, gun GUN-01, and source SRC-01, nothing else."""
    seed_zone(cli)
    seed_member(cli)
    seed_gun(cli)
    seed_source(cli)


_, snow_error, _, _ = area_helpers("snowmaking")
snow_validation_error = validation_error(snow_error)


# A completed four-hour run: 96,000 litres at exactly rated flow.
record_run = coded_seed(
    "snowmaking",
    "run-record",
    "RUN-01",
    gun="GUN-01",
    source="SRC-01",
    operator="M-01",
    started_at="2026-01-10T22:00",
    ended_at="2026-01-11T02:00",
    wet_bulb_c_x10="-45",
    water_litres="96000",
    energy_kwh_x10="4800",
    snow_depth_cm="12",
)


plan_run = coded_seed(
    "snowmaking",
    "run-plan",
    "RUN-01",
    gun="GUN-01",
    source="SRC-01",
    operator="M-01",
    starts_at="2026-01-10T22:00",
    ends_at="2026-01-11T02:00",
)


seed_service = coded_seed(
    "snowmaking",
    "service-add",
    "SVC-01",
    gun="GUN-01",
    title="Service {code}",
    priority="normal",
    opened_on="2026-01-05",
    due_on="2026-01-20",
)
