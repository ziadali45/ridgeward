"""Cross-area integration: snowmaking, facilities, and K9 plumbing.

The three round-07 areas land with their own suites; this file pins
how they surface through exports, imports, the dashboard, metrics,
and the morning briefing every other area already uses.
"""

from __future__ import annotations

from pathlib import Path

from conftest import Cli, day_offset, flags, seed_member, seed_zone, write_json


def _seed(cli: Cli) -> None:
    """One register row per round-07 area, plus zone and member.

    The source sits at 10% of capacity (under its 20% low mark) and
    the contractor's insurance expired yesterday, so the briefing
    and dashboard have exactly those two problems to surface.
    """
    seed_zone(cli)
    seed_member(cli)
    registers: list[tuple[tuple[str, ...], dict[str, str]]] = [
        (
            ("snowmaking", "gun-add", "G-01"),
            {"zone": "T-01", "name": "Gun One", "kind": "fan", "rated_flow_lpm": "400"},
        ),
        (
            ("snowmaking", "source-add", "S-01"),
            {"name": "Pond", "capacity_litres": "100000", "level_litres": "10000"},
        ),
        (
            ("facility", "add", "F-01"),
            {"name": "Base Lodge", "kind": "lodge", "zone": "T-01", "opened_on": day_offset(-60)},
        ),
        (
            ("facility", "contractor-add", "C-01"),
            {
                "name": "FixCo",
                "trade": "hvac",
                "insurance_expires_on": day_offset(-1),
                "email": "fix@example.com",
            },
        ),
        (
            ("k9", "dog-add", "D-01"),
            {
                "name": "Rex",
                "breed": "malinois",
                "born_on": "2022-01-01",
                "sex": "male",
                "handler": "M-01",
            },
        ),
    ]
    for command, values in registers:
        cli.ok(*command, *flags(**values))


def _add(
    cli: Cli,
    command: tuple[str, ...],
    defaults: dict[str, str],
    overrides: dict[str, str],
) -> None:
    cli.ok(*command, *flags(**{**defaults, **overrides}))


def _work_order(cli: Cli, **overrides: str) -> None:
    _add(
        cli,
        ("facility", "work-add", "W-01"),
        {
            "facility": "F-01",
            "title": "Fix heater",
            "category": "repair",
            "requested_by": "M-01",
            "due_on": day_offset(7),
        },
        overrides,
    )


def _inspection(cli: Cli, **overrides: str) -> None:
    _add(
        cli,
        ("facility", "inspection-record", "I-01"),
        {
            "facility": "F-01",
            "inspector": "M-01",
            "kind": "general",
            "result": "pass",
            "next_due_on": day_offset(30),
        },
        overrides,
    )


def _service(cli: Cli, **overrides: str) -> None:
    _add(
        cli,
        ("snowmaking", "service-add", "SV-01"),
        {"gun": "G-01", "title": "Replace nozzle", "due_on": day_offset(7)},
        overrides,
    )


def test_register_exports_carry_exact_fields(cli: Cli) -> None:
    _seed(cli)
    guns = cli.ok("export", "snowguns")
    assert guns["records"] == [
        {
            "code": "G-01",
            "name": "Gun One",
            "zone_code": "T-01",
            "kind": "fan",
            "status": "ready",
            "rated_flow_lpm": 400,
            "installed_on": day_offset(0),
            "notes": "",
        }
    ]
    sources = cli.ok("export", "snowsources")
    assert sources["records"][0]["level_litres"] == 10000
    assert sources["records"][0]["low_level_pct"] == 20
    facilities = cli.ok("export", "facilities")
    assert facilities["records"][0]["status"] == "open"
    assert facilities["records"][0]["zone_code"] == "T-01"
    contractors = cli.ok("export", "contractors")
    assert contractors["records"][0]["insurance_expires_on"] == day_offset(-1)
    dogs = cli.ok("export", "dogs")
    assert dogs["records"] == [
        {
            "code": "D-01",
            "name": "Rex",
            "breed": "malinois",
            "born_on": "2022-01-01",
            "sex": "male",
            "status": "training",
            "handler_code": "M-01",
            "notes": "",
        }
    ]
    for kind in ("snowruns", "workorders", "deployments"):
        assert cli.ok("export", kind)["records"] == []


def test_register_imports_round_trip(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    for kind, code in (
        ("snowguns", "G-02"),
        ("snowsources", "S-02"),
        ("facilities", "F-02"),
        ("contractors", "C-02"),
        ("dogs", "D-02"),
    ):
        exported = cli.ok("export", kind)
        record = dict(exported["records"][0])
        record["code"] = code
        path = write_json(tmp_path, f"{kind}.json", {"kind": kind, "records": [record]})
        result = cli.ok("import", kind, str(path))
        assert result["imported"] == [code], kind
        assert result["failed_count"] == 0, kind


def test_earned_statuses_refuse_import(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    cases = (
        ("snowguns", {"status": "running"}, "snowgun_status_not_importable"),
        ("facilities", {"status": "closed"}, "facility_status_not_importable"),
        ("dogs", {"status": "operational"}, "dog_status_not_importable"),
        ("dogs", {"status": "retired"}, "dog_status_not_importable"),
    )
    for index, (kind, patch, code) in enumerate(cases):
        exported = cli.ok("export", kind)
        record = dict(exported["records"][0])
        record["code"] = f"X-{index}"
        record.update(patch)
        path = write_json(tmp_path, f"bad{index}.json", {"kind": kind, "records": [record]})
        exit_code, payload, _ = cli.json("import", kind, str(path))
        assert exit_code == 1, kind
        assert payload["imported_count"] == 0, kind
        assert payload["failures"][0]["error"] == code, kind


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


def test_export_csv_headers_and_import_defaults(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    code, out, err = cli.run("export", "dogs", "--format", "csv")
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[0] == "code,name,breed,born_on,sex,status,handler_code,notes"
    assert lines[1].startswith("D-01,Rex,malinois,2022-01-01,male,training,M-01")
    code, out, err = cli.run("export", "snowguns", "--format", "csv")
    assert code == 0, err
    assert out.strip().splitlines()[0] == (
        "code,name,zone_code,kind,status,rated_flow_lpm,installed_on,notes"
    )
    # A hand-written register import may omit the status; the gate
    # default applies instead of refusing the row.
    gun = {
        "code": "G-09",
        "name": "Gun Nine",
        "zone_code": "T-01",
        "kind": "lance",
        "rated_flow_lpm": 250,
    }
    path = write_json(tmp_path, "gun.json", {"kind": "snowguns", "records": [gun]})
    result = cli.ok("import", "snowguns", str(path))
    assert result["imported"] == ["G-09"]
    assert cli.ok("snowmaking", "gun-show", "G-09")["status"] == "ready"
    dog = {
        "code": "D-09",
        "name": "Pip",
        "breed": "border collie",
        "born_on": "2023-05-01",
        "sex": "female",
        "status": "rest",
        "handler_code": "M-01",
    }
    path = write_json(tmp_path, "dog.json", {"kind": "dogs", "records": [dog]})
    result = cli.ok("import", "dogs", str(path))
    assert result["imported"] == ["D-09"]
    assert cli.ok("k9", "dog-show", "D-09")["status"] == "rest"


def test_workorder_and_snowrun_exports(cli: Cli) -> None:
    _seed(cli)
    _work_order(cli, estimated_cost_cents="125000")
    orders = cli.ok("export", "workorders")
    assert orders["records"] == [
        {
            "code": "W-01",
            "facility_code": "F-01",
            "title": "Fix heater",
            "category": "repair",
            "priority": "normal",
            "status": "open",
            "requested_by_code": "M-01",
            "assigned_member_code": None,
            "contractor_code": None,
            "opened_on": day_offset(0),
            "due_on": day_offset(7),
            "estimated_cost_cents": 125000,
            "actual_cost_cents": None,
            "completed_on": None,
            "notes": "",
        }
    ]
    cli.ok(
        "snowmaking",
        "run-record",
        "R-01",
        *flags(
            gun="G-01",
            source="S-01",
            operator="M-01",
            started_at=f"{day_offset(-1)}T22:00",
            ended_at=f"{day_offset(0)}T02:00",
            wet_bulb_c_x10="-30",
            water_litres="5000",
            energy_kwh_x10="1200",
            snow_depth_cm="9",
        ),
    )
    runs = cli.ok("export", "snowruns")
    assert runs["records"][0]["code"] == "R-01"
    assert runs["records"][0]["gun_code"] == "G-01"
    assert runs["records"][0]["source_code"] == "S-01"
    assert runs["records"][0]["status"] == "completed"
    assert runs["records"][0]["water_litres"] == 5000
    assert runs["records"][0]["wet_bulb_c_x10"] == -30
    # The run drew its water from the source register.
    sources = cli.ok("export", "snowsources")
    assert sources["records"][0]["level_litres"] == 5000


def test_briefing_quiet_on_empty_database(cli: Cli) -> None:
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 0
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["attention_count"] == 0
    assert payload["header"]["snow_sources_low"] == 0
    assert payload["header"]["k9_deployments_open"] == 0


def test_facility_and_contractor_import_defaults(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    facility = {"code": "F-09", "name": "Summit Hut", "kind": "patrol_hut"}
    path = write_json(tmp_path, "facility.json", {"kind": "facilities", "records": [facility]})
    result = cli.ok("import", "facilities", str(path))
    assert result["imported"] == ["F-09"]
    shown = cli.ok("facility", "show", "F-09")
    assert shown["status"] == "open"
    assert shown["capacity"] == 0
    contractor = {
        "code": "C-09",
        "name": "VoltWorks",
        "trade": "electrical",
        "insurance_expires_on": day_offset(90),
        "phone": "+20 100 000 0000",
    }
    path = write_json(tmp_path, "contractor.json", {"kind": "contractors", "records": [contractor]})
    result = cli.ok("import", "contractors", str(path))
    assert result["imported"] == ["C-09"]
    contractors = cli.ok("export", "contractors")
    imported = [row for row in contractors["records"] if row["code"] == "C-09"]
    assert imported[0]["status"] == "active"
    assert imported[0]["trade"] == "electrical"


def test_source_import_defaults_and_unknown_fields(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    source = {
        "code": "S-09",
        "name": "Upper Reservoir",
        "capacity_litres": 250000,
        "level_litres": 200000,
    }
    path = write_json(tmp_path, "source.json", {"kind": "snowsources", "records": [source]})
    result = cli.ok("import", "snowsources", str(path))
    assert result["imported"] == ["S-09"]
    sources = cli.ok("export", "snowsources")
    imported = [row for row in sources["records"] if row["code"] == "S-09"]
    assert imported[0]["refill_lpm"] == 0
    assert imported[0]["low_level_pct"] == 20
    # Unknown fields are refused per row, never silently dropped.
    bad = dict(source, code="S-10", altitude_m=2400)
    path = write_json(tmp_path, "bad.json", {"kind": "snowsources", "records": [bad]})
    exit_code, payload, _ = cli.json("import", "snowsources", str(path))
    assert exit_code == 1
    assert payload["imported_count"] == 0
    assert payload["failed_count"] == 1
    # A CSV export of the dog register imports back as a new dog.
    code, out, err = cli.run("export", "dogs", "--format", "csv")
    assert code == 0, err
    csv_path = tmp_path / "dogs.csv"
    csv_path.write_text(out.replace("D-01", "D-11"), encoding="utf-8")
    result = cli.ok("import", "dogs", str(csv_path), "--format", "csv")
    assert result["imported"] == ["D-11"]
    dogs = cli.ok("export", "dogs")
    assert [row["code"] for row in dogs["records"]] == ["D-01", "D-11"]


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


def test_import_kind_mismatch_refused(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    exported = cli.ok("export", "dogs")
    path = write_json(tmp_path, "dogs.json", exported)
    exit_code, _, err = cli.json("import", "snowguns", str(path))
    assert exit_code == 2
    assert "kind_mismatch" in err
    # The same file imports cleanly under its own kind once the
    # codes no longer collide with the seeded register.
    exported["records"][0]["code"] = "D-21"
    path = write_json(tmp_path, "dogs2.json", exported)
    result = cli.ok("import", "dogs", str(path))
    assert result["imported"] == ["D-21"]
    assert result["failed_count"] == 0
    dogs = cli.ok("export", "dogs")
    assert [row["code"] for row in dogs["records"]] == ["D-01", "D-21"]
    assert dogs["records"][1]["handler_code"] == "M-01"
    assert dogs["records"][1]["status"] == "training"


def test_export_payload_shape(cli: Cli) -> None:
    _seed(cli)
    for kind in ("snowguns", "facilities", "dogs"):
        payload = cli.ok("export", kind)
        assert set(payload) == {"kind", "records"}, kind
        assert payload["kind"] == kind
        assert len(payload["records"]) == 1, kind
    expected_fields = {
        "snowguns": {"installed_on": day_offset(0), "rated_flow_lpm": 400},
        "facilities": {"opened_on": day_offset(-60), "capacity": 0},
        "contractors": {"status": "active", "email": "fix@example.com"},
        "snowsources": {"capacity_litres": 100000, "level_litres": 10000},
    }
    for kind, fields in expected_fields.items():
        record = cli.ok("export", kind)["records"][0]
        assert {field: record[field] for field in fields} == fields, kind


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
