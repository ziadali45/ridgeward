"""Asset register: registration, depreciation, retirement, and search."""

from __future__ import annotations

from conftest import Cli, flags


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


def seed_recall_fleet(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    seed_asset(cli, "A-02", serial_number="CP-101")
    seed_asset(cli, "A-03", serial_number="CP-200", model="CP-8")
    seed_asset(cli, "A-04", serial_number="ZZ-100", manufacturer="OtherMaker")


def test_register_linked_to_equipment_and_zone(zone_cli: Cli) -> None:
    zone_cli.ok(
        "equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01"
    )
    asset = seed_asset(zone_cli, kind=None, equipment="EQ-01", zone="T-01")
    assert asset["kind"] == "aed"  # inherited from the linked equipment
    assert asset["equipment_code"] == "EQ-01"
    assert asset["zone_code"] == "T-01"
    assert asset["status"] == "in_service"
    assert asset["warranty_expires_on"] == "2027-01-15"
    shown = zone_cli.ok("asset", "show", "A-01", "--as-of", "2025-01-15")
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


def test_list_filters_and_fully_depreciated(zone_cli: Cli) -> None:
    seed_asset(zone_cli, "A-01", zone="T-01")
    seed_radio(zone_cli)
    everything = zone_cli.ok("asset", "list", "--as-of", "2025-11-15")
    assert [row["code"] for row in everything] == ["A-01", "A-02"]
    radios = zone_cli.ok("asset", "list", "--kind", "radio", "--as-of", "2025-11-15")
    assert [row["code"] for row in radios] == ["A-02"]
    assert radios[0]["book_value_cents"] == 58000
    zoned = zone_cli.ok("asset", "list", "--zone", "T-01", "--as-of", "2025-11-15")
    assert [row["code"] for row in zoned] == ["A-01"]
    done = zone_cli.ok("asset", "list", "--fully-depreciated", "--as-of", "2025-11-15")
    assert [row["code"] for row in done] == ["A-01"]
    not_yet = zone_cli.ok("asset", "list", "--fully-depreciated", "--as-of", "2025-06-01")
    assert not_yet == []
    in_service = zone_cli.ok("asset", "list", "--status", "in_service", "--as-of", "2025-11-15")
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
