"""Schedule and asset integration: exports and dashboard counts.

Coverage requirements and capital assets export with stable field sets,
and the dashboard counts draft plans, register status, and overdue
purchase orders.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import Cli, flags


def _requirement(cli: Cli, code: str, **overrides: str) -> object:
    values = {"zone": "T-01", "role": "patroller", "weekdays": "thu"}
    values.update(overrides)
    return cli.ok("schedule", "requirement-add", code, *flags(**values))


def _asset(cli: Cli, code: str, **overrides: str) -> object:
    keys = (
        "warranty_months",
        "useful_life_months",
        "salvage_cents",
        "purchase_cost_cents",
        "acquired_on",
        "model",
        "manufacturer",
        "kind",
    )
    defaults = ("24", "60", "20000", "120000", "2025-01-15", "CP-9", "CardioPeak", "aed")
    values: dict[str, str | bool | None] = dict(zip(keys, defaults, strict=True))
    values["serial_number"] = f"SN-{code}"
    values["name"] = f"Asset {code}"
    values.update(overrides)
    return cli.ok("asset", "add", code, *flags(**values))


def test_requirement_export_weekdays_and_date_range(zone_cli: Cli) -> None:
    _requirement(
        zone_cli,
        "R-WEEK",
        weekdays="fri,mon,wed",
        min_count="2",
        priority="high",
        start_time="07:30",
        end_time="15:30",
        notes="Weekday cover",
    )
    zone_cli.ok(
        "schedule",
        "requirement-add",
        "R-RANGE",
        *flags(
            zone="T-01",
            role="medic",
            starts_on="2027-02-01",
            ends_on="2027-02-14",
            priority="critical",
        ),
    )
    zone_cli.ok("schedule", "requirement-status", "R-RANGE", "suspended")
    records = {row["code"]: row for row in zone_cli.ok("export", "requirements")["records"]}
    week = records["R-WEEK"]
    assert week["zone_code"] == "T-01"
    assert week["role"] == "patroller"
    assert week["min_count"] == 2
    assert week["weekdays"] == "mon,wed,fri"
    assert week["starts_on"] is None
    assert week["ends_on"] is None
    assert week["start_time"] == "07:30"
    assert week["end_time"] == "15:30"
    assert week["priority"] == "high"
    assert week["status"] == "active"
    assert week["notes"] == "Weekday cover"
    ranged = records["R-RANGE"]
    assert ranged["weekdays"] == ""
    assert ranged["starts_on"] == "2027-02-01"
    assert ranged["ends_on"] == "2027-02-14"
    assert ranged["role"] == "medic"
    assert ranged["priority"] == "critical"
    assert ranged["status"] == "suspended"
    assert ranged["min_count"] == 1


def test_requirement_export_csv_quotes_weekday_list(zone_cli: Cli) -> None:
    _requirement(zone_cli, "R-01", weekdays="mon,wed")
    code, out, err = zone_cli.run("export", "requirements", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,zone_code,role,min_count,weekdays,starts_on,ends_on,start_time,"
        "end_time,priority,status,notes"
    )
    assert '"mon,wed"' in row
    assert row.startswith("R-01,T-01,patroller,1,")


def test_asset_export_register_inputs_and_status(zone_cli: Cli) -> None:
    zone_cli.ok(
        "equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01"
    )
    _asset(zone_cli, "A-01", equipment="EQ-01", zone="T-01", notes="Summit cache")
    _asset(
        zone_cli,
        "A-02",
        kind="radio",
        manufacturer="Waveform",
        model="W-7",
        serial_number="SN-RADIO-7",
        acquired_on="2025-09-01",
        purchase_cost_cents="60000",
        salvage_cents="0",
        useful_life_months="36",
        method="declining_balance",
        warranty_months="12",
    )
    records = {row["code"]: row for row in zone_cli.ok("export", "assets")["records"]}
    aed = records["A-01"]
    assert aed["name"] == "Asset A-01"
    assert aed["kind"] == "aed"
    assert aed["manufacturer"] == "CardioPeak"
    assert aed["model"] == "CP-9"
    assert aed["serial_number"] == "SN-A-01"
    assert aed["acquired_on"] == "2025-01-15"
    assert aed["purchase_cost_cents"] == 120000
    assert aed["salvage_cents"] == 20000
    assert aed["useful_life_months"] == 60
    assert aed["depreciation_method"] == "straight_line"
    assert aed["warranty_months"] == 24
    assert aed["equipment_code"] == "EQ-01"
    assert aed["zone_code"] == "T-01"
    assert aed["status"] == "in_service"
    assert aed["notes"] == "Summit cache"
    radio = records["A-02"]
    assert radio["depreciation_method"] == "declining_balance"
    assert radio["equipment_code"] is None
    assert radio["zone_code"] is None
    assert radio["salvage_cents"] == 0


def test_asset_export_csv_and_empty_refusal(cli: Cli) -> None:
    assert cli.error("export", "assets", "--format", "csv", exit_code=2) == "empty_export"
    _asset(cli, "A-01")
    code, out, err = cli.run("export", "assets", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,name,kind,manufacturer,model,serial_number,acquired_on,"
        "purchase_cost_cents,salvage_cents,useful_life_months,depreciation_method,"
        "warranty_months,equipment_code,zone_code,status,notes"
    )
    assert row.startswith("A-01,Asset A-01,aed,CardioPeak,CP-9,SN-A-01,2025-01-15,120000,")


def test_new_export_kinds_empty_json(cli: Cli) -> None:
    for kind in ("bulletins", "requirements", "assets"):
        payload = cli.ok("export", kind)
        assert payload == {"kind": kind, "records": []}


def test_dashboard_schedule_latest_draft_only(zone_cli: Cli) -> None:
    _requirement(zone_cli, "R-01", min_count="2", priority="high")
    # No patrollers exist, so both seats of the first draft stay empty.
    code, first, err = zone_cli.json(
        "schedule", "plan-generate", "P-OLD", "--starts-on", "2026-12-24"
    )
    assert code in (0, 1), err
    assert first["unfilled"] == 2
    dashboard = zone_cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 2
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 2
    # A newer draft with one seat replaces the older draft in the count.
    zone_cli.ok("schedule", "requirement-status", "R-01", "suspended")
    _requirement(zone_cli, "R-02", role="medic", priority="low")
    code, second, err = zone_cli.json(
        "schedule", "plan-generate", "P-NEW", "--starts-on", "2026-12-24"
    )
    assert code in (0, 1), err
    assert second["unfilled"] == 1
    dashboard = zone_cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 1
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 0
    # Discarding the newest draft falls back to the older draft.
    zone_cli.ok("schedule", "plan-discard", "P-NEW")
    dashboard = zone_cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 2
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 2


def test_dashboard_schedule_counts_without_draft(cli: Cli) -> None:
    dashboard = cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 0
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 0


def test_dashboard_asset_counts(cli: Cli) -> None:
    _asset(cli, "A-01")
    _asset(cli, "A-02", serial_number="SN-OTHER", manufacturer="Waveform", model="W-7")
    recall_code, notice, recall_err = cli.json(
        "asset",
        "recall-add",
        "RC-01",
        *flags(
            manufacturer="CardioPeak",
            model="CP-9",
            serial_prefix="SN-A",
            severity="high",
            issued_on="2025-06-01",
        ),
    )
    assert recall_code == 1, recall_err  # a quarantining recall is a negative answer
    assert notice["quarantined_count"] == 1
    dashboard = cli.ok("dashboard")
    assert dashboard["assets_quarantined"] == 1
    assert dashboard["recalls_open"] == 1
    assert dashboard["purchase_orders_overdue"] == 0


def test_dashboard_purchase_order_overdue(cli: Cli) -> None:
    today = datetime.now(UTC).date()
    overdue = (today - timedelta(days=3)).isoformat()
    upcoming = (today + timedelta(days=5)).isoformat()
    ordered = (today - timedelta(days=10)).isoformat()
    cli.ok(
        "asset",
        "order-add",
        "PO-LATE",
        *flags(vendor="Alpine Supply", ordered_on=ordered, expected_on=overdue),
    )
    cli.ok(
        "asset",
        "order-line",
        *flags(
            order="PO-LATE",
            description="Replacement AED pads",
            kind="aed",
            quantity="4",
            unit_cost_cents="2500",
        ),
    )
    cli.ok("asset", "order-advance", "PO-LATE", "sent")
    cli.ok(
        "asset",
        "order-add",
        "PO-SOON",
        *flags(vendor="Alpine Supply", ordered_on=ordered, expected_on=upcoming),
    )
    cli.ok(
        "asset",
        "order-line",
        *flags(
            order="PO-SOON",
            description="Radio batteries",
            kind="radio",
            quantity="8",
            unit_cost_cents="1200",
        ),
    )
    cli.ok("asset", "order-advance", "PO-SOON", "sent")
    # A draft past its expected date is not yet overdue: it was never sent.
    cli.ok(
        "asset",
        "order-add",
        "PO-DRAFT",
        *flags(vendor="Alpine Supply", ordered_on=ordered, expected_on=overdue),
    )
    dashboard = cli.ok("dashboard")
    assert dashboard["purchase_orders_overdue"] == 1
    assert dashboard["assets_quarantined"] == 0
    assert dashboard["recalls_open"] == 0
