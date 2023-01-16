"""Shared seed builders for the fleet workshop test suites.

The base yard has one snowcat at exactly 12,000 km and 2,000
engine hours and one snowmobile at 3,000 km and 400 hours, plus a
lead member who inspects and operates. Figures are round so
interval, consumption, and wear arithmetic is checkable by hand:
a 250-hour oil interval from 2,000 hours falls due at 2,250.
"""

from __future__ import annotations

from cli_support import (
    Cli,
    coded_seed,
    day_offset,
    flags,
    leaf_helpers,
    seed_member,
    validation_error,
)

TODAY = day_offset(0)
YESTERDAY = day_offset(-1)

seed_vehicle = coded_seed(
    "fleet",
    "vehicle-add",
    "CAT-01",
    name="Vehicle {code}",
    kind="snowcat",
    odometer_km="12000",
    engine_hours="2000",
)


def seed_fleet_base(cli: Cli) -> None:
    """Snowcat, snowmobile, and the lead member, nothing else."""
    seed_vehicle(cli, name="Big Cat")
    seed_vehicle(
        cli, "SM-01", name="Patrol Sled", kind="snowmobile", odometer_km="3000", engine_hours="400"
    )
    seed_member(cli)


def reading(cli: Cli, code: str = "CAT-01", **overrides: str) -> object:
    return cli.ok("fleet", "vehicle-reading", code, *flags(**overrides))


leaf_ok, leaf_error, leaf_answer = leaf_helpers("fleet")
leaf_validation_error = validation_error(leaf_error)
err = leaf_error
ok = leaf_ok
answer = leaf_answer

seed_schedule = coded_seed(
    "fleet", "service-add", "SVC-OIL", vehicle="CAT-01", kind="engine_oil", interval_hours="250"
)

seed_work = coded_seed(
    "fleet",
    "work-add",
    "WO-01",
    vehicle="CAT-01",
    priority="high",
    fault="Hydraulic hose weeping at the blade ram",
)

seed_inspection = coded_seed(
    "fleet", "inspection-add", "INSP-01", vehicle="CAT-01", inspector="M-01", inspected_on=TODAY
)

CHECK_ITEMS = (
    "lights",
    "brakes",
    "steering",
    "tracks_or_tyres",
    "fluid_levels",
    "leaks",
    "safety_equipment",
    "radio",
    "blade_or_groomer",
    "cab_glass",
)


def record_items(cli: Cli, code: str = "INSP-01", **results: str) -> None:
    """Record every daily-check item; overrides map item to result:severity."""
    for item in CHECK_ITEMS:
        spec = results.get(item, "pass")
        result, _, severity = spec.partition(":")
        leaf_ok(
            cli, "inspection-item-add", code, item=item, result=result, severity=severity or "none"
        )


seed_licence = coded_seed(
    "fleet",
    "licence-add",
    "LIC-01",
    member="M-01",
    vehicle_kind="snowcat",
    licence_number="CAT-2025-001",
    issued_on="2025-01-01",
    expires_on="2027-12-31",
)

seed_assignment = coded_seed(
    "fleet",
    "operator-assign",
    "ASN-01",
    vehicle="CAT-01",
    member="M-01",
    purpose="Morning groom",
    starts_at=f"{TODAY}T06:00",
    ends_at=f"{TODAY}T14:00",
)


def assign_error(cli: Cli, expected: str, code: str = "ASN-01", **overrides: str) -> None:
    """An operator-assign refusal with the standard cat window."""
    window = {
        "vehicle": "CAT-01",
        "member": "M-01",
        "starts_at": f"{TODAY}T06:00",
        "ends_at": f"{TODAY}T14:00",
        **overrides,
    }
    leaf_error(
        cli,
        expected,
        "operator-assign",
        code,
        exit_code=2 if expected.endswith("_backwards") else 1,
        **window,
    )


def labour(cli: Cli, code: str = "WO-01", **overrides: str) -> object:
    """Ninety member minutes at 12000 cents/hour unless overridden."""
    line = {
        "minutes": "90",
        "rate_cents_per_hour": "12000",
        "member": "M-01",
        "worked_on": TODAY,
        **overrides,
    }
    return leaf_ok(cli, "work-labour-add", code, **line)


def refusals(
    cli: Cli, rows: tuple[tuple[str, str, str | None, dict[str, str | bool]], ...]
) -> None:
    """Table-driven refusals: (error code, leaf, record code, flags).

    Validation codes exit 2 and conflicts exit 1, matching the
    error taxonomy; the row states only what differs per case.
    """
    validation = {
        "assignment_window_backwards",
        "baseline_ahead",
        "date_in_future",
        "engine_hours_backwards",
        "labour_before_open",
        "licence_window_backwards",
        "mechanic_required",
        "no_changes",
        "odometer_backwards",
        "reading_required",
        "service_interval_required",
        "severity_not_allowed",
        "severity_required",
        "window_backwards",
    }
    for expected, leaf, code, values in rows:
        err(cli, expected, leaf, code, exit_code=2 if expected in validation else 1, **values)
