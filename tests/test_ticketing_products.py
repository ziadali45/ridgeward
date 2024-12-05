"""Ticket products, blackouts, and gates: catalogue rules and refusals."""

from conftest import Cli, flags
from ticketing_support import (
    ADULT_BIRTH,
    seed_gate,
    seed_product,
    sell_pass,
    ticket_error,
    ticket_ok,
    ticket_validation_error,
)


def test_product_catalogue_defaults_and_scopes(ticket_cli: Cli) -> None:
    rows = ticket_ok(ticket_cli, "product-list")
    assert [row["code"] for row in rows] == [
        "BOWL-DAY",
        "DAY-ADULT",
        "DAY-YOUTH",
        "MULTI5",
        "POINTS20",
        "SEASON",
    ]
    adult = ticket_ok(ticket_cli, "product-show", "DAY-ADULT")
    assert adult["kind"] == "day"
    assert adult["validity_days"] == 1
    assert adult["points"] is None
    assert adult["price_cents"] == 8000
    assert (adult["min_age"], adult["max_age"]) == (18, 64)
    assert adult["zone_code"] is None
    assert adult["zone_scope"] == "all"
    assert adult["status"] == "active"
    assert adult["passes_sold"] == 0
    assert adult["blackouts"] == []
    youth = ticket_ok(ticket_cli, "product-show", "DAY-YOUTH")
    assert (youth["min_age"], youth["max_age"], youth["price_cents"]) == (13, 17, 5000)
    bowl = ticket_ok(ticket_cli, "product-show", "BOWL-DAY")
    assert (bowl["zone_code"], bowl["zone_scope"]) == ("BOWL-01", "BOWL-01")
    season = ticket_ok(ticket_cli, "product-show", "SEASON")
    assert season["validity_days"] == 120
    assert season["refund_cutoff_on"] == "2026-02-01"
    points = ticket_ok(ticket_cli, "product-show", "POINTS20")
    assert (points["points"], points["validity_days"]) == (20, 90)
    child = seed_product(ticket_cli, "DAY-CHILD", age_band="child", price_cents="3000")
    assert (child["min_age"], child["max_age"]) == (0, 12)
    senior = seed_product(ticket_cli, "DAY-SENIOR", age_band="senior", price_cents="6000")
    assert (senior["min_age"], senior["max_age"]) == (65, None)
    narrow = seed_product(ticket_cli, "DAY-TEEN", age_band="youth", min_age="15", max_age="16")
    assert (narrow["min_age"], narrow["max_age"]) == (15, 16)
    assert [row["code"] for row in ticket_ok(ticket_cli, "product-list", "--kind", "points")] == [
        "POINTS20"
    ]
    assert [
        row["code"] for row in ticket_ok(ticket_cli, "product-list", "--age-band", "youth")
    ] == [
        "DAY-TEEN",
        "DAY-YOUTH",
    ]
    zoned = ticket_ok(ticket_cli, "product-list", "--zone", "BOWL-01")
    assert [row["code"] for row in zoned] == ["BOWL-DAY"]
    found = ticket_ok(ticket_cli, "product-list", "--search", "season")
    assert [row["code"] for row in found] == ["SEASON"]


def test_product_shape_refusals(ticket_cli: Cli) -> None:
    base = {"name": "Bad", "price_cents": "1000"}
    ticket_error(
        ticket_cli, "duplicate_product_code", "product-add", "DAY-ADULT", *flags(**base, kind="day")
    )
    cases = [
        ("BAD-01", "missing_field", {"kind": "multi_day"}),
        ("BAD-02", "out_of_range", {"kind": "day", "validity_days": "2"}),
        ("BAD-03", "out_of_range", {"kind": "multi_day", "validity_days": "31"}),
        ("BAD-04", "points_not_allowed", {"kind": "day", "points": "5"}),
        ("BAD-05", "invalid_int", {"kind": "points", "validity_days": "30"}),
        ("BAD-06", "missing_field", {"kind": "season", "validity_days": "90"}),
        ("BAD-07", "cutoff_not_allowed", {"kind": "day", "refund_cutoff_on": "2026-02-01"}),
        ("BAD-08", "invalid_age_bounds", {"kind": "day", "min_age": "30", "max_age": "20"}),
    ]
    for code, expected, extra in cases:
        ticket_validation_error(ticket_cli, expected, "product-add", code, *flags(**base, **extra))
    ticket_validation_error(
        ticket_cli,
        "out_of_range",
        "product-add",
        "BAD-09",
        *flags(name="Bad", kind="day", price_cents="-1"),
    )
    ticket_error(
        ticket_cli,
        "zone_not_found",
        "product-add",
        "BAD-10",
        *flags(**base, kind="day", zone="NOPE"),
    )
    ticket_error(ticket_cli, "product_not_found", "product-show", "NOPE-01")


def test_product_update_retire_and_reactivate(ticket_cli: Cli) -> None:
    updated = ticket_ok(
        ticket_cli,
        "product-update",
        "DAY-ADULT",
        "--price-cents",
        "8500",
        "--name",
        "Adult day pass",
    )
    assert (updated["price_cents"], updated["name"]) == (8500, "Adult day pass")
    ticket_validation_error(
        ticket_cli, "no_changes", "product-update", "DAY-ADULT", "--price-cents", "8500"
    )
    retired = ticket_ok(ticket_cli, "product-update", "DAY-ADULT", "--status", "retired")
    assert retired["status"] == "retired"
    ticket_error(
        ticket_cli,
        "product_retired",
        "sell",
        "PASS-09",
        *flags(product="DAY-ADULT", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on="2026-01-05"),
    )
    assert [
        row["code"] for row in ticket_ok(ticket_cli, "product-list", "--status", "retired")
    ] == ["DAY-ADULT"]
    back = ticket_ok(ticket_cli, "product-update", "DAY-ADULT", "--status", "active")
    assert back["status"] == "active"
    sold = sell_pass(ticket_cli)
    # The sale snapshots the corrected list price.
    assert sold["sale"]["list_price_cents"] == 8500
    assert sold["paid_cents"] == 8500
    shown = ticket_ok(ticket_cli, "product-show", "DAY-ADULT")
    assert shown["passes_sold"] == 1
    assert shown["active_passes"] == 1
    assert shown["paid_cents_total"] == 8500


def test_blackout_add_list_remove(ticket_cli: Cli) -> None:
    added = ticket_ok(
        ticket_cli,
        "blackout-add",
        *flags(product="SEASON", blackout_on="2026-01-17", reason="World cup day"),
    )
    assert added["product_code"] == "SEASON"
    assert added["blackout_on"] == "2026-01-17"
    assert added["reason"] == "World cup day"
    ticket_ok(
        ticket_cli,
        "blackout-add",
        *flags(product="DAY-ADULT", blackout_on="2026-01-12", reason="Storm"),
    )
    ticket_error(
        ticket_cli,
        "duplicate_blackout_date",
        "blackout-add",
        *flags(product="SEASON", blackout_on="2026-01-17", reason="Again"),
    )
    rows = ticket_ok(ticket_cli, "blackout-list")
    assert [(row["product_code"], row["blackout_on"]) for row in rows] == [
        ("DAY-ADULT", "2026-01-12"),
        ("SEASON", "2026-01-17"),
    ]
    ranged = ticket_ok(
        ticket_cli, "blackout-list", "--from-on", "2026-01-15", "--to-on", "2026-01-31"
    )
    assert [row["product_code"] for row in ranged] == ["SEASON"]
    shown = ticket_ok(ticket_cli, "product-show", "SEASON")
    assert shown["blackout_dates"] == 1
    assert [row["blackout_on"] for row in shown["blackouts"]] == ["2026-01-17"]
    removed = ticket_ok(
        ticket_cli, "blackout-remove", *flags(product="SEASON", blackout_on="2026-01-17")
    )
    assert removed["removed"] is True
    ticket_error(
        ticket_cli,
        "blackout_not_found",
        "blackout-remove",
        *flags(product="SEASON", blackout_on="2026-01-17"),
    )
    ticket_ok(ticket_cli, "product-update", "MULTI5", "--status", "retired")
    ticket_error(
        ticket_cli,
        "product_retired",
        "blackout-add",
        *flags(product="MULTI5", blackout_on="2026-01-20", reason="Late"),
    )


def test_gate_register_and_update(ticket_cli: Cli) -> None:
    rows = ticket_ok(ticket_cli, "gate-list")
    assert [(row["code"], row["zone_code"], row["points_cost"]) for row in rows] == [
        ("GATE-01", "LIFT-01", 2),
        ("GATE-02", "BOWL-01", 3),
    ]
    assert rows[0]["duplicate_window_minutes"] == 5
    assert rows[0]["status"] == "open"
    assert rows[0]["scans_total"] == 0
    assert rows[0]["last_scan_at"] is None
    extra = seed_gate(
        ticket_cli,
        "GATE-03",
        zone="BOWL-01",
        points_cost="1",
        duplicate_window_minutes="0",
        status="closed",
    )
    assert (extra["status"], extra["duplicate_window_minutes"]) == ("closed", 0)
    closed = ticket_ok(ticket_cli, "gate-list", "--status", "closed")
    assert [row["code"] for row in closed] == ["GATE-03"]
    ticket_error(
        ticket_cli,
        "duplicate_gate_code",
        "gate-add",
        "GATE-01",
        *flags(zone="LIFT-01", name="Dupe"),
    )
    for gate_flags in (
        flags(zone="LIFT-01", name="Free", points_cost="0"),
        flags(zone="LIFT-01", name="Slow", duplicate_window_minutes="241"),
    ):
        ticket_validation_error(ticket_cli, "out_of_range", "gate-add", "GATE-09", *gate_flags)
    updated = ticket_ok(
        ticket_cli, "gate-update", "GATE-01", "--points-cost", "4", "--status", "closed"
    )
    assert (updated["points_cost"], updated["status"]) == (4, "closed")
    reopened = ticket_ok(ticket_cli, "gate-update", "GATE-01", "--status", "open")
    assert reopened["status"] == "open"
    ticket_error(ticket_cli, "gate_not_found", "gate-update", "GATE-99", "--status", "open")
