"""Dashboard, metrics, and briefing surface for the round-07 areas.

Register exports and imports live in test_round07_integration; this
file pins how snowmaking, facilities, and K9 appear in the shared
operational counts and the morning attention list.
"""

from __future__ import annotations

from conftest import Cli, day_offset, flags, seed_member
from test_round07_integration import _inspection, _seed, _service, _work_order


def test_dashboard_and_metrics_counts(cli: Cli) -> None:
    _seed(cli)
    board = cli.ok("dashboard")
    assert board["snow_guns_running"] == 0
    assert board["snow_guns_maintenance"] == 0
    # 10,000 of 100,000 litres is 10%, at or under the 20% low mark.
    assert board["snow_sources_low"] == 1
    assert board["snow_service_overdue"] == 0
    assert board["facilities_restricted"] == 0
    assert board["facilities_closed"] == 0
    assert board["work_orders_overdue"] == 0
    assert board["contractors_insurance_expired"] == 1
    assert board["dogs_operational"] == 0
    assert board["k9_deployments_open"] == 0
    metrics = cli.ok("metrics")
    assert metrics["gauges"]["snow_guns_running"] == 0
    assert metrics["gauges"]["facilities_closed"] == 0
    assert metrics["gauges"]["work_orders_open"] == 0
    assert metrics["gauges"]["dogs_operational"] == 0
    assert metrics["table_counts"]["snow_guns"] == 1
    assert metrics["table_counts"]["facilities"] == 1
    assert metrics["table_counts"]["k9_dogs"] == 1


def test_briefing_surfaces_new_areas(cli: Cli) -> None:
    _seed(cli)
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 1
    assert payload["quiet"] is False
    areas = {(item["area"], item["item"]) for item in payload["attention"]}
    assert ("snowmaking", "S-01") in areas
    assert ("facilities", "C-01") in areas
    assert ("k9", "D-01") in areas
    details = {item["item"]: item["detail"] for item in payload["attention"]}
    assert details["S-01"] == "water source low at 10000 of 100000 litres"
    assert details["C-01"] == f"contractor insurance expired {day_offset(-1)}"
    assert details["D-01"] == "no vet visit on record"
    assert payload["header"]["snow_sources_low"] == 1
    assert payload["header"]["dogs_operational"] == 0


def test_briefing_overdue_branches(cli: Cli) -> None:
    _seed(cli)
    _work_order(cli, opened_on=day_offset(-3), due_on=day_offset(-1))
    _inspection(cli, on_date=day_offset(-30), next_due_on=day_offset(-2))
    _service(cli, opened_on=day_offset(-5), due_on=day_offset(-1))
    cli.ok(
        "k9",
        "vet-add",
        *flags(
            dog="D-01",
            on_date=day_offset(-30),
            kind="checkup",
            vet_name="Dr. Snow",
            next_due_on=day_offset(-1),
        ),
    )
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 1
    details = {item["item"]: item["detail"] for item in payload["attention"]}
    assert details["W-01"] == f"work order at F-01 overdue since {day_offset(-1)}"
    assert details["F-01"] == f"general inspection overdue since {day_offset(-2)}"
    assert details["SV-01"] == f"gun service for G-01 overdue since {day_offset(-1)}"
    assert details["D-01"] == f"vet visit overdue since {day_offset(-1)}"
    board = cli.ok("dashboard")
    overdue_counts = {key: board[key] for key in ("work_orders_overdue", "snow_service_overdue")}
    assert overdue_counts == {"work_orders_overdue": 1, "snow_service_overdue": 1}


def test_dashboard_and_gauges_nonzero(cli: Cli) -> None:
    _seed(cli)
    seed_member(cli, "M-02")
    # A failed fire inspection closes the facility.
    _inspection(cli, kind="fire", result="fail", findings_count="2")
    # Open critical service holds the gun in maintenance.
    _service(cli, title="Pump seal", priority="critical")
    # Certification by an assessor who is not the handler earns
    # operational status; the dog then deploys to an open incident.
    cli.ok(
        "k9",
        "cert-add",
        *flags(
            dog="D-01",
            kind="avalanche_search",
            issued_on=day_offset(-10),
            expires_on=day_offset(300),
            assessor="M-02",
        ),
    )
    cli.ok("k9", "dog-status", "D-01", "operational")
    cli.ok(
        "incident",
        "report",
        "INC-01",
        *flags(title="Skier missing", severity="serious", zone="T-01", lead="M-01"),
    )
    cli.ok(
        "k9",
        "deploy-add",
        "DEP-01",
        *flags(dog="D-01", incident="INC-01", deployed_at=f"{day_offset(0)}T08:00"),
    )
    board = cli.ok("dashboard")
    expected_board = {
        "facilities_closed": 1,
        "facilities_restricted": 0,
        "snow_guns_maintenance": 1,
        "dogs_operational": 1,
        "k9_deployments_open": 1,
    }
    assert {key: board[key] for key in expected_board} == expected_board
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["facilities_closed"] == 1
    assert gauges["dogs_operational"] == 1
    deployments = cli.ok("export", "deployments")
    assert deployments["records"][0]["code"] == "DEP-01"
    assert deployments["records"][0]["dog_code"] == "D-01"
    assert deployments["records"][0]["returned_at"] is None


def test_briefing_quiet_on_empty_database(cli: Cli) -> None:
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 0
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["attention_count"] == 0
    assert payload["header"]["snow_sources_low"] == 0
    assert payload["header"]["k9_deployments_open"] == 0


def test_metrics_new_table_counts(cli: Cli) -> None:
    _seed(cli)
    metrics = cli.ok("metrics")
    counts = metrics["table_counts"]
    expected = {
        "snow_guns": 1,
        "snow_sources": 1,
        "snow_runs": 0,
        "snow_service_tasks": 0,
        "facilities": 1,
        "contractors": 1,
        "work_orders": 0,
        "facility_inspections": 0,
        "k9_dogs": 1,
        "k9_certifications": 0,
        "k9_deployments": 0,
        "k9_vet_visits": 0,
    }
    assert {table: counts[table] for table in expected} == expected
    code, out, err = cli.run("metrics", "--format", "prometheus")
    assert code == 0, err
    for gauge in (
        "snow_guns_running",
        "facilities_closed",
        "work_orders_open",
        "dogs_operational",
    ):
        assert f"ridgeward_{gauge} 0" in out, gauge


def test_new_areas_answer_on_empty_database(cli: Cli) -> None:
    for kind in (
        "snowguns",
        "snowsources",
        "snowruns",
        "facilities",
        "workorders",
        "contractors",
        "dogs",
        "deployments",
    ):
        assert cli.ok("export", kind)["records"] == [], kind
    board = cli.ok("dashboard")
    for key in (
        "snow_guns_running",
        "snow_guns_maintenance",
        "snow_sources_low",
        "snow_service_overdue",
        "facilities_restricted",
        "facilities_closed",
        "work_orders_overdue",
        "contractors_insurance_expired",
        "dogs_operational",
        "k9_deployments_open",
    ):
        assert board[key] == 0, key


def test_briefing_header_matches_dashboard(cli: Cli) -> None:
    _seed(cli)
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 1
    board = cli.ok("dashboard")
    for key, value in payload["header"].items():
        assert board[key] == value, key
    assert payload["error_events_7d"] == board["error_events_7d"]
    assert payload["attention_count"] == len(payload["attention"])
    areas = [item["area"] for item in payload["attention"]]
    assert areas == sorted(
        areas, key=["terrain", "debrief", "wellness", "snowmaking", "facilities", "k9"].index
    )


def test_briefing_attention_exact_order(cli: Cli) -> None:
    _seed(cli)
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 1
    assert payload["attention"] == [
        {
            "area": "snowmaking",
            "item": "S-01",
            "detail": "water source low at 10000 of 100000 litres",
        },
        {
            "area": "facilities",
            "item": "C-01",
            "detail": f"contractor insurance expired {day_offset(-1)}",
        },
        {"area": "k9", "item": "D-01", "detail": "no vet visit on record"},
    ]
    assert payload["attention_count"] == 3
    assert payload["quiet"] is False
    assert payload["on_date"] == day_offset(0)
    readiness = payload["readiness_counts"]
    assert isinstance(readiness, dict)
    assert sum(readiness.values()) == 1
