"""Spa packages, add-ons, pool bookings, and problem reports."""

from __future__ import annotations

from conftest import Cli
from spa_support import (
    DAY,
    add_addon,
    as_dict,
    as_list,
    booking_error,
    cancel_booking,
    confirm_booking,
    flag_error,
    seed_booking,
    seed_hydro,
    seed_package,
    seed_room,
    seed_shift,
    seed_spa_base,
    seed_treatment,
    spa_answer,
    spa_error,
    spa_ok,
    water_check,
)


def test_package_expiry_exhaustion_and_cancel(spa_cli: Cli) -> None:
    seed_package(spa_cli, sessions_total="1", expires_on="2026-01-09")
    booking_error(spa_cli, "package_expired", package="PK-01")
    seed_package(spa_cli, "PK-02", sessions_total="1")
    seed_booking(spa_cli, package="PK-02")
    booking_error(spa_cli, "package_exhausted", "BK-02", starts_at=f"{DAY}T11:00", package="PK-02")
    seed_treatment(
        spa_cli,
        "FACE45",
        kind="facial",
        duration_minutes="45",
        price_cents="8000",
        qualification="facial",
        contraindications="skin_condition",
    )
    seed_package(spa_cli, "PK-03")
    booking_error(
        spa_cli,
        "package_treatment_mismatch",
        "BK-02",
        treatment="FACE45",
        starts_at=f"{DAY}T11:00",
        package="PK-03",
    )
    cancelled = as_dict(spa_ok(spa_cli, "package-cancel", "PK-03", "--reason", "guest moved away"))
    assert (cancelled["status"], cancelled["sessions_remaining"]) == ("cancelled", 5)
    spa_error(spa_cli, "package_not_active", "package-cancel", "PK-03", "--reason", "again")
    flag_error(
        spa_cli,
        "invalid_interval",
        "package-add",
        "PK-09",
        exit_code=2,
        guest="Ana Rey",
        sessions_total="5",
        price_cents="100",
        purchased_on="2026-02-01",
        expires_on="2026-01-01",
    )


def test_retail_addons_exact_totals(spa_cli: Cli) -> None:
    seed_package(spa_cli)
    seed_booking(spa_cli, package="PK-01")  # treatment covered, total 0
    addon = as_dict(add_addon(spa_cli, "Alpine Oil", "1500", quantity="2"))
    assert (addon["total_cents"], addon["booking_addons_cents"], addon["booking_total_cents"]) == (
        3000,
        3000,
        3000,
    )
    second = as_dict(add_addon(spa_cli, "Herbal Tea", "499", kind="refreshment"))
    assert second["booking_total_cents"] == 3499
    shown = as_dict(spa_ok(spa_cli, "booking-show", "BK-01"))
    assert [row["name"] for row in shown["addons"]] == ["Alpine Oil", "Herbal Tea"]
    assert (shown["addons_cents"], shown["total_cents"], shown["addons_count"]) == (3499, 3499, 2)
    confirm_booking(spa_cli)
    spa_ok(spa_cli, "booking-status", "BK-01", "completed", "--at", f"{DAY}T10:05")
    flag_error(
        spa_cli,
        "booking_not_live",
        "addon-add",
        booking="BK-01",
        name="Late Oil",
        unit_price_cents="100",
    )


def test_pool_booking_needs_in_range_check_that_day(spa_cli: Cli) -> None:
    seed_hydro(spa_cli)
    seed_room(spa_cli, "POOL-01", name="Thermal Pool", zone="wet", kind="pool", capacity="20")
    water_check(spa_cli)
    spa_ok(spa_cli, "room-update", "POOL-01", "--status", "open", "--at", f"{DAY}T07:30")
    booking = as_dict(seed_booking(spa_cli, treatment="HYDRO30", room="POOL-01"))
    assert booking["total_cents"] == 5000
    seed_shift(spa_cli, "SH-02", starts_at="2026-01-11T08:00", ends_at="2026-01-11T16:00")
    booking_error(
        spa_cli,
        "pool_water_check_missing",
        "BK-02",
        treatment="HYDRO30",
        room="POOL-01",
        guest="Bo Lind",
        starts_at="2026-01-11T09:00",
    )


def _seed_report_day(cli: Cli) -> None:
    seed_spa_base(cli)
    seed_package(cli)  # bought 2026-01-01, 40,000 cents, 5 sessions
    seed_booking(cli, member_discount=True)  # total 8,999
    add_addon(cli, "Alpine Oil", "1500", quantity="2")  # total 11,999
    confirm_booking(cli)
    seed_booking(cli, "BK-02", guest="Bo Lind", starts_at=f"{DAY}T11:00")
    cancel_booking(cli, "BK-02", f"{DAY}T08:00", reason="late")  # fee 5,000 refund 4,999


def test_summary_and_revenue_exact(cli: Cli) -> None:
    _seed_report_day(cli)
    summary = as_dict(spa_answer(cli, 0, "summary", "--as-of", DAY))
    assert summary["bookings_on_day"] == 2
    assert summary["bookings_by_status_on_day"] == {
        "booked": 0,
        "confirmed": 1,
        "completed": 0,
        "cancelled": 1,
        "no_show": 0,
    }
    assert summary["net_revenue_cents_on_day"] == 16999
    assert (summary["refund_cents_on_day"], summary["fee_cents_on_day"]) == (4999, 5000)
    assert (summary["discount_cents_on_day"], summary["addons_cents_on_day"]) == (1000, 3000)
    assert (summary["packages_active"], summary["package_sessions_remaining"]) == (1, 5)
    assert summary["attention"] == 0
    revenue = as_dict(
        spa_answer(cli, 1, "revenue", "--by", "treatment", "--from-on", DAY, "--to-on", DAY)
    )
    row = as_list(revenue["rows"])[0]
    assert row["group"] == "MASS60"
    assert (row["gross_cents"], row["discount_cents"], row["addons_cents"]) == (19998, 1000, 3000)
    assert (row["total_cents"], row["refund_cents"], row["fee_cents"], row["net_cents"]) == (
        21998,
        4999,
        5000,
        16999,
    )
    totals = as_dict(revenue["totals"])
    assert (totals["packages_sold"], totals["package_sales_cents"]) == (0, 0)
    by_day = as_dict(
        spa_answer(cli, 1, "revenue", "--by", "day", "--from-on", "2026-01-01", "--to-on", DAY)
    )
    assert as_dict(by_day["totals"])["package_sales_cents"] == 40000


def test_utilisation_and_quality_reports(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_room(cli, "POOL-01", name="Thermal Pool", zone="wet", kind="pool", capacity="20")
    utilisation = as_dict(spa_answer(cli, 0, "utilisation", "--from-on", DAY, "--to-on", DAY))
    rooms = {row["room_code"]: row for row in as_list(utilisation["rooms"])}
    assert rooms["RM-01"]["booked_minutes"] == 60
    assert rooms["RM-01"]["capacity_minutes"] == 720
    assert rooms["RM-01"]["utilisation_pct_x10"] == 83
    therapists = as_list(utilisation["therapists"])
    assert therapists[0]["shift_minutes"] == 480
    assert therapists[0]["utilisation_pct_x10"] == 125
    quality = as_dict(spa_answer(cli, 1, "quality", "--from-on", DAY, "--to-on", DAY))
    assert (quality["pools"], quality["unchecked_pools"], quality["attention"]) == (1, 1, 1)
    water_check(cli)
    water_check(cli, chlorine="25", ph="76", at=f"{DAY}T12:00")
    quality = as_dict(spa_answer(cli, 0, "quality", "--from-on", DAY, "--to-on", DAY))
    row = as_list(quality["rows"])[0]
    assert (row["checks"], row["avg_chlorine_x10"], row["avg_ph_x10"]) == (2, 23, 75)
    assert (row["chlorine_min_x10"], row["chlorine_max_x10"]) == (20, 25)
    summary = as_dict(spa_answer(cli, 0, "summary", "--as-of", DAY))
    assert summary["water_checks_on_day"] == 2
    assert summary["pools_total"] == 1
    assert summary["pools_open"] == 0
    assert summary["rooms_by_status"] == {"open": 1, "closed": 1, "maintenance": 0, "retired": 0}
    assert (row["ph_min_x10"], row["ph_max_x10"]) == (74, 76)
    assert row["in_range_checks"] == 2
    assert utilisation["days"] == 1
    assert utilisation["booked_minutes_total"] == 60
