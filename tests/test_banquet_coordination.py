"""Banquet catering, vendors, milestones, staffing, invoice."""

from __future__ import annotations

from banquet_support import (
    DAY,
    as_dict,
    banquet_error,
    banquet_ok,
    confirm_booking,
    ready_booking,
    seed_booking,
    seed_deposit,
    seed_menu,
    seed_milestone,
    seed_staffing,
)
from conftest import Cli


def test_menu_upgrades_move_total_to_the_cent(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    line = as_dict(seed_menu(banquet_cli))
    # 121 guests at 1,500 per head = 181,500.
    assert line["total_cents"] == 181500
    assert line["menu_cents"] == 181500
    assert line["booking_total_cents"] == 1925245
    assert line["balance_cents"] == 1925245
    drinks = as_dict(
        seed_menu(banquet_cli, course="drinks", name="Champagne", per_head_cents="2000")
    )
    assert drinks["total_cents"] == 242000
    assert drinks["booking_total_cents"] == 2167245
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert shown["menu_lines_count"] == 2
    assert shown["deposit_due_cents"] == 541811  # 25% of 2,167,245 = 541,811.25


def test_tasting_before_event_only(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    tasting = as_dict(
        banquet_ok(
            banquet_cli,
            "tasting-add",
            "--booking",
            "BK-01",
            "--scheduled-on",
            "2026-06-20",
            "--attendees",
            "4",
            "--fee-cents",
            "15000",
            "--outcome",
            "approved",
        )
    )
    assert tasting["fee_cents"] == 15000
    assert tasting["days_before_event"] == 84
    banquet_error(
        banquet_cli,
        "tasting_not_before_event",
        "tasting-add",
        "--booking",
        "BK-01",
        "--scheduled-on",
        DAY,
        "--attendees",
        "2",
    )
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert shown["tastings_count"] == 1
    assert as_dict(shown["invoice"])["tasting_fees_cents"] == 15000
    # Tasting fee never folds into the invoice total.
    assert as_dict(shown["invoice"])["total_cents"] == 1743745


def test_vendors_exact_fees_beside_invoice(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    florist = as_dict(
        banquet_ok(
            banquet_cli,
            "vendor-add",
            "--booking",
            "BK-01",
            "--kind",
            "florist",
            "--name",
            "Alpine Blooms",
            "--fee-cents",
            "180000",
            "--status",
            "confirmed",
        )
    )
    assert florist["vendor_fees_cents"] == 180000
    band = as_dict(
        banquet_ok(
            banquet_cli,
            "vendor-add",
            "--booking",
            "BK-01",
            "--kind",
            "band",
            "--name",
            "The Summit Five",
            "--fee-cents",
            "320001",
        )
    )
    assert band["vendors_count"] == 2
    assert band["vendor_fees_cents"] == 500001
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert shown["vendors_count"] == 2
    assert shown["total_cents"] == 1743745
    assert as_dict(shown["invoice"])["vendor_fees_cents"] == 500001


def test_milestone_timeline_and_completion(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    milestone = as_dict(seed_milestone(banquet_cli))
    assert milestone["completed"] is False
    assert milestone["days_before_event"] == 14
    assert milestone["coordinator_code"] == "CO-01"
    banquet_error(
        banquet_cli,
        "milestone_after_event",
        "milestone-add",
        "MS-02",
        "--booking",
        "BK-01",
        "--kind",
        "other",
        "--title",
        "Too late",
        "--due-on",
        "2026-09-13",
    )
    banquet_error(
        banquet_cli,
        "duplicate_milestone_code",
        "milestone-add",
        "MS-01",
        "--booking",
        "BK-01",
        "--kind",
        "other",
        "--title",
        "Copy",
        "--due-on",
        "2026-09-01",
    )
    completed = as_dict(
        banquet_ok(banquet_cli, "milestone-complete", "MS-01", "--at", "2026-09-01T10:00")
    )
    assert completed["completed"] is True
    assert completed["days_late"] == 3
    banquet_error(banquet_cli, "milestone_already_completed", "milestone-complete", "MS-01")
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert shown["milestones_count"] == 1
    assert shown["milestones_open"] == 0


def test_staffing_ratios_exact_boundaries(banquet_cli: Cli) -> None:
    seed_booking(
        banquet_cli, guests="120", starts_at="2026-09-19T16:00", ends_at="2026-09-19T23:00"
    )
    plan = as_dict(seed_staffing(banquet_cli, servers="8", bartenders="2", chefs="2"))
    # 120 guests: exactly 8 servers, 3 bartenders (2.4 up), 2 chefs.
    assert plan["required"] == {"servers": 8, "bartenders": 3, "chefs": 2}
    assert plan["shortfalls"] == {"servers": 0, "bartenders": 1, "chefs": 0}
    assert plan["meets_ratio"] is False
    fixed = as_dict(seed_staffing(banquet_cli, servers="8", bartenders="3", chefs="2"))
    assert fixed["meets_ratio"] is True
    # The 121st guest pushes servers to 9.
    banquet_ok(banquet_cli, "booking-update", "BK-01", "--guests", "121")
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    staffing = as_dict(shown["staffing"])
    assert as_dict(staffing["required"])["servers"] == 9
    assert as_dict(staffing["shortfalls"])["servers"] == 1
    assert staffing["meets_ratio"] is False


def test_invoice_settled_only_when_completed_and_paid(banquet_cli: Cli) -> None:
    ready_booking(banquet_cli)
    banquet_error(banquet_cli, "invoice_not_completed", "invoice-settle", "BK-01")
    confirm_booking(banquet_cli)
    banquet_ok(banquet_cli, "booking-status", "BK-01", "completed", "--at", f"{DAY}T23:30")
    banquet_error(banquet_cli, "invoice_balance_outstanding", "invoice-settle", "BK-01")
    # Final payment after completion, to exactly zero balance.
    seed_deposit(banquet_cli, amount_cents="1307809", kind="final", paid_on=DAY)
    invoice = as_dict(
        banquet_ok(banquet_cli, "invoice-settle", "BK-01", "--at", "2026-09-13T09:00")
    )
    assert invoice["invoice_status"] == "settled"
    assert invoice["rental_cents"] == 250000
    assert invoice["package_cents"] == 1493745
    assert invoice["menu_cents"] == 0
    assert invoice["total_cents"] == 1743745
    assert invoice["paid_cents"] == 1743745
    assert invoice["balance_cents"] == 0
    banquet_error(banquet_cli, "invoice_already_settled", "invoice-settle", "BK-01")
    banquet_error(
        banquet_cli, "invoice_settled", "deposit-add", "--booking", "BK-01", "--amount-cents", "1"
    )
