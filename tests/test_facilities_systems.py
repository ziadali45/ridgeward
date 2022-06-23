"""Facilities, building systems, service schedules, critical holds."""

from __future__ import annotations

from conftest import Cli
from facility_support import (
    add_contractor,
    add_facility,
    add_system,
    fac_ans,
    fac_err,
    fac_ok,
    seed_base,
    service,
)


def test_facility_create_show_list_exact(cli: Cli) -> None:
    seed_base(cli)
    lodge = fac_ok(cli, "show", "LODGE-01")
    assert lodge["name"] == "Main Lodge"  # type: ignore[index]
    assert lodge["kind"] == "lodge"  # type: ignore[index]
    assert lodge["zone_code"] == "T-01"  # type: ignore[index]
    assert lodge["capacity"] == 120  # type: ignore[index]
    assert lodge["status"] == "open"  # type: ignore[index]
    assert lodge["opened_on"] == "2020-01-01"  # type: ignore[index]
    hut = fac_ok(cli, "show", "hut-01")
    assert hut["zone_code"] is None  # type: ignore[index]
    listed = fac_ok(cli, "list", "--kind", "patrol_hut")
    assert [row["code"] for row in listed] == ["HUT-01"]  # type: ignore[union-attr]
    searched = fac_ok(cli, "list", "--search", "Main")
    assert [row["code"] for row in searched] == ["LODGE-01"]  # type: ignore[union-attr]
    by_zone = fac_ok(cli, "list", "--zone", "T-01")
    assert [row["code"] for row in by_zone] == ["LODGE-01"]  # type: ignore[union-attr]


def test_facility_duplicate_and_unknown(cli: Cli) -> None:
    seed_base(cli)
    assert fac_err(cli, "add", "LODGE-01", "--name", "Again", "--kind", "lodge") == (
        "duplicate_facility_code"
    )
    assert fac_err(cli, "show", "NOPE-01") == "facility_not_found"
    assert fac_err(cli, "list", "--zone", "NOPE-01") == "zone_not_found"


def test_facility_update_and_status(cli: Cli) -> None:
    seed_base(cli)
    updated = fac_ok(cli, "update", "HUT-01", "--capacity", "12", "--zone", "T-01")
    assert updated["capacity"] == 12  # type: ignore[index]
    assert updated["zone_code"] == "T-01"  # type: ignore[index]
    cleared = fac_ok(cli, "update", "HUT-01", "--clear-zone", "--name", "High Hut")
    assert cleared["zone_code"] is None  # type: ignore[index]
    assert cleared["name"] == "High Hut"  # type: ignore[index]
    assert fac_err(cli, "update", "HUT-01", exit_code=2) == "missing_field"
    assert fac_err(cli, "update", "HUT-01", "--zone", "T-01", "--clear-zone", exit_code=2) == (
        "conflicting_fields"
    )
    restricted = fac_ok(cli, "status", "HUT-01", "restricted", "--reason", "Roof work")
    assert restricted["status"] == "restricted"  # type: ignore[index]
    assert restricted["status_reason"] == "Roof work"  # type: ignore[index]
    assert fac_err(cli, "status", "HUT-01", "restricted", exit_code=2) == "status_unchanged"
    reopened = fac_ok(cli, "status", "HUT-01", "open")
    assert reopened["status"] == "open"  # type: ignore[index]
    assert reopened["status_reason"] == ""  # type: ignore[index]


def test_facility_validation(cli: Cli) -> None:
    seed_base(cli)
    assert (
        fac_err(cli, "add", "X", "--name", "Tiny", "--kind", "lodge", exit_code=2) == "invalid_code"
    )
    future = fac_err(
        cli,
        "add",
        "NEW-01",
        "--name",
        "New",
        "--kind",
        "lodge",
        "--opened-on",
        "2999-01-01",
        exit_code=2,
    )
    assert future == "date_in_future"
    negative = fac_err(
        cli, "add", "NEW-01", "--name", "New", "--kind", "lodge", "--capacity", "-1", exit_code=2
    )
    assert negative == "out_of_range"


def test_system_due_dates_from_install_then_service(cli: Cli) -> None:
    seed_base(cli)
    system = add_system(cli)
    assert system["last_serviced_on"] is None  # type: ignore[index]
    assert system["next_due_on"] == "2025-04-01"  # type: ignore[index]
    assert system["critical"] is True  # type: ignore[index]
    shown = fac_ok(cli, "system-show", "HEAT-01", "--as-of", "2025-03-02")
    assert shown["days_until_due"] == 30  # type: ignore[index]
    assert shown["overdue"] is False  # type: ignore[index]
    done = service(cli, "HEAT-01", "2025-03-15", "passed", cost_cents="45000")
    assert done["last_serviced_on"] == "2025-03-15"  # type: ignore[index]
    assert done["next_due_on"] == "2025-06-13"  # type: ignore[index]
    assert done["cost_cents"] == 45000  # type: ignore[index]
    assert done["facility_status"] == "open"  # type: ignore[index]
    listed = fac_ok(cli, "system-list", "--facility", "LODGE-01", "--as-of", "2025-06-13")
    assert listed[0]["days_until_due"] == 0  # type: ignore[index]
    assert listed[0]["overdue"] is False  # type: ignore[index]


def test_overdue_services_report_exit_1(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    add_system(
        cli, "GEN-01", kind="generator", installed_on="2025-12-01", service_interval_days="30"
    )
    quiet = fac_ans(cli, 0, "service-overdue", "--as-of", "2025-04-01")
    assert quiet == []
    overdue = fac_ans(cli, 1, "service-overdue", "--as-of", "2025-04-11")
    assert [row["code"] for row in overdue] == ["HEAT-01"]  # type: ignore[union-attr]
    assert overdue[0]["days_overdue"] == 10  # type: ignore[index]
    both = fac_ans(cli, 1, "service-overdue", "--as-of", "2026-01-15")
    assert [row["code"] for row in both] == ["HEAT-01", "GEN-01"]  # type: ignore[union-attr]
    assert both[1]["days_overdue"] == 15  # type: ignore[index]
    scoped = fac_ans(cli, 0, "service-overdue", "--facility", "HUT-01", "--as-of", "2026-01-15")
    assert scoped == []


def test_failed_critical_service_restricts_and_pass_restores(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    failed = service(cli, "HEAT-01", "2026-01-10", "failed", cost_cents="12000")
    assert failed["system_status"] == "out_of_service"  # type: ignore[index]
    assert failed["facility_status"] == "restricted"  # type: ignore[index]
    assert failed["next_due_on"] == "2025-04-01"  # type: ignore[index]
    lodge = fac_ok(cli, "show", "LODGE-01")
    assert lodge["status_reason"] == "critical_system_failure"  # type: ignore[index]
    assert fac_err(cli, "status", "LODGE-01", "open") == "facility_critical_hold"
    fixed = service(cli, "HEAT-01", "2026-01-12", "passed", cost_cents="80000")
    assert fixed["facility_status"] == "open"  # type: ignore[index]
    assert fixed["next_due_on"] == "2026-04-12"  # type: ignore[index]
    lodge = fac_ok(cli, "show", "LODGE-01")
    assert lodge["status_reason"] == ""  # type: ignore[index]


def test_failed_noncritical_service_does_not_restrict(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli, "GEN-01", kind="generator")
    add_system(cli, "SEP-01", kind="septic")
    for code in ("GEN-01", "SEP-01"):
        failed = service(cli, code, "2026-01-10", "failed")
        assert failed["facility_status"] == "open"  # type: ignore[index]
        assert failed["system_status"] == "out_of_service"  # type: ignore[index]
    shown = fac_ok(cli, "system-show", "GEN-01", "--as-of", "2026-01-10")
    assert shown["critical"] is False  # type: ignore[index]


def test_two_critical_failures_need_both_fixed(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    add_system(cli, "FIRE-01", kind="fire_alarm")
    service(cli, "HEAT-01", "2026-01-10", "failed")
    service(cli, "FIRE-01", "2026-01-10", "failed")
    one_fixed = service(cli, "HEAT-01", "2026-01-11", "passed")
    assert one_fixed["facility_status"] == "restricted"  # type: ignore[index]
    both_fixed = service(cli, "FIRE-01", "2026-01-12", "passed")
    assert both_fixed["facility_status"] == "open"  # type: ignore[index]


def test_manual_restriction_survives_service_cycle(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    fac_ok(cli, "status", "LODGE-01", "restricted", "--reason", "Renovation")
    service(cli, "HEAT-01", "2026-01-10", "failed")
    fixed = service(cli, "HEAT-01", "2026-01-12", "passed")
    assert fixed["facility_status"] == "restricted"  # type: ignore[index]
    lodge = fac_ok(cli, "show", "LODGE-01")
    assert lodge["status_reason"] == "Renovation"  # type: ignore[index]


def test_system_created_out_of_service_restricts(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli, status="out_of_service")
    lodge = fac_ok(cli, "show", "LODGE-01")
    assert lodge["status"] == "restricted"  # type: ignore[index]
    add_system(cli, "GEN-01", facility="HUT-01", kind="generator", status="out_of_service")
    hut = fac_ok(cli, "show", "HUT-01")
    assert hut["status"] == "open"  # type: ignore[index]


def test_service_actor_rules(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    add_contractor(cli)
    neither = fac_err(
        cli,
        "service-record",
        "--system",
        "HEAT-01",
        "--result",
        "passed",
        "--on-date",
        "2026-01-10",
        exit_code=2,
    )
    assert neither == "conflicting_fields"
    both = fac_err(
        cli,
        "service-record",
        "--system",
        "HEAT-01",
        "--result",
        "passed",
        "--on-date",
        "2026-01-10",
        "--member",
        "M-01",
        "--contractor",
        "CON-01",
        exit_code=2,
    )
    assert both == "conflicting_fields"
    by_contractor = fac_ok(
        cli,
        "service-record",
        "--system",
        "HEAT-01",
        "--result",
        "passed",
        "--on-date",
        "2026-01-10",
        "--contractor",
        "CON-01",
        "--cost-cents",
        "30000",
    )
    assert by_contractor["contractor_code"] == "CON-01"  # type: ignore[index]
    assert by_contractor["member_code"] is None  # type: ignore[index]


def test_service_validation(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli)
    early = fac_err(
        cli,
        "service-record",
        "--system",
        "HEAT-01",
        "--result",
        "passed",
        "--on-date",
        "2024-12-31",
        "--member",
        "M-01",
        exit_code=2,
    )
    assert early == "service_before_installed"
    assert fac_err(cli, "system-show", "NOPE-01") == "system_not_found"
    duplicate = fac_err(
        cli,
        "system-add",
        "HEAT-01",
        "--facility",
        "LODGE-01",
        "--kind",
        "water",
        "--installed-on",
        "2025-01-01",
        "--service-interval-days",
        "30",
    )
    assert duplicate == "duplicate_system_code"
    before_open = fac_err(
        cli,
        "system-add",
        "OLD-01",
        "--facility",
        "LODGE-01",
        "--kind",
        "water",
        "--installed-on",
        "2019-01-01",
        "--service-interval-days",
        "30",
        exit_code=2,
    )
    assert before_open == "installed_before_opened"
    bad_interval = fac_err(
        cli,
        "system-add",
        "WAT-01",
        "--facility",
        "LODGE-01",
        "--kind",
        "water",
        "--installed-on",
        "2025-01-01",
        "--service-interval-days",
        "0",
        exit_code=2,
    )
    assert bad_interval == "out_of_range"


def test_retired_system_refuses_service_and_skips_overdue(cli: Cli) -> None:
    seed_base(cli)
    add_system(cli, status="retired")
    refused = fac_err(
        cli,
        "service-record",
        "--system",
        "HEAT-01",
        "--result",
        "passed",
        "--on-date",
        "2026-01-10",
        "--member",
        "M-01",
    )
    assert refused == "system_retired"
    overdue = fac_ans(cli, 0, "service-overdue", "--as-of", "2026-01-10")
    assert overdue == []


def test_all_facility_kinds_register(cli: Cli) -> None:
    seed_base(cli)
    kinds = {
        "WS-01": "workshop",
        "GAR-01": "garage",
        "LIFT-01": "lift_station",
        "STO-01": "storage",
    }
    for code, kind in kinds.items():
        created = add_facility(cli, code, kind=kind)
        assert created["kind"] == kind  # type: ignore[index]
    listed = fac_ok(cli, "list", "--status", "open")
    assert len(listed) == 6  # type: ignore[arg-type]
