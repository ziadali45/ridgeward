"""Lift register and daily pre-operation checks: exact values."""

from __future__ import annotations

import pytest

import lift_support as ls
from conftest import Cli, answer, flags, seed_member


def test_register_lands_in_standby_with_blockers(lift_cli: Cli) -> None:
    lift = ls.lift_show(lift_cli)
    assert ls.fields(
        lift,
        "code",
        "zone_code",
        "name",
        "kind",
        "status",
        "capacity_per_hour",
        "length_m",
        "vertical_m",
        "carriers",
        "wind_limit_kmh",
        "installed_on",
        "open_defects",
        "open_critical_defects",
        "checks_total",
        "operations_total",
        "inspection_state",
        "open_blockers",
    ) == {
        **ls.LIFT_REGISTER,
        "open_defects": 0,
        "open_critical_defects": 0,
        "checks_total": 0,
        "operations_total": 0,
        "inspection_state": "never",
        "open_blockers": ["no_check_today", "inspection_never"],
    }
    assert lift["defects"] == lift["checks"] == lift["inspections"] == []
    assert lift["operations"] == []


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"capacity_per_hour": "99"}, "out_of_range"),
        ({"capacity_per_hour": "6001"}, "out_of_range"),
        ({"length_m": "19"}, "out_of_range"),
        ({"vertical_m": "1801"}, "vertical_exceeds_length"),
        ({"carriers": "0"}, "out_of_range"),
        ({"wind_limit_kmh": "19"}, "out_of_range"),
        ({"wind_limit_kmh": "121"}, "out_of_range"),
        ({"installed_on": "2999-01-01"}, "date_in_future"),
        ({"zone": "NOPE"}, "zone_not_found"),
    ],
)
def test_register_bounds_refused(zone_cli: Cli, overrides: dict[str, str], code: str) -> None:
    seed_member(zone_cli)
    defaults = {
        "zone": "T-01",
        "name": "Bounds",
        "kind": "gondola",
        "capacity_per_hour": "3000",
        "length_m": "1800",
        "vertical_m": "450",
        "carriers": "40",
        "wind_limit_kmh": "55",
        "installed_on": "2015-06-01",
    }
    ls.lift_error(
        zone_cli,
        code,
        "lift-add",
        "LIFT-09",
        *flags(**{**defaults, **overrides}),
        exit_code=1 if code == "zone_not_found" else 2,
    )


def test_register_duplicate_and_kinds(lift_cli: Cli) -> None:
    ls.lift_error(
        lift_cli,
        "duplicate_lift_code",
        "lift-add",
        "LIFT-01",
        *flags(
            zone="T-01",
            name="Again",
            kind="tbar",
            capacity_per_hour="900",
            length_m="600",
            vertical_m="120",
            carriers="30",
        ),
    )
    carpet = ls.seed_lift(
        lift_cli,
        "CARPET-01",
        kind="magic_carpet",
        capacity_per_hour="1200",
        length_m="120",
        vertical_m="8",
        carriers="1",
        wind_limit_kmh=None,
    )
    assert ls.fields(carpet, "kind", "wind_limit_kmh", "status") == {
        "kind": "magic_carpet",
        "wind_limit_kmh": 60,
        "status": "standby",
    }
    listed = lift_cli.ok("lift", "lift-list", "--kind", "magic_carpet")
    assert isinstance(listed, list) and [row["code"] for row in listed] == ["CARPET-01"]
    found = lift_cli.ok("lift", "lift-list", "--search", "carpet-01")
    assert isinstance(found, list) and len(found) == 1
    ls.lift_error(lift_cli, "lift_not_found", "lift-show", "GHOST-01")


def test_manual_status_never_operating(lift_cli: Cli) -> None:
    ls.lift_error(lift_cli, "invalid_state_transition", "lift-status", "LIFT-01", "operating")
    moved = lift_cli.ok("lift", "lift-status", "LIFT-01", "maintenance")
    assert ls.fields(moved, "status") == {"status": "maintenance"}
    ls.lift_error(lift_cli, "invalid_state_transition", "lift-status", "LIFT-01", "maintenance")
    back = lift_cli.ok("lift", "lift-status", "LIFT-01", "standby")
    assert ls.fields(back, "status") == {"status": "standby"}
    lift_cli.ok("lift", "lift-status", "LIFT-01", "closed")
    retired = lift_cli.ok("lift", "lift-status", "LIFT-01", "retired")
    assert ls.fields(retired, "status") == {"status": "retired"}
    ls.lift_error(lift_cli, "invalid_state_transition", "lift-status", "LIFT-01", "standby")


def test_retire_blocked_by_open_defect(lift_cli: Cli) -> None:
    ls.defect(lift_cli, severity="low")
    ls.lift_error(lift_cli, "lift_has_open_defects", "lift-status", "LIFT-01", "retired")
    lift_cli.ok(
        "lift",
        "defect-advance",
        "DEF-01",
        "resolved",
        *flags(at="2026-01-10T12:00", resolution="Liner replaced"),
    )
    assert ls.fields(lift_cli.ok("lift", "lift-status", "LIFT-01", "retired"), "status") == {
        "status": "retired"
    }


def test_update_corrections_and_freezes(lift_cli: Cli) -> None:
    updated = lift_cli.ok(
        "lift",
        "lift-update",
        "LIFT-01",
        *flags(name="Summit Express", capacity_per_hour="2600", wind_limit_kmh="50"),
    )
    assert ls.fields(updated, "name", "capacity_per_hour", "wind_limit_kmh") == {
        "name": "Summit Express",
        "capacity_per_hour": 2600,
        "wind_limit_kmh": 50,
    }
    ls.lift_error(lift_cli, "no_changes", "lift-update", "LIFT-01", exit_code=2)
    ls.lift_error(
        lift_cli, "no_changes", "lift-update", "LIFT-01", "--wind-limit-kmh", "50", exit_code=2
    )
    ls.lift_error(
        lift_cli, "out_of_range", "lift-update", "LIFT-01", "--carriers", "401", exit_code=2
    )
    lift_cli.ok("lift", "lift-status", "LIFT-01", "retired")
    ls.lift_error(lift_cli, "lift_retired", "lift-update", "LIFT-01", "--name", "Ghost")


def test_check_pass_with_noncritical_failure(lift_cli: Cli) -> None:
    recorded = ls.check(lift_cli, failed=("signage", "communication"))
    assert ls.fields(
        recorded,
        "id",
        "lift_code",
        "checker_code",
        "checked_at",
        "result",
        "critical_failures",
        "failed_items",
    ) == {
        "id": 1,
        "lift_code": "LIFT-01",
        "checker_code": "M-01",
        "checked_at": "2026-01-10T07:30:00",
        "result": "pass",
        "critical_failures": 0,
        "failed_items": 2,
    }
    items = recorded["items"] if isinstance(recorded, dict) else []
    assert [(i["item"], i["critical"], i["result"]) for i in items] == [
        ("cable", True, "pass"),
        ("brakes", True, "pass"),
        ("grips", True, "pass"),
        ("towers", True, "pass"),
        ("loading_area", True, "pass"),
        ("unloading_area", False, "pass"),
        ("signage", False, "fail"),
        ("communication", False, "fail"),
    ]
    assert ls.lift_show(lift_cli)["status"] == "standby"
    shown = lift_cli.ok("lift", "check-show", "1")
    assert ls.fields(shown, "result", "failed_items") == {"result": "pass", "failed_items": 2}
    ls.lift_error(lift_cli, "check_not_found", "check-show", "99")


def test_check_critical_failure_drops_to_maintenance(lift_cli: Cli) -> None:
    ls.inspect(lift_cli)
    recorded = ls.check(lift_cli, failed=("brakes", "signage"))
    assert ls.fields(recorded, "result", "critical_failures", "failed_items") == {
        "result": "fail",
        "critical_failures": 1,
        "failed_items": 2,
    }
    lift = ls.lift_show(lift_cli)
    assert ls.fields(lift, "status", "last_check_result", "checks_total") == {
        "status": "maintenance",
        "last_check_result": "fail",
        "checks_total": 1,
    }
    # A passing recheck does not itself restore standby; the manual
    # move does, and then the day may open on the passing check.
    ls.check(lift_cli, at="2026-01-10T09:15")
    assert ls.lift_show(lift_cli)["status"] == "maintenance"
    lift_cli.ok("lift", "lift-status", "LIFT-01", "standby")
    opened = lift_cli.ok("lift", "open", "LIFT-01", *flags(operator="M-01", at="2026-01-10T09:30"))
    assert ls.fields(opened, "status", "opened_at") == {
        "status": "open",
        "opened_at": "2026-01-10T09:30:00",
    }


@pytest.mark.parametrize(
    "bad",
    [
        "cable:pass,brakes:pass",  # missing items
        ls.results() + ",cable:pass",  # answered twice
        ls.results().replace("cable:pass", "rope:pass"),  # unknown item
        ls.results().replace("cable:pass", "cable:ok"),  # unknown result
        ls.results().replace("cable:pass", "cable"),  # no colon
    ],
)
def test_check_results_must_cover_every_item(lift_cli: Cli, bad: str) -> None:
    ls.lift_error(
        lift_cli,
        "invalid_check_results",
        "check-record",
        *flags(lift="LIFT-01", checker="M-01", results=bad, checked_at="2026-01-10T07:30"),
        exit_code=2,
    )
    assert ls.lift_show(lift_cli)["checks_total"] == 0


def test_check_guards(lift_cli: Cli) -> None:
    ls.lift_error(
        lift_cli,
        "member_not_found",
        "check-record",
        *flags(
            lift="LIFT-01", checker="GHOST", results=ls.results(), checked_at="2026-01-10T07:30"
        ),
    )
    ls.lift_error(
        lift_cli,
        "date_in_future",
        "check-record",
        *flags(lift="LIFT-01", checker="M-01", results=ls.results(), checked_at="2999-01-10T07:30"),
        exit_code=2,
    )
    lift_cli.ok("lift", "lift-status", "LIFT-01", "retired")
    ls.lift_error(
        lift_cli,
        "lift_retired",
        "check-record",
        *flags(lift="LIFT-01", checker="M-01", results=ls.results(), checked_at="2026-01-10T07:30"),
    )


def test_check_list_filters_and_missing(lift_cli: Cli) -> None:
    ls.seed_lift(lift_cli, "LIFT-02", kind="gondola", carriers="40")
    ls.check(lift_cli, at="2026-01-09T07:30")
    ls.check(lift_cli, at="2026-01-10T07:30", failed=("grips",))
    listed = lift_cli.ok("lift", "check-list", "--lift", "LIFT-01", "--result", "fail")
    assert isinstance(listed, list) and len(listed) == 1
    assert ls.fields(listed[0], "checked_at", "critical_failures") == {
        "checked_at": "2026-01-10T07:30:00",
        "critical_failures": 1,
    }
    window = lift_cli.ok("lift", "check-list", "--from-on", "2026-01-09", "--to-on", "2026-01-09")
    assert isinstance(window, list) and len(window) == 1
    ls.lift_error(
        lift_cli,
        "invalid_interval",
        "check-list",
        "--from-on",
        "2026-01-10",
        "--to-on",
        "2026-01-09",
        exit_code=2,
    )
    # LIFT-01 is in maintenance after the failed check and owes no
    # daily check; LIFT-02 in standby does.
    missing = answer(lift_cli, 1, "lift", "checks-missing", "--as-of", "2026-01-10")
    assert missing == [
        {
            "lift_code": "LIFT-02",
            "name": "Lift LIFT-02",
            "status": "standby",
            "zone_code": "T-01",
            "last_check_at": None,
            "last_check_result": None,
            "as_of": "2026-01-10",
        }
    ]
    ls.check(lift_cli, lift="LIFT-02", at="2026-01-10T07:45")
    assert answer(lift_cli, 0, "lift", "checks-missing", "--as-of", "2026-01-10") == []
