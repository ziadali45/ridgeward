"""Asset depreciation schedules, book value, and portfolio totals."""

from conftest import Cli, answer
from test_asset_register import seed_asset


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
    early = cli.validation_error("asset", "show", "A-01", "--as-of", "2025-01-14")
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
    summary = answer(cli, 0, "asset", "portfolio", "--as-of", "2025-11-15")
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
