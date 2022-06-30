"""Cross-area integration: snowmaking, facilities, and K9 plumbing.

The three round-07 areas land with their own suites; this file pins
how they surface through exports, imports, the dashboard, metrics,
and the morning briefing every other area already uses.
"""

from __future__ import annotations

from pathlib import Path

from conftest import Cli, day_offset, flags, seed_member, seed_zone, write_json


def _seed(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    cli.ok(
        "snowmaking",
        "gun-add",
        "G-01",
        *flags(zone="T-01", name="Gun One", kind="fan", rated_flow_lpm="400"),
    )
    cli.ok(
        "snowmaking",
        "source-add",
        "S-01",
        *flags(name="Pond", capacity_litres="100000", level_litres="10000"),
    )
    cli.ok("facility", "add", "F-01", *flags(name="Base Lodge", kind="lodge", zone="T-01"))
    cli.ok(
        "facility",
        "contractor-add",
        "C-01",
        *flags(
            name="FixCo",
            trade="hvac",
            insurance_expires_on=day_offset(-1),
            email="fix@example.com",
        ),
    )
    cli.ok(
        "k9",
        "dog-add",
        "D-01",
        *flags(
            name="Rex",
            breed="malinois",
            born_on="2022-01-01",
            sex="male",
            handler="M-01",
        ),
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
