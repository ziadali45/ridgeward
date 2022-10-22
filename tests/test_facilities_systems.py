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
    service,
    service_error,
    system_error,
)


def test_facility_create_show_list_exact(facility_cli: Cli) -> None:
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["name"] == "Main Lodge"  # type: ignore[index]
    assert lodge["kind"] == "lodge"  # type: ignore[index]
    assert lodge["zone_code"] == "T-01"  # type: ignore[index]
    assert lodge["capacity"] == 120  # type: ignore[index]
    assert lodge["status"] == "open"  # type: ignore[index]
    assert lodge["opened_on"] == "2020-01-01"  # type: ignore[index]
    hut = fac_ok(facility_cli, "show", "hut-01")
    assert hut["zone_code"] is None  # type: ignore[index]
    listed = fac_ok(facility_cli, "list", "--kind", "patrol_hut")
    assert [row["code"] for row in listed] == ["HUT-01"]  # type: ignore[union-attr]
    searched = fac_ok(facility_cli, "list", "--search", "Main")
    assert [row["code"] for row in searched] == ["LODGE-01"]  # type: ignore[union-attr]
    assert lodge["system_count"] == 0  # type: ignore[index]
    assert lodge["open_work_count"] == 0  # type: ignore[index]
    assert lodge["last_fire_pass_on"] is None  # type: ignore[index]
    by_zone = fac_ok(facility_cli, "list", "--zone", "T-01")
    assert [row["code"] for row in by_zone] == ["LODGE-01"]  # type: ignore[union-attr]


def test_facility_duplicate_and_unknown(facility_cli: Cli) -> None:
    assert fac_err(facility_cli, "add", "LODGE-01", "--name", "Again", "--kind", "lodge") == (
        "duplicate_facility_code"
    )
    assert fac_err(facility_cli, "show", "NOPE-01") == "facility_not_found"
    assert fac_err(facility_cli, "list", "--zone", "NOPE-01") == "zone_not_found"


def test_facility_update_and_status(facility_cli: Cli) -> None:
    updated = fac_ok(facility_cli, "update", "HUT-01", "--capacity", "12", "--zone", "T-01")
    assert updated["capacity"] == 12  # type: ignore[index]
    assert updated["zone_code"] == "T-01"  # type: ignore[index]
    cleared = fac_ok(facility_cli, "update", "HUT-01", "--clear-zone", "--name", "High Hut")
    assert cleared["zone_code"] is None  # type: ignore[index]
    assert cleared["name"] == "High Hut"  # type: ignore[index]
    assert fac_err(facility_cli, "update", "HUT-01", exit_code=2) == "missing_field"
    assert fac_err(
        facility_cli, "update", "HUT-01", "--zone", "T-01", "--clear-zone", exit_code=2
    ) == ("conflicting_fields")
    restricted = fac_ok(facility_cli, "status", "HUT-01", "restricted", "--reason", "Roof work")
    assert restricted["status"] == "restricted"  # type: ignore[index]
    assert restricted["status_reason"] == "Roof work"  # type: ignore[index]
    assert (
        fac_err(facility_cli, "status", "HUT-01", "restricted", exit_code=2) == "status_unchanged"
    )
    reopened = fac_ok(facility_cli, "status", "HUT-01", "open")
    assert reopened["status"] == "open"  # type: ignore[index]
    assert reopened["status_reason"] == ""  # type: ignore[index]


def test_facility_validation(facility_cli: Cli) -> None:
    assert (
        fac_err(facility_cli, "add", "X", "--name", "Tiny", "--kind", "lodge", exit_code=2)
        == "invalid_code"
    )
    for extra, expected in (
        (("--opened-on", "2999-01-01"), "date_in_future"),
        (("--capacity", "-1"), "out_of_range"),
    ):
        refused = fac_err(
            facility_cli, "add", "NEW-01", "--name", "New", "--kind", "lodge", *extra, exit_code=2
        )
        assert refused == expected


def test_system_due_dates_from_install_then_service(facility_cli: Cli) -> None:
    system = add_system(facility_cli)
    assert system["last_serviced_on"] is None  # type: ignore[index]
    assert system["next_due_on"] == "2025-04-01"  # type: ignore[index]
    assert system["critical"] is True  # type: ignore[index]
    shown = fac_ok(facility_cli, "system-show", "HEAT-01", "--as-of", "2025-03-02")
    assert shown["days_until_due"] == 30  # type: ignore[index]
    assert shown["overdue"] is False  # type: ignore[index]
    done = service(facility_cli, "HEAT-01", "2025-03-15", "passed", cost_cents="45000")
    assert done["last_serviced_on"] == "2025-03-15"  # type: ignore[index]
    assert done["next_due_on"] == "2025-06-13"  # type: ignore[index]
    assert done["cost_cents"] == 45000  # type: ignore[index]
    assert done["facility_status"] == "open"  # type: ignore[index]
    listed = fac_ok(facility_cli, "system-list", "--facility", "LODGE-01", "--as-of", "2025-06-13")
    assert listed[0]["days_until_due"] == 0  # type: ignore[index]
    assert listed[0]["overdue"] is False  # type: ignore[index]


def test_overdue_services_report_exit_1(facility_cli: Cli) -> None:
    add_system(facility_cli)
    add_system(
        facility_cli,
        "GEN-01",
        kind="generator",
        installed_on="2025-12-01",
        service_interval_days="30",
    )
    quiet = fac_ans(facility_cli, 0, "service-overdue", "--as-of", "2025-04-01")
    assert quiet == []
    overdue = fac_ans(facility_cli, 1, "service-overdue", "--as-of", "2025-04-11")
    assert [row["code"] for row in overdue] == ["HEAT-01"]  # type: ignore[union-attr]
    assert overdue[0]["days_overdue"] == 10  # type: ignore[index]
    both = fac_ans(facility_cli, 1, "service-overdue", "--as-of", "2026-01-15")
    assert [row["code"] for row in both] == ["HEAT-01", "GEN-01"]  # type: ignore[union-attr]
    assert both[1]["days_overdue"] == 15  # type: ignore[index]
    scoped = fac_ans(
        facility_cli, 0, "service-overdue", "--facility", "HUT-01", "--as-of", "2026-01-15"
    )
    assert scoped == []


def test_failed_critical_service_restricts_and_pass_restores(facility_cli: Cli) -> None:
    add_system(facility_cli)
    failed = service(facility_cli, "HEAT-01", "2026-01-10", "failed", cost_cents="12000")
    assert failed["system_status"] == "out_of_service"  # type: ignore[index]
    assert failed["facility_status"] == "restricted"  # type: ignore[index]
    assert failed["next_due_on"] == "2025-04-01"  # type: ignore[index]
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status_reason"] == "critical_system_failure"  # type: ignore[index]
    assert fac_err(facility_cli, "status", "LODGE-01", "open") == "facility_critical_hold"
    fixed = service(facility_cli, "HEAT-01", "2026-01-12", "passed", cost_cents="80000")
    assert fixed["facility_status"] == "open"  # type: ignore[index]
    assert fixed["next_due_on"] == "2026-04-12"  # type: ignore[index]
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status_reason"] == ""  # type: ignore[index]


def test_failed_noncritical_service_does_not_restrict(facility_cli: Cli) -> None:
    add_system(facility_cli, "GEN-01", kind="generator")
    add_system(facility_cli, "SEP-01", kind="septic")
    for code in ("GEN-01", "SEP-01"):
        failed = service(facility_cli, code, "2026-01-10", "failed")
        assert failed["facility_status"] == "open"  # type: ignore[index]
        assert failed["system_status"] == "out_of_service"  # type: ignore[index]
    shown = fac_ok(facility_cli, "system-show", "GEN-01", "--as-of", "2026-01-10")
    assert shown["critical"] is False  # type: ignore[index]


def test_two_critical_failures_need_both_fixed(facility_cli: Cli) -> None:
    add_system(facility_cli)
    add_system(facility_cli, "FIRE-01", kind="fire_alarm")
    service(facility_cli, "HEAT-01", "2026-01-10", "failed")
    service(facility_cli, "FIRE-01", "2026-01-10", "failed")
    one_fixed = service(facility_cli, "HEAT-01", "2026-01-11", "passed")
    assert one_fixed["facility_status"] == "restricted"  # type: ignore[index]
    both_fixed = service(facility_cli, "FIRE-01", "2026-01-12", "passed")
    assert both_fixed["facility_status"] == "open"  # type: ignore[index]


def test_manual_restriction_survives_service_cycle(facility_cli: Cli) -> None:
    add_system(facility_cli)
    fac_ok(facility_cli, "status", "LODGE-01", "restricted", "--reason", "Renovation")
    service(facility_cli, "HEAT-01", "2026-01-10", "failed")
    fixed = service(facility_cli, "HEAT-01", "2026-01-12", "passed")
    assert fixed["facility_status"] == "restricted"  # type: ignore[index]
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status_reason"] == "Renovation"  # type: ignore[index]


def test_system_created_out_of_service_restricts(facility_cli: Cli) -> None:
    add_system(facility_cli, status="out_of_service")
    lodge = fac_ok(facility_cli, "show", "LODGE-01")
    assert lodge["status"] == "restricted"  # type: ignore[index]
    add_system(facility_cli, "GEN-01", facility="HUT-01", kind="generator", status="out_of_service")
    hut = fac_ok(facility_cli, "show", "HUT-01")
    assert hut["status"] == "open"  # type: ignore[index]


def test_service_actor_rules(facility_cli: Cli) -> None:
    add_system(facility_cli)
    add_contractor(facility_cli)
    assert service_error(facility_cli, member=None) == "conflicting_fields"
    assert service_error(facility_cli, contractor="CON-01") == "conflicting_fields"
    done = fac_ok(
        facility_cli,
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
    assert done["contractor_code"] == "CON-01"  # type: ignore[index]
    assert done["member_code"] is None  # type: ignore[index]


def test_service_validation(facility_cli: Cli) -> None:
    add_system(facility_cli)
    assert service_error(facility_cli, on_date="2024-12-31") == "service_before_installed"
    assert fac_err(facility_cli, "system-show", "NOPE-01") == "system_not_found"
    assert system_error(facility_cli, "HEAT-01") == "duplicate_system_code"
    early = system_error(facility_cli, "OLD-01", exit_code=2, installed_on="2019-01-01")
    assert early == "installed_before_opened"
    bad = system_error(facility_cli, "WAT-01", exit_code=2, service_interval_days="0")
    assert bad == "out_of_range"


def test_retired_system_refuses_service_and_skips_overdue(facility_cli: Cli) -> None:
    add_system(facility_cli, status="retired")
    assert service_error(facility_cli, exit_code=1) == "system_retired"
    assert fac_ans(facility_cli, 0, "service-overdue", "--as-of", "2026-01-10") == []


def test_all_facility_kinds_register(facility_cli: Cli) -> None:
    kinds = {
        "WS-01": "workshop",
        "GAR-01": "garage",
        "LIFT-01": "lift_station",
        "STO-01": "storage",
    }
    for code, kind in kinds.items():
        created = add_facility(facility_cli, code, kind=kind)
        assert created["kind"] == kind  # type: ignore[index]
    listed = fac_ok(facility_cli, "list", "--status", "open")
    assert len(listed) == 6  # type: ignore[arg-type]
