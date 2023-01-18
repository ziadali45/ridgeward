"""Shared seed builders for the facility test suites.

All dates sit in early 2026, safely in the past, and every report is
pinned with an explicit ``--as-of`` so ages and overdue counts are
exact. Money figures are chosen so variance and spend arithmetic can
be asserted to the cent and the basis point.
"""

from __future__ import annotations

from conftest import Cli, area_helpers, coded_seed, flag_values, flags, seed_member, seed_zone

fac_ok, _, fac_ans, fac_err = area_helpers("facility")


def seed_base(cli: Cli) -> None:
    """Zone T-01, lead M-01, lodge LODGE-01 and patrol hut HUT-01."""
    seed_zone(cli)
    seed_member(cli, "M-01", role="lead", certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    add_facility(cli, "LODGE-01", name="Main Lodge", kind="lodge", capacity="120", zone="T-01")
    add_facility(cli, "HUT-01", name="Summit Hut", kind="patrol_hut", capacity="8")


add_facility = coded_seed(
    "facility",
    "add",
    None,
    name="Facility {code}",
    kind="storage",
    opened_on="2020-01-01",
)


add_system = coded_seed(
    "facility",
    "system-add",
    "HEAT-01",
    facility="LODGE-01",
    kind="heating",
    installed_on="2025-01-01",
    service_interval_days="90",
)


add_contractor = coded_seed(
    "facility",
    "contractor-add",
    "CON-01",
    name="Contractor {code}",
    trade="hvac",
    insurance_expires_on="2027-01-01",
    email="crew@example.com",
)


add_work = coded_seed(
    "facility",
    "work-add",
    "WO-01",
    facility="LODGE-01",
    title="Work {code}",
    category="repair",
    requested_by="M-01",
    opened_on="2026-01-01",
    due_on="2026-01-20",
    estimated_cost_cents="100000",
)


_INSPECTION_DEFAULTS = {
    "facility": "LODGE-01",
    "inspector": "M-01",
    "on_date": "2026-01-05",
    "kind": "general",
    "result": "pass",
    "next_due_on": "2026-07-05",
}


def record_inspection(cli: Cli, code: str = "INS-01", **overrides: str | None) -> object:
    values: dict[str, str | bool | None] = {**_INSPECTION_DEFAULTS, **overrides}
    return fac_ok(cli, "inspection-record", code, *flags(**values))


def service(cli: Cli, system: str, on: str, result: str, **extra: str) -> object:
    values = flag_values(
        extra,
        system=system,
        on_date=on,
        result=result,
        member="M-01",
    )
    return fac_ok(cli, "service-record", *flags(**values))


def _seeded_error(
    cli: Cli, leaf: str, code: str, defaults: dict, overrides: dict, exit_code: int
) -> str:
    values: dict[str, str | bool | None] = {**defaults, **overrides}
    return fac_err(cli, leaf, code, *flags(**values), exit_code=exit_code)


_WORK_DEFAULTS = {
    "facility": "LODGE-01",
    "title": "Fix it",
    "category": "repair",
    "requested_by": "M-01",
    "opened_on": "2026-01-01",
    "due_on": "2026-01-20",
}


def work_error(
    cli: Cli, code: str = "WO-01", *, exit_code: int = 1, **overrides: str | None
) -> str:
    return _seeded_error(cli, "work-add", code, _WORK_DEFAULTS, overrides, exit_code)


def advance(cli: Cli, code: str, status: str, **extra: str) -> object:
    return fac_ok(cli, "work-advance", code, *flags(status=status, **extra))


def advance_error(cli: Cli, code: str, status: str, *, exit_code: int = 1, **extra: str) -> str:
    return fac_err(cli, "work-advance", code, *flags(status=status, **extra), exit_code=exit_code)


def complete(cli: Cli, code: str, actual: str, on: str = "2026-01-15") -> object:
    return advance(
        cli, code, "done", actual_cost_cents=actual, completion_note="Finished", completed_on=on
    )


_SERVICE_DEFAULTS = {
    "system": "HEAT-01",
    "result": "passed",
    "on_date": "2026-01-10",
    "member": "M-01",
}


def service_error(cli: Cli, *, exit_code: int = 2, **overrides: str | None) -> str:
    values: dict[str, str | bool | None] = {**_SERVICE_DEFAULTS, **overrides}
    return fac_err(cli, "service-record", *flags(**values), exit_code=exit_code)


_SYSTEM_DEFAULTS = {
    "facility": "LODGE-01",
    "kind": "water",
    "installed_on": "2025-01-01",
    "service_interval_days": "30",
}


def system_error(cli: Cli, code: str, *, exit_code: int = 1, **overrides: str | None) -> str:
    return _seeded_error(cli, "system-add", code, _SYSTEM_DEFAULTS, overrides, exit_code)


def inspection_error(
    cli: Cli, code: str = "INS-01", *, exit_code: int = 2, **overrides: str | None
) -> str:
    return _seeded_error(cli, "inspection-record", code, _INSPECTION_DEFAULTS, overrides, exit_code)


_CONTRACTOR_DEFAULTS = {
    "name": "Bad Co",
    "trade": "general",
    "insurance_expires_on": "2027-01-01",
    "email": "crew@example.com",
}


def contractor_error(cli: Cli, code: str, *, exit_code: int = 2, **overrides: str | None) -> str:
    return _seeded_error(cli, "contractor-add", code, _CONTRACTOR_DEFAULTS, overrides, exit_code)
