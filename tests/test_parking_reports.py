"""Parking reports: summary, occupancy, revenue, shuttle, exact cents."""

from __future__ import annotations

from conftest import Cli
from parking_support import (
    DAY,
    exit_at,
    finish_early_run,
    finish_run,
    parking_answer,
    parking_ok,
    refund_permit,
    seed_entry,
    seed_incident,
    seed_lot,
    seed_permit,
    seed_route,
    seed_run,
    seed_schedule,
    seed_stop,
    tow_incident,
)


def _seed_busy_day(cli: Cli) -> None:
    """One exact day: permit, two exits, a tow, two runs, one open incident."""
    seed_permit(cli, sold_on=DAY)
    seed_entry(cli, plate="AB123")
    exit_at(cli, "ENT-01", f"{DAY}T17:30")
    seed_entry(cli, "ENT-02", plate="XY987", entered_at=f"{DAY}T08:05")
    exit_at(cli, "ENT-02", f"{DAY}T10:15")
    seed_entry(cli, "ENT-03", plate="ZZ999", entered_at=f"{DAY}T06:00")
    seed_incident(cli, plate="ZZ999")
    tow_incident(cli)
    seed_incident(cli, "INC-P2", kind="blocked", description="Lane blocked by snowbank")
    seed_route(cli)
    seed_stop(cli)
    seed_schedule(cli)
    seed_run(cli)
    finish_run(cli)
    seed_run(cli, "RUN-02", scheduled_start=f"{DAY}T09:30", scheduled_end=f"{DAY}T10:10")
    finish_early_run(cli)


def test_summary_counts_money_and_attention(parking: Cli) -> None:
    _seed_busy_day(parking)
    summary = parking_answer(parking, 1, "summary", "--as-of", DAY)
    assert summary["lots_total"] == 1
    assert summary["open_capacity"] == 10
    assert summary["vehicles_inside"] == 0
    assert summary["entries_on_day"] == 3
    assert summary["exits_on_day"] == 2
    assert summary["towed_on_day"] == 1
    assert summary["overstays_on_day"] == 1
    # Permit exit: 2000 overstay. Hourly exit 08:05-10:15: 115
    # billable minutes, two started hours, 1000 cents.
    assert summary["exit_fee_cents_on_day"] == 3000
    assert summary["overstay_cents_on_day"] == 2000
    assert summary["permits_active_on_day"] == 1
    assert summary["permits_active_by_kind_on_day"] == {
        "season": 1,
        "day": 0,
        "employee": 0,
    }
    assert summary["permit_cents_on_day"] == 10000
    assert summary["tow_fee_cents_on_day"] == 12500
    assert summary["net_cents_on_day"] == 25500
    assert summary["incidents_open"] == 1
    assert summary["runs_completed_on_day"] == 2
    assert summary["passengers_on_day"] == 42
    assert summary["late_runs_on_day"] == 1
    # Attention: one open incident plus one late run; no full lot.
    assert summary["attention"] == 2
    quiet = parking_answer(parking, 1, "summary", "--as-of", "2026-01-11")
    assert quiet["entries_on_day"] == 0
    assert quiet["net_cents_on_day"] == 0
    # The still-open incident follows the desk into the next day.
    assert quiet["attention"] == 1


def test_occupancy_report_totals_and_full_exit(parking: Cli) -> None:
    seed_lot(
        parking,
        "LOT-S",
        capacity="2",
        ev_spaces="1",
        accessible_spaces="0",
        hourly_cents="0",
        max_stay_minutes="0",
    )
    seed_entry(parking, plate="AA101")
    seed_entry(parking, "ENT-02", lot="LOT-S", plate="AA202", entered_at=f"{DAY}T08:05")
    seed_entry(
        parking,
        "ENT-03",
        lot="LOT-S",
        plate="AA303",
        space_kind="ev",
        entered_at=f"{DAY}T08:10",
    )
    report = parking_answer(parking, 1, "occupancy")
    assert report["lots"] == 2
    assert report["capacity"] == 12
    assert report["occupancy"] == 3
    assert report["free_spaces"] == 9
    assert report["occupancy_pct_x10"] == 250
    assert report["lots_full"] == 1
    rows = {row["lot_code"]: row for row in report["rows"]}
    assert rows["LOT-S"]["is_full"] is True
    assert rows["LOT-A"]["occupancy_pct_x10"] == 100
    single = parking_answer(parking, 0, "occupancy", "--lot", "LOT-A")
    assert single["lots"] == 1
    assert single["attention"] == 0


def test_revenue_by_lot_and_day_nets_refunds(parking: Cli) -> None:
    _seed_busy_day(parking)
    refund_permit(parking)
    by_lot = parking_ok(parking, "revenue", "--by", "lot")
    rows = {row["group"]: row for row in by_lot["rows"]}
    # The all-lots permit and its refund ride under ALL; exit and
    # tow money belong to LOT-A.
    assert rows["ALL"]["permit_cents"] == 10000
    assert rows["ALL"]["refund_cents"] == 4000
    assert rows["ALL"]["net_cents"] == 6000
    assert rows["LOT-A"]["base_cents"] == 1000
    assert rows["LOT-A"]["overstay_cents"] == 2000
    assert rows["LOT-A"]["tow_fee_cents"] == 12500
    assert rows["LOT-A"]["net_cents"] == 15500
    assert by_lot["totals"]["net_cents"] == 21500
    by_day = parking_ok(parking, "revenue", "--by", "day")
    days = {row["group"]: row for row in by_day["rows"]}
    assert days[DAY]["net_cents"] == 25500
    assert days["2026-01-15"]["refund_cents"] == 4000
    assert days["2026-01-15"]["net_cents"] == -4000
    windowed = parking_ok(parking, "revenue", "--by", "day", "--from-on", DAY, "--to-on", DAY)
    assert [row["group"] for row in windowed["rows"]] == [DAY]
    assert windowed["totals"]["net_cents"] == 25500


def test_shuttle_report_load_delay_and_attention(parking: Cli) -> None:
    _seed_busy_day(parking)
    report = parking_answer(parking, 1, "shuttle-report", "--from-on", DAY, "--to-on", DAY)
    assert report["runs_completed"] == 2
    assert report["boarded"] == 42
    assert report["late_runs"] == 1
    assert report["attention"] == 1
    row = report["rows"][0]
    assert row["route_code"] == "RT-01"
    assert row["stops"] == 1
    assert row["schedules"] == 1
    assert row["departures_per_day"] == 21
    assert row["seats_offered"] == 80
    # 42 boarded over 80 seats is 52.5 percent, exact tenths.
    assert row["load_pct_x10"] == 525
    # Delays +20 and -5 average +7.5 minutes, signed tenths.
    assert row["delay_minutes_total"] == 15
    assert row["average_delay_minutes_x10"] == 75
    assert row["on_time_runs"] == 1
    empty = parking_answer(
        parking, 0, "shuttle-report", "--from-on", "2026-02-01", "--to-on", "2026-02-02"
    )
    assert empty["rows"][0]["runs"] == 0
    assert empty["rows"][0]["load_pct_x10"] is None
    assert empty["attention"] == 0


def test_reports_on_empty_and_closed_lots(parking: Cli) -> None:
    empty_revenue = parking_ok(
        parking, "revenue", "--by", "day", "--from-on", "2026-03-01", "--to-on", "2026-03-02"
    )
    assert empty_revenue["rows"] == []
    assert empty_revenue["totals"]["net_cents"] == 0
    assert empty_revenue["totals"]["permit_cents"] == 0
    parking_ok(parking, "lot-update", "LOT-A", "--status", "closed")
    summary = parking_answer(parking, 0, "summary", "--as-of", DAY)
    assert summary["lots_closed"] == 1
    assert summary["lots_open"] == 0
    assert summary["open_capacity"] == 0
    assert summary["vehicles_inside"] == 0
    assert summary["occupancy_pct_x10"] == 0
    assert summary["attention"] == 0
    occupancy = parking_answer(parking, 0, "occupancy", "--lot", "LOT-A")
    assert occupancy["rows"][0]["status"] == "closed"
    assert occupancy["capacity"] == 10
    assert occupancy["free_spaces"] == 10
    shuttle = parking_answer(parking, 0, "shuttle-report")
    assert shuttle["rows"] == []
    assert shuttle["boarded"] == 0
    assert shuttle["attention"] == 0
