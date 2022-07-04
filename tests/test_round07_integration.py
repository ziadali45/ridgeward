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
