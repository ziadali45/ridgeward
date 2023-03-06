"""Lodge reports: summary, occupancy, revenue, housekeeping."""

from __future__ import annotations

from conftest import Cli
from lodge_support import (
    DAY,
    as_dict,
    as_list,
    check_in,
    confirm,
    lodge_answer,
    lodge_ok,
    ready_room,
    seed_lodge_base,
    seed_reservation,
    seed_task,
)


def _in_house(cli: Cli) -> None:
    """RES-01 in house in RM-101, RES-02 held for the same nights."""
    seed_lodge_base(cli)
    seed_reservation(cli)
    seed_reservation(cli, "RES-02", guest="Ben Ito")
    confirm(cli)
    ready_room(cli)
    check_in(cli)


def test_summary_counts_day_and_attention(cli: Cli) -> None:
    _in_house(cli)
    report = as_dict(lodge_ok(cli, "summary", "--as-of", DAY))
    assert (
        report["properties_open"],
        report["rooms_total"],
        report["rooms_occupied"],
        report["rooms_dirty"],
        report["rooms_ready"],
    ) == (1, 2, 1, 1, 0)
    assert (
        report["in_house"],
        report["guests_in_house"],
        report["departures_on_day"],
        report["room_cents_on_day"],
        report["deposits_held_cents"],
    ) == (1, 2, 0, 39996, 5000)
    assert report["attention"] == 0
    seed_task(cli, "HK-09", room="RM-102")  # due 9 January, still pending
    flagged = as_dict(lodge_answer(cli, 1, "summary", "--as-of", DAY))
    assert (flagged["tasks_overdue"], flagged["tasks_open"], flagged["attention"]) == (1, 1, 1)
    assert as_dict(flagged["rooms_by_status"])["occupied"] == 1
    assert as_dict(flagged["reservations_by_status"])["checked_in"] == 1


def test_occupancy_sold_out_window_exits_1(cli: Cli) -> None:
    _in_house(cli)
    report = as_dict(lodge_answer(cli, 1, "occupancy", "--from-on", DAY, "--to-on", "2026-01-11"))
    row = as_dict(as_list(report["rows"])[0])
    # Two rooms over two days, both stays selling both nights.
    assert (
        row["rooms"],
        row["room_nights_available"],
        row["room_nights_sold"],
        row["guest_nights"],
        row["occupancy_pct_x10"],
        row["sold_out"],
    ) == (2, 4, 4, 8, 1000, True)
    assert (report["occupancy_pct_x10"], report["sold_out_types"], report["attention"]) == (
        1000,
        1,
        1,
    )
    # A wider window dilutes the same sold nights exactly.
    wider = as_dict(lodge_ok(cli, "occupancy", "--from-on", DAY, "--to-on", "2026-01-13"))
    assert (
        wider["room_nights_available"],
        wider["room_nights_sold"],
        wider["occupancy_pct_x10"],
        wider["attention"],
    ) == (8, 4, 500, 0)


def test_revenue_refunds_exit_1_and_net_exact(cli: Cli) -> None:
    _in_house(cli)
    lodge_ok(
        cli,
        "reservation-status",
        "RES-02",
        "cancelled",
        "--reason",
        "plans changed",
        "--at",
        "2026-01-03T09:00",
    )
    report = as_dict(
        lodge_answer(cli, 1, "revenue", "--by", "room_type", "--from-on", DAY, "--to-on", DAY)
    )
    row = as_dict(as_list(report["rows"])[0])
    assert (
        row["group"],
        row["reservations"],
        row["nights"],
        row["room_cents"],
        row["fee_cents"],
        row["refund_cents"],
        row["deposit_cents"],
        row["net_cents"],
    ) == ("DBL", 2, 4, 19998, 0, 5000, 10000, 19998)
    totals = as_dict(report["totals"])
    assert (totals["net_cents"], totals["net_per_night_cents"], report["refunds_total"]) == (
        19998,
        5000,
        5000,
    )
    by_day = as_dict(
        lodge_answer(cli, 1, "revenue", "--by", "day", "--from-on", DAY, "--to-on", DAY)
    )
    assert as_dict(as_list(by_day["rows"])[0])["group"] == DAY
    quiet = as_dict(lodge_ok(cli, "revenue", "--from-on", "2026-02-01", "--to-on", "2026-02-02"))
    assert (quiet["rows"], quiet["refunds_total"]) == ([], 0)


def test_housekeeping_report_overdue_and_minutes(cli: Cli) -> None:
    _in_house(cli)
    seed_task(cli, "HK-09", room="RM-102", kind="deep_clean", estimated_minutes="90")
    report = as_dict(
        lodge_answer(
            cli, 1, "housekeeping-report", "--from-on", "2026-01-09", "--to-on", DAY, "--as-of", DAY
        )
    )
    rows = {str(as_dict(row)["kind"]): as_dict(row) for row in as_list(report["rows"])}
    turnover = rows["turnover"]
    assert (
        turnover["tasks"],
        turnover["inspected"],
        turnover["actual_minutes"],
        turnover["avg_actual_minutes_x10"],
        turnover["overdue"],
    ) == (1, 1, 35, 350, 0)
    deep = rows["deep_clean"]
    assert (deep["tasks"], deep["open_tasks"], deep["overdue"], deep["avg_actual_minutes_x10"]) == (
        1,
        1,
        1,
        None,
    )
    assert (
        report["tasks_total"],
        report["inspected_total"],
        report["overdue_total"],
        report["rooms_dirty"],
        report["attention"],
    ) == (2, 1, 1, 1, 1)
