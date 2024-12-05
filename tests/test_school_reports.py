"""School reports: overdue, revenue, workload, and summaries."""

from conftest import Cli, answer
from school_support import (
    seed_booking,
    seed_rental,
    seed_school_base,
)


def _seed_report_day(cli: Cli) -> None:
    """2026-01-15: group 4 + group 2 same session, private, one cancel."""
    seed_school_base(cli)
    seed_booking(cli, students_count="4")
    seed_booking(cli, "BKG-02", students_count="2")
    seed_booking(
        cli,
        "BKG-03",
        product="PRV-01",
        starts_at="2026-01-15T13:00",
        students_count="1",
    )
    seed_booking(
        cli,
        "BKG-04",
        product="KID-01",
        instructor="INS-02",
        starts_at="2026-01-15T09:00",
        students_count="3",
    )
    cli.ok("school", "booking-cancel", "BKG-04", "--at", "2026-01-14T09:00")
    cli.ok("school", "booking-advance", "BKG-01", "confirmed")
    cli.ok("school", "booking-advance", "BKG-01", "completed")


def test_overdue_report_exits_one_with_accrued(cli: Cli, rented: None) -> None:
    seed_rental(
        cli,
        "RNT-02",
        item="HEL-01",
        out_at="2026-01-15T08:00",
        due_at="2026-01-17T08:00",
    )
    quiet = answer(cli, 0, "school", "overdue", "--as-of", "2026-01-16T08:00")
    assert quiet == []
    late = answer(cli, 1, "school", "overdue", "--as-of", "2026-01-16T20:00")
    assert len(late) == 1
    assert late[0]["code"] == "RNT-01"
    assert late[0]["overdue_minutes"] == 720
    assert late[0]["periods_so_far"] == 2
    assert late[0]["accrued_cents"] == 5000
    listed = answer(
        cli,
        1,
        "school",
        "rental-list",
        "--overdue-only",
        "--as-of",
        "2026-01-16T20:00",
    )
    assert [row["code"] for row in listed] == ["RNT-01"]


def test_summary_exact_day(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_rental(cli)
    summary = answer(
        cli, 0, "school", "summary", "--on", "2026-01-15", "--as-of", "2026-01-15T20:00"
    )
    assert summary["bookings"] == 4
    assert summary["students"] == 10
    assert summary["bookings_live"] == 2
    assert summary["bookings_completed"] == 1
    assert summary["bookings_cancelled"] == 1
    # Group session counted once: 120 group + 60 private.
    assert summary["sessions"] == 2
    assert summary["instructor_minutes"] == 180
    assert summary["instructors_teaching"] == 1
    # Gross: 18000 + 9000 + 12000; kids fee 25% of 9000 kept.
    assert summary["lesson_gross_cents"] == 39000
    assert summary["cancel_fees_cents"] == 2250
    assert summary["refunds_cents"] == 6750
    assert summary["lesson_net_cents"] == 41250
    assert summary["rental_items_by_status"] == {"available": 1, "rented": 1}
    assert summary["rental_available_by_kind"] == {"helmet": 1}
    assert summary["rentals_out"] == 1
    assert summary["rentals_overdue"] == 0
    assert summary["attention"] == 0


def test_summary_attention_on_overdue(cli: Cli, rented: None) -> None:
    summary = answer(
        cli, 1, "school", "summary", "--on", "2026-01-16", "--as-of", "2026-01-16T09:00"
    )
    assert summary["rentals_overdue"] == 1
    assert summary["attention"] == 1
    assert summary["bookings"] == 0


def test_revenue_by_product_exact(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_rental(cli)
    cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-16T09:00")
    report = cli.ok("school", "revenue", "--by", "product")
    rows = report["rows"]
    by_code = {row["product_code"]: row for row in rows}
    assert by_code["GRP-01"]["bookings"] == 2
    assert by_code["GRP-01"]["students"] == 6
    assert by_code["GRP-01"]["gross_cents"] == 27000
    assert by_code["GRP-01"]["net_cents"] == 27000
    assert by_code["GRP-01"]["completed"] == 1
    assert by_code["PRV-01"]["gross_cents"] == 12000
    assert by_code["KID-01"]["gross_cents"] == 0
    assert by_code["KID-01"]["cancel_fees_cents"] == 2250
    assert by_code["KID-01"]["refunds_cents"] == 6750
    assert by_code["KID-01"]["net_cents"] == 2250
    totals = report["totals"]
    assert totals["net_cents"] == 41250
    assert report["rentals_returned"] == 1
    assert report["rental_charge_cents"] == 5000
    assert report["rental_total_cents"] == 5000
    assert report["combined_net_cents"] == 46250


def test_revenue_by_day_and_window(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_booking(
        cli,
        "BKG-05",
        instructor="INS-02",
        starts_at="2026-01-17T09:00",
        students_count="2",
    )
    report = cli.ok(
        "school",
        "revenue",
        "--by",
        "day",
        "--from-on",
        "2026-01-15",
        "--to-on",
        "2026-01-17",
    )
    rows = report["rows"]
    assert [row["day"] for row in rows] == ["2026-01-15", "2026-01-17"]
    assert rows[0]["net_cents"] == 41250
    assert rows[1]["gross_cents"] == 9000
    assert rows[1]["students"] == 2
    windowed = cli.ok("school", "revenue", "--by", "day", "--from-on", "2026-01-16")
    window_rows = windowed["rows"]
    assert [row["day"] for row in window_rows] == ["2026-01-17"]


def test_workload_per_instructor(cli: Cli) -> None:
    _seed_report_day(cli)
    rows = cli.ok("school", "workload", "--from-on", "2026-01-15", "--to-on", "2026-01-15")
    assert [row["instructor_code"] for row in rows] == ["INS-01", "INS-02"]
    lead, second = rows
    assert lead["bookings"] == 3
    assert lead["students"] == 7
    assert lead["sessions"] == 2
    assert lead["minutes"] == 180
    assert lead["completed"] == 1
    assert lead["live"] == 2
    assert lead["gross_cents"] == 39000
    assert second["bookings"] == 1
    assert second["cancelled"] == 1
    assert second["sessions"] == 0
    assert second["minutes"] == 0
    assert second["gross_cents"] == 0


def test_empty_reports(cli: Cli, school: None) -> None:
    report = cli.ok("school", "revenue")
    assert report["rows"] == []
    totals = report["totals"]
    assert totals["net_cents"] == 0
    assert report["combined_net_cents"] == 0
    rows = cli.ok("school", "workload")
    assert len(rows) == 2
    assert all(row["minutes"] == 0 for row in rows)
