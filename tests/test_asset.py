"""Equipment lifecycle: register, depreciation, orders, recalls, warranty."""

from __future__ import annotations

from conftest import Cli, flags, seed_zone


def seed_asset(cli: Cli, code: str = "A-01", **overrides: str | None) -> object:
    values: dict[str, str | bool | None] = {
        "name": f"Asset {code}",
        "kind": "aed",
        "manufacturer": "CardioPeak",
        "model": "CP-9",
        "serial_number": f"SN-{code}",
        "acquired_on": "2025-01-15",
        "purchase_cost_cents": "120000",
        "salvage_cents": "20000",
        "useful_life_months": "10",
        "warranty_months": "24",
    }
    values.update(overrides)
    return cli.ok("asset", "add", code, *flags(**values))


def seed_radio(cli: Cli) -> object:
    return seed_asset(
        cli,
        "A-02",
        kind="radio",
        serial_number="SN-RADIO",
        acquired_on="2025-09-01",
        purchase_cost_cents="60000",
        salvage_cents="0",
        useful_life_months="60",
    )


def receive_args(line: str = "1", **values: str | None) -> tuple[str, ...]:
    return ("asset", "order-receive", *flags(order="PO-01", line=line, **values))


def recall_args(code: str = "RC-01", **values: str | None) -> tuple[str, ...]:
    merged: dict[str, str | bool | None] = {
        "manufacturer": "CardioPeak",
        "severity": "high",
        "issued_on": "2025-06-01",
    }
    merged.update(values)
    return ("asset", "recall-add", code, *flags(**merged))


def claim_args(code: str, **values: str | None) -> tuple[str, ...]:
    return ("asset", "warranty-file", code, *flags(asset="A-01", **values))


def test_register_linked_to_equipment_and_zone(cli: Cli) -> None:
    seed_zone(cli)
    cli.ok("equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01")
    asset = seed_asset(cli, kind=None, equipment="EQ-01", zone="T-01")
    assert asset["kind"] == "aed"  # inherited from the linked equipment
    assert asset["equipment_code"] == "EQ-01"
    assert asset["zone_code"] == "T-01"
    assert asset["status"] == "in_service"
    assert asset["warranty_expires_on"] == "2027-01-15"
    shown = cli.ok("asset", "show", "A-01", "--as-of", "2025-01-15")
    assert shown["book_value_cents"] == 120000
    assert shown["accumulated_depreciation_cents"] == 0
    assert shown["months_elapsed"] == 0
    assert shown["open_recalls"] == []
    assert shown["warranty_claims"] == []


def test_register_refusals(cli: Cli) -> None:
    seed_asset(cli)
    assert cli.error("asset", "add", "A-01", *flags(**_add_values())) == ("duplicate_asset_code")
    clash = _add_values(serial_number="sn-a-01")
    assert cli.error("asset", "add", "A-02", *flags(**clash)) == "duplicate_serial_number"
    salvage = _add_values(serial_number="SN-2", salvage_cents="120000")
    assert cli.error("asset", "add", "A-02", *flags(**salvage), exit_code=2) == (
        "salvage_not_below_cost"
    )
    free = _add_values(serial_number="SN-3", purchase_cost_cents="0", salvage_cents="0")
    assert cli.error("asset", "add", "A-03", *flags(**free), exit_code=2) == "out_of_range"
    long_life = _add_values(serial_number="SN-4", useful_life_months="241")
    assert cli.error("asset", "add", "A-04", *flags(**long_life), exit_code=2) == "out_of_range"
    future = _add_values(serial_number="SN-5", acquired_on="2999-01-01")
    assert cli.error("asset", "add", "A-05", *flags(**future), exit_code=2) == "date_in_future"
    no_kind = _add_values(serial_number="SN-6", kind=None)
    assert cli.error("asset", "add", "A-06", *flags(**no_kind), exit_code=2) == "missing_field"
    ghost = _add_values(serial_number="SN-7", equipment="EQ-99")
    assert cli.error("asset", "add", "A-07", *flags(**ghost)) == "equipment_not_found"
    bad_zone = _add_values(serial_number="SN-8", zone="T-99")
    assert cli.error("asset", "add", "A-08", *flags(**bad_zone)) == "zone_not_found"
    assert cli.error("asset", "show", "A-99") == "asset_not_found"


def _add_values(**overrides: str | None) -> dict[str, str | bool | None]:
    values: dict[str, str | bool | None] = {
        "name": "Spare AED",
        "kind": "aed",
        "manufacturer": "CardioPeak",
        "serial_number": "SN-X",
        "acquired_on": "2025-01-15",
        "purchase_cost_cents": "120000",
        "salvage_cents": "20000",
        "useful_life_months": "10",
    }
    values.update(overrides)
    return values


def test_kind_mismatch_with_linked_equipment(cli: Cli) -> None:
    cli.ok("equipment", "add", "EQ-02", "--name", "Patrol radio", "--kind", "radio")
    mismatch = _add_values(serial_number="SN-R1", equipment="EQ-02")
    assert cli.error("asset", "add", "A-10", *flags(**mismatch), exit_code=2) == (
        "asset_kind_mismatch"
    )


def test_straight_line_schedule_exact_cents(cli: Cli) -> None:
    seed_asset(cli)
    schedule = cli.ok("asset", "schedule", "A-01")
    assert schedule["depreciable_base_cents"] == 100000
    assert schedule["total_depreciation_cents"] == 100000
    rows = schedule["rows"]
    assert len(rows) == 10
    assert [row["depreciation_cents"] for row in rows] == [10000] * 10
    assert rows[0] == {
        "month": 1,
        "period_end": "2025-02-15",
        "depreciation_cents": 10000,
        "accumulated_cents": 10000,
        "book_value_cents": 110000,
    }
    assert rows[-1]["period_end"] == "2025-11-15"
    assert rows[-1]["accumulated_cents"] == 100000
    assert rows[-1]["book_value_cents"] == 20000  # exactly salvage, never below


def test_straight_line_remainder_lands_in_final_month(cli: Cli) -> None:
    seed_asset(
        cli,
        "A-20",
        acquired_on="2025-01-31",
        purchase_cost_cents="100000",
        salvage_cents="0",
        useful_life_months="3",
    )
    rows = cli.ok("asset", "schedule", "A-20")["rows"]
    assert [row["depreciation_cents"] for row in rows] == [33333, 33333, 33334]
    assert sum(row["depreciation_cents"] for row in rows) == 100000
    # Month-end acquisition clamps period ends to each month's last day.
    assert [row["period_end"] for row in rows] == ["2025-02-28", "2025-03-31", "2025-04-30"]


def test_declining_balance_schedule(cli: Cli) -> None:
    seed_asset(
        cli,
        "A-21",
        purchase_cost_cents="100000",
        salvage_cents="10000",
        useful_life_months="10",
        method="declining_balance",
    )
    rows = cli.ok("asset", "schedule", "A-21")["rows"]
    assert [row["depreciation_cents"] for row in rows[:3]] == [20000, 16000, 12800]
    assert [row["book_value_cents"] for row in rows[:3]] == [80000, 64000, 51200]
    assert sum(row["depreciation_cents"] for row in rows) == 90000
    assert rows[-1]["book_value_cents"] == 10000
    assert all(row["book_value_cents"] >= 10000 for row in rows)
    amounts = [row["depreciation_cents"] for row in rows]
    # The final month plugs exactly down to salvage.
    assert amounts == [20000, 16000, 12800, 10240, 8192, 6554, 5243, 4194, 3355, 3422]


def test_book_value_as_of_anniversaries(cli: Cli) -> None:
    seed_asset(cli)
    day_before = cli.ok("asset", "show", "A-01", "--as-of", "2025-04-14")
    assert day_before["months_elapsed"] == 2
    assert day_before["book_value_cents"] == 100000
    anniversary = cli.ok("asset", "show", "A-01", "--as-of", "2025-04-15")
    assert anniversary["months_elapsed"] == 3
    assert anniversary["accumulated_depreciation_cents"] == 30000
    assert anniversary["book_value_cents"] == 90000
    assert anniversary["fully_depreciated"] is False
    past_life = cli.ok("asset", "show", "A-01", "--as-of", "2026-06-01")
    assert past_life["months_elapsed"] == 10
    assert past_life["book_value_cents"] == 20000
    assert past_life["fully_depreciated"] is True
    early = cli.error("asset", "show", "A-01", "--as-of", "2025-01-14", exit_code=2)
    assert early == "date_before_acquisition"


def test_list_filters_and_fully_depreciated(cli: Cli) -> None:
    seed_zone(cli)
    seed_asset(cli, "A-01", zone="T-01")
    seed_radio(cli)
    everything = cli.ok("asset", "list", "--as-of", "2025-11-15")
    assert [row["code"] for row in everything] == ["A-01", "A-02"]
    radios = cli.ok("asset", "list", "--kind", "radio", "--as-of", "2025-11-15")
    assert [row["code"] for row in radios] == ["A-02"]
    assert radios[0]["book_value_cents"] == 58000
    zoned = cli.ok("asset", "list", "--zone", "T-01", "--as-of", "2025-11-15")
    assert [row["code"] for row in zoned] == ["A-01"]
    done = cli.ok("asset", "list", "--fully-depreciated", "--as-of", "2025-11-15")
    assert [row["code"] for row in done] == ["A-01"]
    not_yet = cli.ok("asset", "list", "--fully-depreciated", "--as-of", "2025-06-01")
    assert not_yet == []
    in_service = cli.ok("asset", "list", "--status", "in_service", "--as-of", "2025-11-15")
    assert len(in_service) == 2


def test_portfolio_by_status_and_kind(cli: Cli) -> None:
    seed_asset(cli, "A-01")
    seed_radio(cli)
    seed_asset(cli, "A-03", serial_number="SN-OLD")
    cli.ok("asset", "retire", "A-03", "--reason", "Battery swelling", "--retired-on", "2025-04-15")
    code, summary, _ = cli.json("asset", "portfolio", "--as-of", "2025-11-15")
    assert code == 0
    assert summary["asset_count"] == 3
    assert summary["total_cost_cents"] == 300000
    # A-01 at salvage 20000, A-02 58000, A-03 frozen at retirement 90000.
    assert summary["total_book_value_cents"] == 168000
    assert summary["in_service_book_value_cents"] == 78000
    assert summary["by_status"]["in_service"] == {
        "count": 2,
        "cost_cents": 180000,
        "accumulated_cents": 102000,
        "book_value_cents": 78000,
    }
    assert summary["by_status"]["retired"]["book_value_cents"] == 90000
    assert summary["by_kind"]["aed"]["count"] == 2
    assert summary["by_kind"]["radio"]["book_value_cents"] == 58000
    assert summary["fully_depreciated"] == ["A-01"]
    assert summary["quarantined"] == []


def test_retire_and_dispose_gain(cli: Cli) -> None:
    seed_asset(cli)
    retired = cli.ok(
        "asset", "retire", "A-01", "--reason", "Replaced by CP-10", "--retired-on", "2025-04-15"
    )
    assert retired["status"] == "retired"
    assert retired["retirement_reason"] == "Replaced by CP-10"
    assert retired["book_value_cents"] == 90000
    # Book value stays frozen at retirement however late the question.
    later = cli.ok("asset", "show", "A-01", "--as-of", "2026-01-01")
    assert later["book_value_cents"] == 90000
    disposed = cli.ok(
        "asset", "dispose", "A-01", "--proceeds-cents", "95000", "--disposed-on", "2025-05-01"
    )
    assert disposed["status"] == "disposed"
    assert disposed["disposal_proceeds_cents"] == 95000
    assert disposed["gain_loss_cents"] == 5000


def test_dispose_at_a_loss_and_refusals(cli: Cli) -> None:
    seed_asset(cli)
    early = cli.error(
        "asset", "dispose", "A-01", "--proceeds-cents", "1000", "--disposed-on", "2025-02-01"
    )
    assert early == "asset_not_retired"
    before = cli.error(
        "asset",
        "retire",
        "A-01",
        "--reason",
        "Too soon",
        "--retired-on",
        "2025-01-01",
        exit_code=2,
    )
    assert before == "date_before_acquisition"
    cli.ok("asset", "retire", "A-01", "--reason", "Cracked case", "--retired-on", "2025-04-15")
    again = cli.error("asset", "retire", "A-01", "--reason", "Again", "--retired-on", "2025-04-16")
    assert again == "asset_not_active"
    backwards = cli.error(
        "asset",
        "dispose",
        "A-01",
        "--proceeds-cents",
        "1000",
        "--disposed-on",
        "2025-04-01",
        exit_code=2,
    )
    assert backwards == "date_before_retirement"
    negative = cli.error(
        "asset",
        "dispose",
        "A-01",
        "--proceeds-cents=-5",
        "--disposed-on",
        "2025-05-01",
        exit_code=2,
    )
    assert negative == "out_of_range"
    disposed = cli.ok(
        "asset", "dispose", "A-01", "--proceeds-cents", "40000", "--disposed-on", "2025-05-01"
    )
    assert disposed["gain_loss_cents"] == -50000


def test_return_requires_quarantine(cli: Cli) -> None:
    seed_asset(cli)
    assert cli.error("asset", "return", "A-01") == "asset_not_quarantined"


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


def test_receiving_serials_registers_assets(cli: Cli) -> None:
    seed_zone(cli)
    seed_order(cli)
    cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    received = cli.ok(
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
    first = cli.ok("asset", "show", "AED-001", "--as-of", "2025-10-20")
    assert first["serial_number"] == "CP-100"
    assert first["purchase_cost_cents"] == 120000  # the line's unit cost
    assert first["acquired_on"] == "2025-10-20"
    assert first["zone_code"] == "T-01"
    assert first["warranty_expires_on"] == "2027-10-20"
    second = cli.ok("asset", "show", "AED-002", "--as-of", "2025-11-20")
    assert second["book_value_cents"] == 110000
    # A later receipt under the same prefix continues the numbering.
    more = cli.ok(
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


def seed_recall_fleet(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    seed_asset(cli, "A-02", serial_number="CP-101")
    seed_asset(cli, "A-03", serial_number="CP-200", model="CP-8")
    seed_asset(cli, "A-04", serial_number="ZZ-100", manufacturer="OtherMaker")


def test_recall_prefix_quarantines_matches(cli: Cli) -> None:
    seed_recall_fleet(cli)
    code, notice, _ = cli.json(
        *recall_args(
            "RC-01",
            manufacturer="cardiopeak",
            model="CP-9",
            serial_prefix="CP-10",
            severity="critical",
            description="Battery connector overheats",
        ),
    )
    assert code == 1  # quarantined assets are a negative answer
    assert notice["affected_assets"] == ["A-01", "A-02"]
    assert notice["affected_count"] == 2
    assert notice["quarantined_count"] == 2
    assert cli.ok("asset", "show", "A-01")["status"] == "quarantined"
    assert cli.ok("asset", "show", "A-03")["status"] == "in_service"  # other model
    assert cli.ok("asset", "show", "A-04")["status"] == "in_service"  # other maker
    shown = cli.ok("asset", "show", "A-02")
    assert shown["open_recalls"] == ["RC-01"]
    code, affected, _ = cli.json("asset", "recall-affected", "RC-01")
    assert code == 1
    assert [row["asset_code"] for row in affected] == ["A-01", "A-02"]
    assert affected[0]["serial_number"] == "CP-100"
    code, summary, _ = cli.json("asset", "portfolio", "--as-of", "2025-06-01")
    assert code == 1
    assert summary["quarantined"] == ["A-01", "A-02"]
    listed = cli.ok("asset", "recall-list", "--status", "open")
    assert listed[0]["affected_count"] == 2
    assert listed[0]["uncleared_count"] == 2


def test_recall_range_matching_skips_retired(cli: Cli) -> None:
    seed_recall_fleet(cli)
    cli.ok("asset", "retire", "A-02", "--reason", "Dropped", "--retired-on", "2025-03-01")
    code, notice, _ = cli.json(*recall_args("RC-02", serial_from="CP-100", serial_to="CP-199"))
    assert code == 1
    # A-02 is retired and A-03's serial sits above the range.
    assert notice["affected_assets"] == ["A-01"]
    assert notice["quarantined_assets"] == ["A-01"]


def test_recall_scope_refusals(cli: Cli) -> None:
    seed_asset(cli)
    no_scope = cli.error(*recall_args(severity="low"), exit_code=2)
    assert no_scope == "serial_scope_required"
    half_range = cli.error(
        *recall_args(
            "RC-01",
            serial_from="CP-100",
            severity="low",
        ),
        exit_code=2,
    )
    assert half_range == "serial_range_incomplete"
    reversed_range = cli.error(
        *recall_args(
            "RC-01",
            serial_from="CP-200",
            serial_to="CP-100",
            severity="low",
        ),
        exit_code=2,
    )
    assert reversed_range == "serial_range_reversed"
    nobody = cli.ok(
        *recall_args(
            "RC-01",
            serial_prefix="NOPE",
            severity="low",
        ),
    )
    assert nobody["affected_count"] == 0
    cleared = cli.ok("asset", "recall-clear", "RC-01", "--note", "No units held")
    assert cleared["status"] == "cleared"
    assert cleared["cleared_count"] == 0
    assert cli.error("asset", "recall-clear", "RC-01", "--note", "Again", exit_code=2) == (
        "no_changes"
    )
    assert cli.error("asset", "recall-affected", "RC-99") == "recall_not_found"


def test_quarantine_blocks_retire_and_return_until_cleared(cli: Cli) -> None:
    seed_recall_fleet(cli)
    cli.json(
        *recall_args(
            "RC-01",
            serial_prefix="CP-10",
            severity="critical",
        ),
    )
    retire = cli.error(
        "asset", "retire", "A-01", "--reason", "Scrap it", "--retired-on", "2025-06-02"
    )
    assert retire == "asset_under_open_recall"
    assert cli.error("asset", "return", "A-01") == "asset_under_open_recall"
    wrong_asset = cli.error(
        "asset", "recall-clear", "RC-01", "--note", "Inspected", "--asset", "A-03"
    )
    assert wrong_asset == "asset_not_under_recall"
    one = cli.ok(
        "asset",
        "recall-clear",
        "RC-01",
        *flags(note="Connector replaced", asset="A-01", cleared_on="2025-06-10"),
    )
    assert one["status"] == "open"  # A-02 still uncleared
    assert one["cleared_assets"] == ["A-01"]
    assert cli.ok("asset", "show", "A-01")["status"] == "quarantined"
    back = cli.ok("asset", "return", "A-01")
    assert back["status"] == "in_service"
    assert cli.error("asset", "return", "A-02") == "asset_under_open_recall"
    bulk = cli.ok(
        "asset", "recall-clear", "RC-01", "--note", "Batch inspected", "--cleared-on", "2025-06-11"
    )
    assert bulk["status"] == "cleared"
    assert bulk["cleared_assets"] == ["A-02"]
    assert bulk["cleared_on"] == "2025-06-11"
    code, affected, _ = cli.json("asset", "recall-affected")
    assert code == 1  # A-02 cleared but not yet returned to service
    cli.ok("asset", "return", "A-02")
    code, affected, _ = cli.json("asset", "recall-affected")
    assert code == 0
    assert [row["inspection_note"] for row in affected] == [
        "Connector replaced",
        "Batch inspected",
    ]


def test_second_recall_on_quarantined_asset(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    first = cli.json(
        *recall_args(
            "RC-01",
            serial_prefix="CP-",
        ),
    )[1]
    assert first["quarantined_count"] == 1
    second = cli.ok(
        *recall_args(
            "RC-02",
            serial_prefix="CP-1",
            severity="medium",
            issued_on="2025-06-05",
        ),
    )
    # Already quarantined: affected again, but not newly quarantined.
    assert second["affected_assets"] == ["A-01"]
    assert second["quarantined_count"] == 0
    cli.ok("asset", "recall-clear", "RC-01", "--note", "First fix applied")
    assert cli.error("asset", "return", "A-01") == "asset_under_open_recall"
    cli.ok("asset", "recall-clear", "RC-02", "--note", "Second fix applied")
    assert cli.ok("asset", "return", "A-01")["status"] == "in_service"


def test_warranty_claim_lifecycle(cli: Cli) -> None:
    seed_asset(cli)
    claim = cli.ok(
        *claim_args(
            "WC-01",
            claimed_on="2025-08-01",
            description="Pads fail self-test",
            cost_covered_cents="30000",
        ),
    )
    assert claim["status"] == "filed"
    assert claim["asset_code"] == "A-01"
    skip = cli.error(
        "asset", "warranty-advance", "WC-01", "resolved", "--note", "Fixed", "--on", "2025-08-05"
    )
    assert skip == "invalid_state_transition"
    approved = cli.ok("asset", "warranty-advance", "WC-01", "approved", "--on", "2025-08-03")
    assert approved["status"] == "approved"
    assert approved["resolved_on"] is None
    no_note = cli.error(
        "asset", "warranty-advance", "WC-01", "resolved", "--on", "2025-08-10", exit_code=2
    )
    assert no_note == "missing_field"
    resolved = cli.ok(
        "asset",
        "warranty-advance",
        "WC-01",
        "resolved",
        *flags(note="Pads replaced under warranty", on="2025-08-10"),
    )
    assert resolved["status"] == "resolved"
    assert resolved["resolved_on"] == "2025-08-10"
    assert resolved["resolution_note"] == "Pads replaced under warranty"
    shown = cli.ok("asset", "show", "A-01")
    assert [row["code"] for row in shown["warranty_claims"]] == ["WC-01"]
    terminal = cli.error("asset", "warranty-advance", "WC-01", "approved", "--on", "2025-08-11")
    assert terminal == "invalid_state_transition"


def test_warranty_window_and_coverage_refusals(cli: Cli) -> None:
    seed_asset(cli, warranty_months="12")  # acquired 2025-01-15
    expiry_day = cli.ok(
        *claim_args("WC-01", claimed_on="2026-01-15", description="Last covered day"),
    )
    assert expiry_day["claimed_on"] == "2026-01-15"
    too_late = cli.error(
        *claim_args("WC-02", claimed_on="2026-01-16", description="One day late"),
        exit_code=2,
    )
    assert too_late == "outside_warranty_window"
    too_early = cli.error(
        *claim_args("WC-02", claimed_on="2025-01-14", description="Before purchase"),
        exit_code=2,
    )
    assert too_early == "outside_warranty_window"
    over_cover = cli.error(
        *claim_args(
            "WC-02",
            claimed_on="2025-06-01",
            description="Gold-plated repair",
            cost_covered_cents="120001",
        ),
        exit_code=2,
    )
    assert over_cover == "coverage_exceeds_cost"
    denied = cli.ok(
        *claim_args("WC-02", claimed_on="2025-06-01", description="Cosmetic scratch"),
    )
    assert denied["cost_covered_cents"] == 0
    outcome = cli.ok(
        "asset",
        "warranty-advance",
        "WC-02",
        "denied",
        *flags(note="Cosmetic damage is not covered", on="2025-06-04"),
    )
    assert outcome["status"] == "denied"
    assert outcome["resolved_on"] == "2025-06-04"
    cli.ok("asset", "retire", "A-01", "--reason", "End of life", "--retired-on", "2025-07-01")
    retired_claim = cli.error(
        *claim_args("WC-03", claimed_on="2025-07-02", description="Too late now"),
    )
    assert retired_claim == "asset_not_active"
    assert cli.error("asset", "warranty-advance", "WC-99", "approved") == "warranty_not_found"


def test_asset_mutations_require_actor_and_audit(cli: Cli) -> None:
    refused = cli.error("asset", "add", "A-01", *flags(**_add_values()), actor=None, exit_code=2)
    assert refused == "actor_required"
    seed_asset(cli)
    cli.json(
        *recall_args(
            "RC-01",
            serial_prefix="SN-",
        ),
    )
    entries = cli.ok("audit", "list", "--entity", "asset")
    assert [(entry["action"], entry["actor"]) for entry in entries] == [("create", "dispatch")]
    recall_entries = cli.ok("audit", "list", "--entity", "recall_notice")
    assert [entry["action"] for entry in recall_entries] == ["recall_issue", "create"]
    assert recall_entries[0]["detail"]["quarantined"] == ["A-01"]


def test_asset_text_output(cli: Cli) -> None:
    seed_asset(cli)
    code, out, _ = cli.run("asset", "list", "--as-of", "2025-04-15")
    assert code == 0
    assert "A-01" in out
    assert "90000" in out
    code, out, _ = cli.run("asset", "portfolio", "--as-of", "2025-04-15")
    assert code == 0
    assert "in_service_book_value_cents" in out


def test_month_end_acquisition_anniversaries(cli: Cli) -> None:
    seed_asset(
        cli,
        "A-30",
        acquired_on="2025-01-31",
        purchase_cost_cents="30000",
        salvage_cents="0",
        useful_life_months="3",
    )
    assert cli.ok("asset", "show", "A-30", "--as-of", "2025-02-27")["months_elapsed"] == 0
    february = cli.ok("asset", "show", "A-30", "--as-of", "2025-02-28")
    assert february["months_elapsed"] == 1
    assert february["book_value_cents"] == 20000
    assert cli.ok("asset", "show", "A-30", "--as-of", "2025-03-30")["months_elapsed"] == 1
    assert cli.ok("asset", "show", "A-30", "--as-of", "2025-03-31")["months_elapsed"] == 2


def test_one_month_life_both_methods(cli: Cli) -> None:
    seed_asset(
        cli, "A-31", purchase_cost_cents="50000", salvage_cents="5000", useful_life_months="1"
    )
    straight = cli.ok("asset", "schedule", "A-31")["rows"]
    assert [row["depreciation_cents"] for row in straight] == [45000]
    seed_asset(
        cli,
        "A-32",
        serial_number="SN-32",
        purchase_cost_cents="50000",
        salvage_cents="5000",
        useful_life_months="1",
        method="declining_balance",
    )
    declining = cli.ok("asset", "schedule", "A-32")["rows"]
    assert declining[0]["book_value_cents"] == 5000


def test_asset_search_matches_register_fields(cli: Cli) -> None:
    seed_recall_fleet(cli)
    by_serial = cli.ok("asset", "list", "--search", "CP-101")
    assert [row["code"] for row in by_serial] == ["A-02"]
    by_maker = cli.ok("asset", "list", "--search", "othermaker")
    assert [row["code"] for row in by_maker] == ["A-04"]
    by_model = cli.ok("asset", "list", "--search", "CP-8")
    assert [row["code"] for row in by_model] == ["A-03"]
    # LIKE wildcards in the search text match literally, not as patterns.
    assert cli.ok("asset", "list", "--search", "CP%") == []
    assert cli.ok("asset", "list", "--search", "no such asset") == []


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


def test_portfolio_lifecycle_aggregates(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    seed_order(cli)
    cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    cli.ok(*receive_args(line="2", quantity="1", received_on="2025-10-20"))
    cli.ok(
        *claim_args(
            "WC-01", claimed_on="2025-08-01", description="Pads", cost_covered_cents="30000"
        )
    )
    cli.ok("asset", "warranty-advance", "WC-01", "approved", "--on", "2025-08-03")
    cli.json(*recall_args(serial_prefix="CP-", severity="critical"))
    code, summary, _ = cli.json("asset", "portfolio", "--as-of", "2025-11-01")
    assert code == 1
    assert summary["open_recalls"] == 1
    assert summary["open_purchase_orders"] == 1
    # Line 1 untouched (360000) plus one radio outstanding (45000).
    assert summary["orders_outstanding_cents"] == 405000
    assert summary["warranty_claims_by_status"] == {"approved": 1}
    assert summary["warranty_covered_cents"] == 30000


def test_warranty_approval_adjusts_covered_cost(cli: Cli) -> None:
    seed_asset(cli)
    cli.ok(
        *claim_args(
            "WC-01", claimed_on="2025-08-01", description="Battery", cost_covered_cents="10000"
        )
    )
    over = cli.error(
        "asset",
        "warranty-advance",
        "WC-01",
        "approved",
        *flags(on="2025-08-03", cost_covered_cents="120001"),
        exit_code=2,
    )
    assert over == "coverage_exceeds_cost"
    approved = cli.ok(
        "asset",
        "warranty-advance",
        "WC-01",
        "approved",
        *flags(on="2025-08-03", cost_covered_cents="25000"),
    )
    assert approved["cost_covered_cents"] == 25000


def test_cleared_quarantined_asset_can_retire(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    cli.json(*recall_args(serial_prefix="CP-"))
    cli.ok("asset", "recall-clear", "RC-01", "--note", "Inspected; connector worn out")
    retired = cli.ok(
        "asset", "retire", "A-01", "--reason", "Not worth repair", "--retired-on", "2025-06-15"
    )
    assert retired["status"] == "retired"
