"""Lift daily checks: item coverage, critical failures, and guards."""

import pytest

import lift_support as ls
from conftest import Cli, answer, flags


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
    ls.lift_validation_error(
        lift_cli,
        "invalid_check_results",
        "check-record",
        *flags(lift="LIFT-01", checker="M-01", results=bad, checked_at="2026-01-10T07:30"),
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
    ls.lift_validation_error(
        lift_cli,
        "date_in_future",
        "check-record",
        *flags(lift="LIFT-01", checker="M-01", results=ls.results(), checked_at="2999-01-10T07:30"),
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
    ls.lift_validation_error(
        lift_cli,
        "invalid_interval",
        "check-list",
        "--from-on",
        "2026-01-10",
        "--to-on",
        "2026-01-09",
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
