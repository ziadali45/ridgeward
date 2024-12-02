"""Ticket refunds: unused days, clawbacks, rounding, and cutoffs."""

from conftest import Cli
from ticketing_support import (
    scan_pass,
    seed_product,
    sell_partner_pass,
    sell_pass,
    ticket_error,
    ticket_ok,
    ticket_validation_error,
)


def test_refund_unused_full_and_partially_used_days(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="MULTI5")
    full = ticket_ok(ticket_cli, "refund", "PASS-01", "--on", "2026-01-06", "--reason", "No trip")
    assert full["refund_cents"] == 30000
    assert full["used_days"] == 0
    assert full["remaining_days"] == 5
    assert full["pass_status"] == "refunded"
    assert full["net_cents"] == 0
    assert full["refunded"] is True
    assert full["refunded_on"] == "2026-01-06"
    sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-10T09:00")
    scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-10T13:00")
    scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-11T09:00")
    partial = ticket_ok(
        ticket_cli, "refund", "PASS-02", "--on", "2026-01-12", "--reason", "Injured"
    )
    # Two of five days used: three fifths of 30000 back.
    assert partial["used_days"] == 2
    assert partial["remaining_days"] == 3
    assert partial["refund_cents"] == 18000
    assert partial["net_cents"] == 12000
    sell_pass(ticket_cli, "PASS-03")
    scan_pass(ticket_cli, pass_code="PASS-03", at="2026-01-10T09:00")
    spent = ticket_ok(ticket_cli, "refund", "PASS-03", "--on", "2026-01-10", "--reason", "Rain")
    assert spent["refund_cents"] == 0
    assert spent["remaining_days"] == 0
    assert spent["pass_status"] == "refunded"


def test_refund_points_and_partner_clawback(ticket_cli: Cli) -> None:
    sell_pass(
        ticket_cli,
        product="POINTS20",
        channel="partner",
        commission_pct="10",
        partner="Hotel Alpina",
    )
    scan_pass(ticket_cli, at="2026-01-10T09:00")
    scan_pass(ticket_cli, gate="GATE-02", at="2026-01-10T09:20")
    refunded = ticket_ok(ticket_cli, "refund", "PASS-01", "--on", "2026-01-12", "--reason", "Left")
    # Five of twenty points spent: 15/20 of 20000 back, and 15/20
    # of the 2000 commission clawed back from the partner.
    assert refunded["points_used"] == 5
    assert refunded["points_remaining"] == 15
    assert refunded["remaining_days"] is None
    assert refunded["refund_cents"] == 15000
    assert refunded["commission_clawback_cents"] == 1500
    assert refunded["net_cents"] == 4500
    sell_partner_pass(ticket_cli, "PASS-02")
    unused = ticket_ok(ticket_cli, "refund", "PASS-02", "--on", "2026-01-06", "--reason", "No trip")
    assert unused["refund_cents"] == 21000
    assert unused["commission_clawback_cents"] == 2100
    assert unused["net_cents"] == 0


def test_refund_rounding_exact_cents(ticket_cli: Cli) -> None:
    seed_product(ticket_cli, "TRIO", kind="multi_day", validity_days="3", price_cents="10001")
    sell_pass(ticket_cli, product="TRIO")
    scan_pass(ticket_cli, at="2026-01-10T09:00")
    refunded = ticket_ok(ticket_cli, "refund", "PASS-01", "--on", "2026-01-11", "--reason", "Early")
    # Two thirds of 10001 is 6667.33, rounded to 6667.
    assert refunded["refund_cents"] == 6667
    seed_product(
        ticket_cli, "POINTS3", kind="points", validity_days="30", points="3", price_cents="9999"
    )
    sell_pass(ticket_cli, "PASS-02", product="POINTS3")
    ticket_ok(ticket_cli, "gate-update", "GATE-01", "--points-cost", "1")
    scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-10T09:00")
    points_refund = ticket_ok(
        ticket_cli, "refund", "PASS-02", "--on", "2026-01-11", "--reason", "Early"
    )
    assert points_refund["refund_cents"] == 6666


def test_refund_season_cutoff_and_used_season(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="SEASON")
    ticket_error(
        ticket_cli,
        "refund_cutoff_passed",
        "refund",
        "PASS-01",
        "--on",
        "2026-02-02",
        "--reason",
        "Too late",
    )
    on_cutoff = ticket_ok(
        ticket_cli, "refund", "PASS-01", "--on", "2026-02-01", "--reason", "Moved away"
    )
    assert on_cutoff["refund_cents"] == 90000
    sell_pass(ticket_cli, "PASS-02", product="SEASON")
    for day in range(10, 20):
        scan_pass(ticket_cli, pass_code="PASS-02", at=f"2026-01-{day}T09:00")
    used = ticket_ok(ticket_cli, "refund", "PASS-02", "--on", "2026-01-25", "--reason", "Injured")
    # Ten of 120 days used: 110/120 of 90000 back.
    assert used["used_days"] == 10
    assert used["remaining_days"] == 110
    assert used["refund_cents"] == 82500


def test_refund_refusals(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="MULTI5")
    ticket_validation_error(
        ticket_cli,
        "refund_before_sale",
        "refund",
        "PASS-01",
        "--on",
        "2026-01-04",
        "--reason",
        "Early",
    )
    ticket_error(
        ticket_cli,
        "refund_window_closed",
        "refund",
        "PASS-01",
        "--on",
        "2026-01-15",
        "--reason",
        "Late",
    )
    scan_pass(ticket_cli, at="2026-01-12T09:00")
    ticket_error(
        ticket_cli,
        "refund_before_last_scan",
        "refund",
        "PASS-01",
        "--on",
        "2026-01-11",
        "--reason",
        "Backdated",
    )
    ticket_ok(ticket_cli, "refund", "PASS-01", "--on", "2026-01-12", "--reason", "Done")
    ticket_error(
        ticket_cli,
        "already_refunded",
        "refund",
        "PASS-01",
        "--on",
        "2026-01-12",
        "--reason",
        "Again",
    )
    sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    ticket_ok(ticket_cli, "pass-status", "PASS-02", "lost", "--on", "2026-01-10")
    ticket_error(
        ticket_cli,
        "pass_not_refundable",
        "refund",
        "PASS-02",
        "--on",
        "2026-01-11",
        "--reason",
        "Lost it",
    )
    ticket_error(
        ticket_cli,
        "pass_not_found",
        "refund",
        "PASS-99",
        "--on",
        "2026-01-11",
        "--reason",
        "Ghost",
    )
