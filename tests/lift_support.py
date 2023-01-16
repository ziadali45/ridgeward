"""Shared seed builders for the lift-operations test suites.

Every scenario starts on the same hill in January 2026: trail zone
T-01, lead member M-01, second member M-02, and chairlift LIFT-01
(2,400 people/hour, 1,800 m long, 450 m vertical, 90 carriers, wind
limit 55 km/h). A lift that may open additionally has a passing
monthly inspection on 2026-01-01 (due 2026-01-31) and, per day, a
passing pre-operation check.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, coded_seed, flag_values, flags, seed_member, seed_zone

ITEMS = (
    "cable",
    "brakes",
    "grips",
    "towers",
    "loading_area",
    "unloading_area",
    "signage",
    "communication",
)


def results(*failed: str) -> str:
    """A full checklist answer string with the named items failing."""
    return ",".join(f"{item}:{'fail' if item in failed else 'pass'}" for item in ITEMS)


def fields(payload: object, *names: str) -> dict[str, object]:
    """Exact subset of a record dict, for whole-dict comparison."""
    assert isinstance(payload, dict), payload
    return {name: payload[name] for name in names}


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("lift", leaf, code, *flags(**{**defaults, **overrides}))


seed_lift = coded_seed(
    "lift",
    "lift-add",
    "LIFT-01",
    zone="T-01",
    name="Lift {code}",
    kind="chairlift",
    capacity_per_hour="2400",
    length_m="1800",
    vertical_m="450",
    carriers="90",
    wind_limit_kmh="55",
    installed_on="2015-06-01",
)


# The exact LIFT-01 register fields every lift scenario starts from;
# show/export tests extend this with their own derived fields.
LIFT_REGISTER: dict[str, object] = {
    "code": "LIFT-01",
    "zone_code": "T-01",
    "name": "Lift LIFT-01",
    "kind": "chairlift",
    "status": "standby",
    "capacity_per_hour": 2400,
    "length_m": 1800,
    "vertical_m": 450,
    "carriers": 90,
    "wind_limit_kmh": 55,
    "installed_on": "2015-06-01",
}


def seed_tbar(cli: Cli, code: str) -> object:
    """The small idle T-bar: 30 carriers, 900/hour, 600 m, 120 m vertical."""
    return seed_lift(
        cli,
        code,
        kind="tbar",
        carriers="30",
        capacity_per_hour="900",
        length_m="600",
        vertical_m="120",
    )


def seed_lift_base(cli: Cli) -> None:
    """Zone, two members, and LIFT-01 in standby, nothing else."""
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    seed_lift(cli)


def inspect(
    cli: Cli,
    *,
    lift: str = "LIFT-01",
    kind: str = "monthly",
    result: str = "pass",
    on: str = "2026-01-01",
    at: str | None = None,
) -> object:
    values = flag_values(
        lift=lift,
        inspector="M-01",
        kind=kind,
        result=result,
        inspected_on=on,
        at=at,
    )
    return cli.ok("lift", "inspection-record", *flags(**values))


def check(
    cli: Cli,
    *,
    lift: str = "LIFT-01",
    at: str = "2026-01-10T07:30",
    failed: tuple[str, ...] = (),
    checker: str = "M-01",
) -> object:
    values = flag_values(
        lift=lift,
        checker=checker,
        results=results(*failed),
        checked_at=at,
    )
    return cli.ok("lift", "check-record", *flags(**values))


def defect(
    cli: Cli,
    code: str = "DEF-01",
    *,
    lift: str = "LIFT-01",
    severity: str = "normal",
    at: str = "2026-01-10T09:00",
    title: str = "Worn sheave liner",
) -> object:
    values = flag_values(
        lift=lift,
        title=title,
        reported_by="M-02",
        severity=severity,
        reported_at=at,
    )
    return cli.ok("lift", "defect-add", code, *flags(**values))


def open_day(
    cli: Cli,
    *,
    lift: str = "LIFT-01",
    day: str = "2026-01-10",
    at: str = "08:00",
    wind: str | None = None,
) -> object:
    """Check then open one operating day; inspection must already pass."""
    check(cli, lift=lift, at=f"{day}T07:30")
    values = flag_values(
        operator="M-01",
        at=f"{day}T{at}",
        wind_kmh=wind,
    )
    return cli.ok("lift", "open", lift, *flags(**values))


def lift_show(cli: Cli, code: str = "LIFT-01") -> dict[str, object]:
    payload = cli.ok("lift", "lift-show", code)
    assert isinstance(payload, dict)
    return payload


_, lift_error, _, _ = area_helpers("lift")
lift_validation_error = validation_error(lift_error)


def cannot_open(
    cli: Cli, expected: str = "lift_cannot_open", at: str = "2026-01-10T08:00", **extra: str
) -> None:
    """Opening LIFT-01 at that time refuses with exactly this code."""
    lift_error(cli, expected, "open", "LIFT-01", *flags(operator="M-01", at=at, **extra))
