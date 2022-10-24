"""Asset procurement: purchase orders and receiving."""

from __future__ import annotations

from conftest import Cli, flags
from test_asset_register import seed_asset


def receive_args(line: str = "1", **values: str | None) -> tuple[str, ...]:
    return ("asset", "order-receive", *flags(order="PO-01", line=line, **values))


def seed_order(cli: Cli, code: str = "PO-01") -> object:
    cli.ok("asset", "order-add", code, "--vendor", "Alpine Supply", "--ordered-on", "2025-10-01")
    cli.ok(
        "asset",
        "order-line",
        *flags(
            order=code,
            description="AED unit",
            kind="aed",
            quantity="3",
            unit_cost_cents="120000",
        ),
    )
    return cli.ok(
        "asset",
        "order-line",
        *flags(
            order=code,
            description="Patrol radio",
            kind="radio",
            quantity="2",
            unit_cost_cents="45000",
        ),
    )


def test_purchase_order_lifecycle_and_totals(cli: Cli) -> None:
    order = seed_order(cli)
    assert order["status"] == "draft"
    assert order["ordered_cents"] == 450000
    assert order["received_cents"] == 0
    assert order["outstanding_cents"] == 450000
    assert [line["line_number"] for line in order["lines"]] == [1, 2]
    assert order["lines"][0]["line_total_cents"] == 360000
    sent = cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    assert sent["status"] == "sent"
    assert sent["sent_on"] == "2025-10-02"
    partial = cli.ok(*receive_args(line="2", quantity="2", received_on="2025-10-20"))
    assert partial["status"] == "partially_received"
    assert partial["received_cents"] == 90000
    assert partial["assets_created"] == []
    done = cli.ok(*receive_args(quantity="3", received_on="2025-10-25"))
    assert done["status"] == "received"
    assert done["outstanding_cents"] == 0
    shown = cli.ok("asset", "order-show", "PO-01")
    assert shown["lines"][1]["received_quantity"] == 2
    listed = cli.ok("asset", "order-list", "--status", "received")
    assert [row["code"] for row in listed] == ["PO-01"]
    by_vendor = cli.ok("asset", "order-list", "--vendor", "alpine")
    assert [row["code"] for row in by_vendor] == ["PO-01"]
    assert cli.ok("asset", "order-list", "--vendor", "nowhere") == []


def test_purchase_order_refusals(cli: Cli) -> None:
    cli.ok("asset", "order-add", "PO-09", "--vendor", "Empty Co", "--ordered-on", "2025-10-01")
    empty = cli.error("asset", "order-advance", "PO-09", "sent", "--on", "2025-10-02", exit_code=2)
    assert empty == "order_empty"
    draft_receive = cli.error(
        "asset", "order-receive", *flags(order="PO-09", line="1", quantity="1")
    )
    assert draft_receive == "order_not_receivable"
    cancelled = cli.ok("asset", "order-advance", "PO-09", "cancelled", "--on", "2025-10-03")
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancelled_on"] == "2025-10-03"
    seed_order(cli)
    derived = cli.error(
        "asset", "order-advance", "PO-01", "received", "--on", "2025-10-02", exit_code=2
    )
    assert derived == "order_status_derived"
    backwards = cli.error(
        "asset", "order-advance", "PO-01", "sent", "--on", "2025-09-30", exit_code=2
    )
    assert backwards == "date_before_order"
    cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    late_line = cli.error(
        "asset",
        "order-line",
        *flags(order="PO-01", description="Late", kind="aed", quantity="1", unit_cost_cents="1"),
    )
    assert late_line == "order_not_draft"
    missing_line = cli.error(*receive_args(line="7", quantity="1"))
    assert missing_line == "order_line_not_found"
    over = cli.error(*receive_args(quantity="4", received_on="2025-10-20"))
    assert over == "over_receipt"
    early = cli.error(*receive_args(quantity="1", received_on="2025-09-01"), exit_code=2)
    assert early == "date_before_order"
    cli.ok(*receive_args(quantity="1", received_on="2025-10-20"))
    cancel = cli.error("asset", "order-advance", "PO-01", "cancelled", "--on", "2025-10-21")
    assert cancel == "invalid_state_transition"
    assert cli.error("asset", "order-show", "PO-99") == "purchase_order_not_found"


def test_receiving_serials_registers_assets(zone_cli: Cli) -> None:
    seed_order(zone_cli)
    zone_cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    received = zone_cli.ok(
        *receive_args(
            quantity="2",
            received_on="2025-10-20",
            serials="CP-100,CP-101",
            asset_prefix="AED",
            manufacturer="CardioPeak",
            model="CP-9",
            zone="T-01",
            salvage_cents="20000",
            useful_life_months="10",
            warranty_months="24",
        ),
    )
    assert received["assets_created"] == ["AED-001", "AED-002"]
    assert received["status"] == "partially_received"
    first = zone_cli.ok("asset", "show", "AED-001", "--as-of", "2025-10-20")
    assert first["serial_number"] == "CP-100"
    assert first["purchase_cost_cents"] == 120000  # the line's unit cost
    assert first["acquired_on"] == "2025-10-20"
    assert first["zone_code"] == "T-01"
    assert first["warranty_expires_on"] == "2027-10-20"
    second = zone_cli.ok("asset", "show", "AED-002", "--as-of", "2025-11-20")
    assert second["book_value_cents"] == 110000
    # A later receipt under the same prefix continues the numbering.
    more = zone_cli.ok(
        *receive_args(
            quantity="1",
            received_on="2025-10-22",
            serials="CP-102",
            asset_prefix="AED",
            manufacturer="CardioPeak",
        ),
    )
    assert more["assets_created"] == ["AED-003"]


def test_receiving_serial_refusals_roll_back(cli: Cli) -> None:
    seed_order(cli)
    cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    mismatch = cli.error(
        *receive_args(
            quantity="2",
            received_on="2025-10-20",
            serials="CP-100",
            asset_prefix="AED",
        ),
        exit_code=2,
    )
    assert mismatch == "serial_count_mismatch"
    no_prefix = cli.error(
        "asset",
        "order-receive",
        *flags(order="PO-01", line="1", quantity="1", serials="CP-100"),
        exit_code=2,
    )
    assert no_prefix == "missing_field"
    twins = cli.error(
        *receive_args(
            quantity="2",
            serials="CP-100,cp-100",
            asset_prefix="AED",
        ),
        exit_code=2,
    )
    assert twins == "duplicate_serial_number"
    seed_asset(cli, "A-01", serial_number="CP-100")
    clash = cli.error(
        *receive_args(
            quantity="2",
            received_on="2025-10-20",
            serials="CP-200,CP-100",
            asset_prefix="AED",
            manufacturer="CardioPeak",
        ),
    )
    assert clash == "duplicate_serial_number"
    # Nothing from the refused receipts landed: no quantity, no assets.
    order = cli.ok("asset", "order-show", "PO-01")
    assert order["lines"][0]["received_quantity"] == 0
    assert order["status"] == "sent"
    assert cli.error("asset", "show", "AED-001") == "asset_not_found"


def test_order_expected_date_and_overdue(cli: Cli) -> None:
    backwards = cli.error(
        "asset",
        "order-add",
        "PO-01",
        *flags(vendor="Alpine Supply", ordered_on="2025-10-01", expected_on="2025-09-01"),
        exit_code=2,
    )
    assert backwards == "date_before_order"
    cli.ok(
        "asset",
        "order-add",
        "PO-01",
        *flags(vendor="Alpine Supply", ordered_on="2025-10-01", expected_on="2025-10-15"),
    )
    cli.ok(
        "asset",
        "order-line",
        *flags(
            order="PO-01",
            description="AED unit",
            kind="aed",
            quantity="1",
            unit_cost_cents="120000",
        ),
    )
    draft = cli.ok("asset", "order-show", "PO-01")
    assert draft["expected_on"] == "2025-10-15"
    assert draft["overdue"] is False  # not sent yet, so not late
    cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    sent = cli.ok("asset", "order-show", "PO-01")
    assert sent["overdue"] is True
    code, late, _ = cli.json("asset", "order-list", "--overdue-only")
    assert code == 1
    assert [row["code"] for row in late] == ["PO-01"]
    cli.ok(*receive_args(quantity="1", received_on="2025-10-20"))
    assert cli.ok("asset", "order-show", "PO-01")["overdue"] is False
    code, late, _ = cli.json("asset", "order-list", "--overdue-only")
    assert code == 0
    assert late == []
