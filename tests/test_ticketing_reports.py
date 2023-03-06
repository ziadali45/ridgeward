"""Ticketing reports with exact-cent and exact-count expectations."""

from __future__ import annotations

from conftest import Cli
from ticketing_support import (
    YOUTH_BIRTH,
    scan_pass,
    seed_product,
    seed_ticket_base,
    sell_pass,
    ticket_answer,
    ticket_ok,
)


def _resort_day(cli: Cli) -> None:
    """Four sales across three channels, one refund, five scans."""
    seed_ticket_base(cli)
    sell_pass(cli, product="MULTI5")
    sell_pass(
        cli,
        "PASS-02",
        product="POINTS20",
        channel="partner",
        commission_pct="10",
        partner="Hotel Alpina",
        sold_on="2026-01-10",
    )
    sell_pass(cli, "PASS-03", channel="online", discount_pct="10", sold_on="2026-01-10")
    sell_pass(cli, "PASS-04", product="DAY-YOUTH", birth_date=YOUTH_BIRTH)
    ticket_ok(cli, "refund", "PASS-04", "--on", "2026-01-06", "--reason", "No trip")
    scan_pass(cli, at="2026-01-10T09:00")
    scan_pass(cli, 1, at="2026-01-10T09:02")
    scan_pass(cli, pass_code="PASS-02", at="2026-01-10T09:10")
    scan_pass(cli, pass_code="PASS-03", gate="GATE-02", at="2026-01-10T09:15")
    scan_pass(cli, 1, pass_code="PASS-04", at="2026-01-10T09:20")


def test_summary_counts_the_day_and_flags_attention(cli: Cli) -> None:
    _resort_day(cli)
    report = ticket_answer(cli, 1, "summary", "--as-of", "2026-01-10")
    assert report["as_of"] == "2026-01-10"
    assert report["products_active"] == 6
    assert report["products_retired"] == 0
    assert report["gates_open"] == 2
    assert report["gates_closed"] == 0
    assert report["passes_total"] == 4
    assert report["active_passes"] == 3
    assert report["stale_active_passes"] == 0
    assert report["passes_by_status"] == {
        "active": 3,
        "expired": 0,
        "suspended": 0,
        "refunded": 1,
        "lost": 0,
    }
    assert report["sales_today"] == 2
    assert report["sales_today_cents"] == 27200
    assert report["refunds_today_cents"] == 0
    assert report["scans_today"] == 5
    assert report["accepted_today"] == 3
    assert report["refusals_today"] == 2
    assert report["duplicate_scans_today"] == 1
    assert report["points_liability_points"] == 18
    assert report["expiring_within_7_days"] == 2
    assert report["attention"] == 2
    quiet = ticket_answer(cli, 0, "summary", "--as-of", "2026-01-04")
    assert quiet["sales_today"] == 0
    assert quiet["scans_today"] == 0
    assert quiet["attention"] == 0
    refund_day = ticket_answer(cli, 0, "summary", "--as-of", "2026-01-06")
    assert refund_day["refunds_today_cents"] == 5000
    assert refund_day["sales_today_cents"] == 0


def test_summary_stale_passes_need_attention(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli)
    report = ticket_answer(ticket_cli, 1, "summary", "--as-of", "2026-01-12")
    assert report["active_passes"] == 0
    assert report["stale_active_passes"] == 1
    assert report["attention"] == 1
    ticket_answer(ticket_cli, 1, "pass-expire", "--as-of", "2026-01-12")
    swept = ticket_answer(ticket_cli, 0, "summary", "--as-of", "2026-01-12")
    assert swept["stale_active_passes"] == 0
    assert swept["passes_by_status"]["expired"] == 1


def test_revenue_by_product_channel_and_day(cli: Cli) -> None:
    _resort_day(cli)
    by_product = ticket_ok(cli, "revenue", "--by", "product")
    assert by_product["by"] == "product"
    assert by_product["from_on"] is None
    assert [row["group"] for row in by_product["rows"]] == [
        "DAY-ADULT",
        "DAY-YOUTH",
        "MULTI5",
        "POINTS20",
    ]
    adult, youth, multi, points = by_product["rows"]
    assert (adult["sales"], adult["discount_cents"], adult["net_cents"]) == (1, 800, 7200)
    assert (youth["paid_cents"], youth["refund_cents"], youth["net_cents"]) == (5000, 5000, 0)
    assert (multi["list_price_cents"], multi["net_cents"]) == (30000, 30000)
    assert (points["commission_cents"], points["net_cents"]) == (2000, 18000)
    totals = by_product["totals"]
    assert totals["sales"] == 4
    assert totals["list_price_cents"] == 63000
    assert totals["discount_cents"] == 800
    assert totals["paid_cents"] == 62200
    assert totals["commission_cents"] == 2000
    assert totals["refund_cents"] == 5000
    assert totals["net_cents"] == 55200
    by_channel = ticket_ok(cli, "revenue", "--by", "channel")
    assert [row["group"] for row in by_channel["rows"]] == ["online", "partner", "window"]
    online, partner, window = by_channel["rows"]
    assert (online["sales"], online["net_cents"]) == (1, 7200)
    assert (partner["sales"], partner["commission_cents"], partner["net_cents"]) == (
        1,
        2000,
        18000,
    )
    assert (window["sales"], window["paid_cents"], window["net_cents"]) == (2, 35000, 30000)
    by_day = ticket_ok(cli, "revenue", "--by", "day")
    assert [row["group"] for row in by_day["rows"]] == [
        "2026-01-05",
        "2026-01-06",
        "2026-01-10",
    ]
    sold_day, refund_day, busy_day = by_day["rows"]
    assert (sold_day["sales"], sold_day["paid_cents"], sold_day["net_cents"]) == (
        2,
        35000,
        35000,
    )
    # The refund lands on the day it was paid, with no sales that day.
    assert (refund_day["sales"], refund_day["refund_cents"], refund_day["net_cents"]) == (
        0,
        5000,
        -5000,
    )
    assert (busy_day["sales"], busy_day["paid_cents"], busy_day["net_cents"]) == (
        2,
        27200,
        25200,
    )
    ranged = ticket_ok(
        cli, "revenue", "--by", "product", "--from-on", "2026-01-10", "--to-on", "2026-01-10"
    )
    assert [row["group"] for row in ranged["rows"]] == ["DAY-ADULT", "POINTS20"]
    assert ranged["totals"]["sales"] == 2
    assert ranged["totals"]["net_cents"] == 25200
    empty = ticket_ok(
        cli, "revenue", "--by", "day", "--from-on", "2026-03-01", "--to-on", "2026-03-02"
    )
    assert empty["rows"] == []
    assert empty["totals"]["net_cents"] == 0


def test_gate_report_reasons_and_clean_day(cli: Cli) -> None:
    _resort_day(cli)
    report = ticket_answer(
        cli, 1, "gate-report", "--from-on", "2026-01-10", "--to-on", "2026-01-10"
    )
    assert report["from_on"] == "2026-01-10"
    assert report["scans_total"] == 5
    assert report["accepted_total"] == 3
    assert report["refusals_total"] == 2
    assert report["duplicates_total"] == 1
    base_gate, bowl_gate = report["gates"]
    assert base_gate["gate_code"] == "GATE-01"
    assert (base_gate["scans"], base_gate["accepted"], base_gate["refused"]) == (4, 2, 2)
    assert base_gate["duplicates"] == 1
    assert base_gate["points_deducted"] == 2
    assert base_gate["refusal_reasons"] == {"duplicate_scan": 1, "refunded": 1}
    assert bowl_gate["gate_code"] == "GATE-02"
    assert (bowl_gate["scans"], bowl_gate["accepted"], bowl_gate["refused"]) == (1, 1, 0)
    assert bowl_gate["refusal_reasons"] == {}
    quiet = ticket_answer(cli, 0, "gate-report", "--from-on", "2026-01-11", "--to-on", "2026-01-11")
    assert quiet["scans_total"] == 0
    assert [gate["scans"] for gate in quiet["gates"]] == [0, 0]
    single = ticket_answer(cli, 1, "gate-report", "--from-on", "2026-01-10")
    assert single["to_on"] == "2026-01-10"
    assert single["scans_total"] == 5


def test_expiring_passes_window(cli: Cli) -> None:
    _resort_day(cli)
    rows = ticket_answer(cli, 1, "expiring", "--as-of", "2026-01-10", "--within-days", "7")
    assert [(row["pass_code"], row["days_remaining"]) for row in rows] == [
        ("PASS-03", 0),
        ("PASS-01", 4),
    ]
    assert rows[0]["product_kind"] == "day"
    assert rows[1]["valid_until"] == "2026-01-14"
    today_only = ticket_answer(cli, 1, "expiring", "--as-of", "2026-01-10", "--within-days", "0")
    assert [row["pass_code"] for row in today_only] == ["PASS-03"]
    none = ticket_answer(cli, 0, "expiring", "--as-of", "2026-01-15", "--within-days", "7")
    assert none == []


def test_points_liability_by_product_and_forfeiture(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="POINTS20")
    sell_pass(ticket_cli, "PASS-02", product="POINTS20")
    ticket_ok(ticket_cli, "pass-status", "PASS-02", "suspended", "--on", "2026-01-10")
    sell_pass(ticket_cli, "PASS-03", product="POINTS20")
    ticket_ok(ticket_cli, "pass-status", "PASS-03", "lost", "--on", "2026-01-10")
    sell_pass(ticket_cli, "PASS-04", product="POINTS20")
    ticket_ok(ticket_cli, "refund", "PASS-04", "--on", "2026-01-06", "--reason", "No trip")
    seed_product(
        ticket_cli, "POINTS4", kind="points", validity_days="30", points="4", price_cents="4000"
    )
    sell_pass(ticket_cli, "PASS-05", product="POINTS4")
    scan_pass(ticket_cli, at="2026-01-10T09:00")
    report = ticket_ok(ticket_cli, "points-liability", "--as-of", "2026-01-20")
    # Active (18 left) and suspended (20) passes are owed; the lost
    # and refunded passes are not. The short pass adds four points.
    assert report["passes"] == 3
    assert report["points_outstanding"] == 42
    assert report["liability_cents"] == 18000 + 20000 + 4000
    assert report["expired_points_forfeited"] == 0
    assert [
        (row["product_code"], row["passes"], row["points_outstanding"], row["liability_cents"])
        for row in report["by_product"]
    ] == [("POINTS20", 2, 38, 38000), ("POINTS4", 1, 4, 4000)]
    later = ticket_ok(ticket_cli, "points-liability", "--as-of", "2026-02-09")
    assert later["passes"] == 2
    assert later["points_outstanding"] == 38
    assert later["expired_points_forfeited"] == 4


def test_ticketing_audit_metrics_and_health(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="MULTI5")
    scan_pass(ticket_cli, at="2026-01-10T09:00")
    sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    ticket_ok(ticket_cli, "refund", "PASS-02", "--on", "2026-01-06", "--reason", "No trip")
    sale_entries = ticket_cli.ok("audit", "list", "--entity", "ticket_sale")
    assert [entry["action"] for entry in sale_entries] == ["refund", "create", "create"]
    assert sale_entries[0]["actor"] == "dispatch"
    assert sale_entries[0]["detail"]["refund_cents"] == 30000
    scan_entries = ticket_cli.ok("audit", "list", "--entity", "ticket_scan")
    assert [entry["action"] for entry in scan_entries] == ["record"]
    assert scan_entries[0]["detail"]["reason"] == "ok"
    metrics = ticket_cli.ok("metrics")
    counts = metrics["table_counts"]
    assert counts["ticket_products"] == 6
    assert counts["ticket_blackouts"] == 0
    assert counts["ticket_gates"] == 2
    assert counts["ticket_passes"] == 2
    assert counts["ticket_sales"] == 2
    assert counts["ticket_scans"] == 1
    health = ticket_cli.ok("health")
    assert health["schema_version"] == 43
    assert health["status"] == "ok"
