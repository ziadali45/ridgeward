"""Imported assets at work: depreciation, dashboard, and audit trail."""

from pathlib import Path

from conftest import Cli, flags

__all__ = ["asset_zone"]

from transfer_support import (
    asset_record,
    asset_zone,
    import_records,
    radio_record,
    requirement_record,
    write_records,
)


def test_imported_asset_depreciation_schedule_and_portfolio(cli: Cli, tmp_path: Path) -> None:
    records = [
        asset_record(),
        radio_record(),
    ]
    result = import_records(cli, "assets", write_records(tmp_path, "portfolio.json", records))
    assert result["imported"] == ["A-01", "A-02"]
    schedule = cli.ok("asset", "schedule", "A-01")
    assert schedule["code"] == "A-01"
    assert schedule["depreciation_method"] == "straight_line"
    assert schedule["purchase_cost_cents"] == 120000
    assert schedule["salvage_cents"] == 20000
    assert schedule["depreciable_base_cents"] == 100000
    assert schedule["total_depreciation_cents"] == 100000
    rows = schedule["rows"]
    assert len(rows) == 60
    assert rows[0]["month"] == 1
    assert rows[0]["period_end"] == "2025-02-15"
    assert rows[0]["depreciation_cents"] == 1666
    assert rows[0]["accumulated_cents"] == 1666
    assert rows[0]["book_value_cents"] == 118334
    assert rows[-1]["month"] == 60
    assert rows[-1]["period_end"] == "2030-01-15"
    assert rows[-1]["accumulated_cents"] == 100000
    assert rows[-1]["book_value_cents"] == 20000
    portfolio = cli.ok("asset", "portfolio", "--as-of", "2025-01-15")
    assert portfolio["as_of"] == "2025-01-15"
    assert portfolio["asset_count"] == 1  # the radio arrives in September
    assert portfolio["total_cost_cents"] == 120000
    assert portfolio["total_book_value_cents"] == 120000
    assert portfolio["in_service_book_value_cents"] == 120000
    assert portfolio["by_status"] == {
        "in_service": {
            "count": 1,
            "cost_cents": 120000,
            "accumulated_cents": 0,
            "book_value_cents": 120000,
        }
    }
    assert portfolio["by_kind"]["aed"]["count"] == 1
    assert portfolio["fully_depreciated"] == []
    assert portfolio["quarantined"] == []
    assert portfolio["open_recalls"] == 0
    assert portfolio["open_purchase_orders"] == 0
    assert portfolio["orders_outstanding_cents"] == 0
    assert portfolio["warranty_claims_by_status"] == {}
    assert portfolio["warranty_covered_cents"] == 0
    later = cli.ok("asset", "portfolio", "--as-of", "2025-09-01")
    assert later["asset_count"] == 2
    assert later["total_cost_cents"] == 180000
    assert later["by_kind"]["radio"]["cost_cents"] == 60000
    assert later["by_kind"]["aed"]["cost_cents"] == 120000


def test_imported_assets_feed_dashboard_after_recall(cli: Cli, tmp_path: Path) -> None:
    records = [
        asset_record(),
        asset_record(
            code="A-02",
            name="Spare AED",
            serial_number="SN-SPARE",
            acquired_on="2025-03-01",
            notes="Base cache",
        ),
    ]
    result = import_records(cli, "assets", write_records(tmp_path, "recall.json", records))
    assert result["imported_count"] == 2
    before = cli.ok("dashboard")
    assert before["assets_quarantined"] == 0
    assert before["recalls_open"] == 0
    code, notice, err = cli.json(
        "asset",
        "recall-add",
        "RC-IMPORT",
        *flags(
            manufacturer="CardioPeak",
            model="CP-9",
            serial_prefix="SN-A",
            severity="critical",
            issued_on="2025-06-01",
            description="Battery latch can release under load",
        ),
    )
    assert code == 1, err  # quarantined assets make it a negative answer
    assert notice["code"] == "RC-IMPORT"
    assert notice["status"] == "open"
    assert notice["quarantined_count"] == 1
    after = cli.ok("dashboard")
    assert after["assets_quarantined"] == 1
    assert after["recalls_open"] == 1
    assert after["purchase_orders_overdue"] == 0
    exported = {row["code"]: row for row in cli.ok("export", "assets")["records"]}
    assert exported["A-01"]["status"] == "quarantined"
    assert exported["A-02"]["status"] == "in_service"
    # The quarantined export row now refuses to import anywhere.
    refused = import_records(
        cli,
        "assets",
        write_records(tmp_path, "quarantined.json", [exported["A-01"]]),
        expected=1,
    )
    assert refused["imported"] == []
    assert refused["failures"][0]["row"] == 1
    assert refused["failures"][0]["error"] == "asset_status_not_importable"


def test_imports_leave_audit_trail(cli: Cli, tmp_path: Path) -> None:
    requirement = requirement_record(code="R-AUDIT", status="suspended")
    imported_req = import_records(
        cli, "requirements", write_records(tmp_path, "audit-req.json", [requirement])
    )
    assert imported_req["imported"] == ["R-AUDIT"]
    asset = asset_record(code="A-AUDIT", serial_number="SN-AUDIT")
    imported_asset = import_records(
        cli, "assets", write_records(tmp_path, "audit-asset.json", [asset])
    )
    assert imported_asset["imported"] == ["A-AUDIT"]
    req_entries = cli.ok("audit", "list", "--entity", "coverage_requirement")
    assert [entry["action"] for entry in req_entries] == ["status", "create"]
    assert req_entries[0]["actor"] == "dispatch"
    assert req_entries[0]["detail"]["code"] == "R-AUDIT"
    assert req_entries[0]["detail"]["from"] == "active"
    assert req_entries[0]["detail"]["to"] == "suspended"
    assert req_entries[1]["detail"]["code"] == "R-AUDIT"
    assert req_entries[1]["detail"]["role"] == "patroller"
    assert req_entries[1]["detail"]["priority"] == "high"
    asset_entries = cli.ok("audit", "list", "--entity", "asset")
    assert [entry["action"] for entry in asset_entries] == ["create"]
    assert asset_entries[0]["actor"] == "dispatch"
    assert asset_entries[0]["detail"] == {"code": "A-AUDIT", "serial_number": "SN-AUDIT"}
    shown = cli.ok("schedule", "requirement-show", "R-AUDIT")
    assert shown["status"] == "suspended"
    assert shown["weekdays"] == ["mon", "wed", "fri"]
