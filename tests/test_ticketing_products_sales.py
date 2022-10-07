"""Pass products, blackouts, gates, and the sale behind each pass."""

from __future__ import annotations

from conftest import Cli, flags
from ticketing_support import (
    ADULT_BIRTH,
    CHILD_BIRTH,
    SENIOR_BIRTH,
    YOUTH_BIRTH,
    seed_gate,
    seed_product,
    seed_ticket_base,
    sell_pass,
    ticket_error,
    ticket_ok,
)


def test_product_catalogue_defaults_and_scopes(cli: Cli) -> None:
    seed_ticket_base(cli)
    rows = ticket_ok(cli, "product-list")
    assert [row["code"] for row in rows] == [
        "BOWL-DAY",
        "DAY-ADULT",
        "DAY-YOUTH",
        "MULTI5",
        "POINTS20",
        "SEASON",
    ]
    adult = ticket_ok(cli, "product-show", "DAY-ADULT")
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
    youth = ticket_ok(cli, "product-show", "DAY-YOUTH")
    assert (youth["min_age"], youth["max_age"], youth["price_cents"]) == (13, 17, 5000)
    bowl = ticket_ok(cli, "product-show", "BOWL-DAY")
    assert (bowl["zone_code"], bowl["zone_scope"]) == ("BOWL-01", "BOWL-01")
    season = ticket_ok(cli, "product-show", "SEASON")
    assert season["validity_days"] == 120
    assert season["refund_cutoff_on"] == "2026-02-01"
    points = ticket_ok(cli, "product-show", "POINTS20")
    assert (points["points"], points["validity_days"]) == (20, 90)
    child = seed_product(cli, "DAY-CHILD", age_band="child", price_cents="3000")
    assert (child["min_age"], child["max_age"]) == (0, 12)
    senior = seed_product(cli, "DAY-SENIOR", age_band="senior", price_cents="6000")
    assert (senior["min_age"], senior["max_age"]) == (65, None)
    narrow = seed_product(cli, "DAY-TEEN", age_band="youth", min_age="15", max_age="16")
    assert (narrow["min_age"], narrow["max_age"]) == (15, 16)
    assert [row["code"] for row in ticket_ok(cli, "product-list", "--kind", "points")] == [
        "POINTS20"
    ]
    assert [row["code"] for row in ticket_ok(cli, "product-list", "--age-band", "youth")] == [
        "DAY-TEEN",
        "DAY-YOUTH",
    ]
    zoned = ticket_ok(cli, "product-list", "--zone", "BOWL-01")
    assert [row["code"] for row in zoned] == ["BOWL-DAY"]
    found = ticket_ok(cli, "product-list", "--search", "season")
    assert [row["code"] for row in found] == ["SEASON"]


def test_product_shape_refusals(cli: Cli) -> None:
    seed_ticket_base(cli)
    base = {"name": "Bad", "price_cents": "1000"}
    ticket_error(
        cli, "duplicate_product_code", "product-add", "DAY-ADULT", *flags(**base, kind="day")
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
        ticket_error(cli, expected, "product-add", code, *flags(**base, **extra), exit_code=2)
    ticket_error(
        cli,
        "out_of_range",
        "product-add",
        "BAD-09",
        *flags(name="Bad", kind="day", price_cents="-1"),
        exit_code=2,
    )
    ticket_error(
        cli, "zone_not_found", "product-add", "BAD-10", *flags(**base, kind="day", zone="NOPE")
    )
    ticket_error(cli, "product_not_found", "product-show", "NOPE-01")


def test_product_update_retire_and_reactivate(cli: Cli) -> None:
    seed_ticket_base(cli)
    updated = ticket_ok(
        cli, "product-update", "DAY-ADULT", "--price-cents", "8500", "--name", "Adult day pass"
    )
    assert (updated["price_cents"], updated["name"]) == (8500, "Adult day pass")
    ticket_error(
        cli, "no_changes", "product-update", "DAY-ADULT", "--price-cents", "8500", exit_code=2
    )
    retired = ticket_ok(cli, "product-update", "DAY-ADULT", "--status", "retired")
    assert retired["status"] == "retired"
    ticket_error(
        cli,
        "product_retired",
        "sell",
        "PASS-09",
        *flags(product="DAY-ADULT", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on="2026-01-05"),
    )
    assert [row["code"] for row in ticket_ok(cli, "product-list", "--status", "retired")] == [
        "DAY-ADULT"
    ]
    back = ticket_ok(cli, "product-update", "DAY-ADULT", "--status", "active")
    assert back["status"] == "active"
    sold = sell_pass(cli)
    # The sale snapshots the corrected list price.
    assert sold["sale"]["list_price_cents"] == 8500
    assert sold["paid_cents"] == 8500
    shown = ticket_ok(cli, "product-show", "DAY-ADULT")
    assert shown["passes_sold"] == 1
    assert shown["active_passes"] == 1
    assert shown["paid_cents_total"] == 8500


def test_blackout_add_list_remove(cli: Cli) -> None:
    seed_ticket_base(cli)
    added = ticket_ok(
        cli,
        "blackout-add",
        *flags(product="SEASON", blackout_on="2026-01-17", reason="World cup day"),
    )
    assert added["product_code"] == "SEASON"
    assert added["blackout_on"] == "2026-01-17"
    assert added["reason"] == "World cup day"
    ticket_ok(
        cli, "blackout-add", *flags(product="DAY-ADULT", blackout_on="2026-01-12", reason="Storm")
    )
    ticket_error(
        cli,
        "duplicate_blackout_date",
        "blackout-add",
        *flags(product="SEASON", blackout_on="2026-01-17", reason="Again"),
    )
    rows = ticket_ok(cli, "blackout-list")
    assert [(row["product_code"], row["blackout_on"]) for row in rows] == [
        ("DAY-ADULT", "2026-01-12"),
        ("SEASON", "2026-01-17"),
    ]
    ranged = ticket_ok(cli, "blackout-list", "--from-on", "2026-01-15", "--to-on", "2026-01-31")
    assert [row["product_code"] for row in ranged] == ["SEASON"]
    shown = ticket_ok(cli, "product-show", "SEASON")
    assert shown["blackout_dates"] == 1
    assert [row["blackout_on"] for row in shown["blackouts"]] == ["2026-01-17"]
    removed = ticket_ok(cli, "blackout-remove", *flags(product="SEASON", blackout_on="2026-01-17"))
    assert removed["removed"] is True
    ticket_error(
        cli,
        "blackout_not_found",
        "blackout-remove",
        *flags(product="SEASON", blackout_on="2026-01-17"),
    )
    ticket_ok(cli, "product-update", "MULTI5", "--status", "retired")
    ticket_error(
        cli,
        "product_retired",
        "blackout-add",
        *flags(product="MULTI5", blackout_on="2026-01-20", reason="Late"),
    )


def test_gate_register_and_update(cli: Cli) -> None:
    seed_ticket_base(cli)
    rows = ticket_ok(cli, "gate-list")
    assert [(row["code"], row["zone_code"], row["points_cost"]) for row in rows] == [
        ("GATE-01", "LIFT-01", 2),
        ("GATE-02", "BOWL-01", 3),
    ]
    assert rows[0]["duplicate_window_minutes"] == 5
    assert rows[0]["status"] == "open"
    assert rows[0]["scans_total"] == 0
    assert rows[0]["last_scan_at"] is None
    extra = seed_gate(
        cli,
        "GATE-03",
        zone="BOWL-01",
        points_cost="1",
        duplicate_window_minutes="0",
        status="closed",
    )
    assert (extra["status"], extra["duplicate_window_minutes"]) == ("closed", 0)
    closed = ticket_ok(cli, "gate-list", "--status", "closed")
    assert [row["code"] for row in closed] == ["GATE-03"]
    ticket_error(
        cli,
        "duplicate_gate_code",
        "gate-add",
        "GATE-01",
        *flags(zone="LIFT-01", name="Dupe"),
    )
    ticket_error(
        cli,
        "out_of_range",
        "gate-add",
        "GATE-09",
        *flags(zone="LIFT-01", name="Free", points_cost="0"),
        exit_code=2,
    )
    ticket_error(
        cli,
        "out_of_range",
        "gate-add",
        "GATE-09",
        *flags(zone="LIFT-01", name="Slow", duplicate_window_minutes="241"),
        exit_code=2,
    )
    updated = ticket_ok(cli, "gate-update", "GATE-01", "--points-cost", "4", "--status", "closed")
    assert (updated["points_cost"], updated["status"]) == (4, "closed")
    reopened = ticket_ok(cli, "gate-update", "GATE-01", "--status", "open")
    assert reopened["status"] == "open"
    ticket_error(cli, "gate_not_found", "gate-update", "GATE-99", "--status", "open")


def test_sell_derives_validity_points_and_age(cli: Cli) -> None:
    seed_ticket_base(cli)
    day = sell_pass(cli)
    assert day["status"] == "active"
    assert day["age_at_sale"] == 35
    assert (day["valid_from"], day["valid_until"], day["validity_days"]) == (
        "2026-01-10",
        "2026-01-10",
        1,
    )
    assert day["points_balance"] is None
    assert day["points_used"] is None
    assert day["used_days"] == 0
    assert day["sale"]["channel"] == "window"
    assert day["sale"]["paid_cents"] == 8000
    assert day["sale"]["net_cents"] == 8000
    assert day["sale"]["refunded"] is False
    multi = sell_pass(cli, "PASS-02", product="MULTI5")
    assert (multi["valid_from"], multi["valid_until"]) == ("2026-01-10", "2026-01-14")
    season = sell_pass(cli, "PASS-03", product="SEASON")
    assert season["valid_until"] == "2026-05-09"
    points = sell_pass(cli, "PASS-04", product="POINTS20")
    assert (points["points_initial"], points["points_balance"], points["points_used"]) == (
        20,
        20,
        0,
    )
    assert points["valid_until"] == "2026-04-09"
    youth = sell_pass(cli, "PASS-05", product="DAY-YOUTH", birth_date=YOUTH_BIRTH)
    assert youth["age_at_sale"] == 14
    shown = ticket_ok(cli, "pass-show", "PASS-04")
    assert shown["sale"]["product_code"] == "POINTS20"
    assert shown["scans"] == []
    listed = ticket_ok(cli, "pass-list", "--kind", "points")
    assert [row["code"] for row in listed] == ["PASS-04"]
    by_product = ticket_ok(cli, "pass-list", "--product", "MULTI5")
    assert [row["code"] for row in by_product] == ["PASS-02"]
    searched = ticket_ok(cli, "pass-list", "--search", "ana")
    assert len(searched) == 5


def test_sell_age_band_boundaries(cli: Cli) -> None:
    seed_ticket_base(cli)
    seed_product(cli, "DAY-CHILD", age_band="child", price_cents="3000")
    seed_product(cli, "DAY-SENIOR", age_band="senior", price_cents="6000")
    # Turning thirteen on the sale date is a youth; the day before is not.
    teen = sell_pass(cli, "PASS-10", product="DAY-YOUTH", birth_date="2013-01-05")
    assert teen["age_at_sale"] == 13
    ticket_error(
        cli,
        "age_outside_band",
        "sell",
        "PASS-11",
        *flags(product="DAY-YOUTH", holder="Kid", birth_date="2013-01-06", sold_on="2026-01-05"),
        exit_code=2,
    )
    child = sell_pass(cli, "PASS-12", product="DAY-CHILD", birth_date=CHILD_BIRTH)
    assert child["age_at_sale"] == 5
    senior = sell_pass(cli, "PASS-13", product="DAY-SENIOR", birth_date="1961-01-05")
    assert senior["age_at_sale"] == 65
    ticket_error(
        cli,
        "age_outside_band",
        "sell",
        "PASS-14",
        *flags(product="DAY-ADULT", holder="Old", birth_date=SENIOR_BIRTH, sold_on="2026-01-05"),
        exit_code=2,
    )
    ticket_error(
        cli,
        "age_outside_band",
        "sell",
        "PASS-15",
        *flags(product="DAY-ADULT", holder="Young", birth_date=YOUTH_BIRTH, sold_on="2026-01-05"),
        exit_code=2,
    )
    ticket_error(
        cli,
        "invalid_birth_date",
        "sell",
        "PASS-16",
        *flags(product="DAY-ADULT", holder="Future", birth_date="2027-01-01", sold_on="2026-01-05"),
        exit_code=2,
    )


def test_sell_channel_discount_and_commission_exact_cents(cli: Cli) -> None:
    seed_ticket_base(cli)
    seed_product(cli, "ODD-DAY", price_cents="7999")
    online = sell_pass(cli, "PASS-20", product="ODD-DAY", channel="online", discount_pct="15")
    # 15 percent of 7999 is 1199.85, rounded half up to 1200.
    assert online["sale"]["discount_cents"] == 1200
    assert online["sale"]["paid_cents"] == 6799
    assert online["sale"]["commission_cents"] == 0
    partner = sell_pass(
        cli,
        "PASS-21",
        product="MULTI5",
        channel="partner",
        discount_pct="30",
        commission_pct="10",
        partner="Hotel Alpina",
    )
    assert partner["sale"]["list_price_cents"] == 30000
    assert partner["sale"]["discount_cents"] == 9000
    assert partner["sale"]["paid_cents"] == 21000
    assert partner["sale"]["commission_cents"] == 2100
    assert partner["sale"]["net_cents"] == 18900
    assert partner["sale"]["partner_name"] == "Hotel Alpina"
    window = sell_pass(cli, "PASS-22", discount_pct="10")
    assert (window["sale"]["discount_cents"], window["sale"]["paid_cents"]) == (800, 7200)
    ticket_error(
        cli,
        "discount_exceeds_channel_cap",
        "sell",
        "PASS-23",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            discount_pct="11",
        ),
        exit_code=2,
    )
    ticket_error(
        cli,
        "discount_exceeds_channel_cap",
        "sell",
        "PASS-24",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            channel="online",
            discount_pct="21",
        ),
        exit_code=2,
    )
    ticket_error(
        cli,
        "invalid_int",
        "sell",
        "PASS-25",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            channel="partner",
            partner="Hotel Alpina",
        ),
        exit_code=2,
    )
    ticket_error(
        cli,
        "missing_field",
        "sell",
        "PASS-26",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            channel="partner",
            commission_pct="10",
        ),
        exit_code=2,
    )
    ticket_error(
        cli,
        "commission_not_allowed",
        "sell",
        "PASS-27",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            commission_pct="5",
        ),
        exit_code=2,
    )
    ticket_error(
        cli,
        "partner_not_allowed",
        "sell",
        "PASS-28",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            channel="online",
            partner="Hotel Alpina",
        ),
        exit_code=2,
    )
    ticket_error(
        cli,
        "out_of_range",
        "sell",
        "PASS-29",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            channel="partner",
            commission_pct="51",
            partner="Hotel Alpina",
        ),
        exit_code=2,
    )


def test_sell_refusals_and_sale_views(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli)
    sell_pass(cli, "PASS-02", product="MULTI5", channel="online", sold_on="2026-01-06")
    ticket_error(
        cli,
        "duplicate_pass_code",
        "sell",
        "PASS-01",
        *flags(product="DAY-ADULT", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on="2026-01-05"),
    )
    ticket_error(
        cli,
        "product_not_found",
        "sell",
        "PASS-30",
        *flags(product="NOPE", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on="2026-01-05"),
    )
    ticket_error(
        cli,
        "valid_from_before_sale",
        "sell",
        "PASS-31",
        *flags(
            product="DAY-ADULT",
            holder="Ana Rey",
            birth_date=ADULT_BIRTH,
            sold_on="2026-01-05",
            valid_from="2026-01-04",
        ),
        exit_code=2,
    )
    ticket_error(cli, "pass_not_found", "pass-show", "PASS-99")
    ticket_error(cli, "pass_not_found", "sale-show", "PASS-99")
    sale = ticket_ok(cli, "sale-show", "PASS-02")
    assert sale["pass_code"] == "PASS-02"
    assert sale["channel"] == "online"
    assert sale["sold_on"] == "2026-01-06"
    rows = ticket_ok(cli, "sale-list")
    assert [row["pass_code"] for row in rows] == ["PASS-01", "PASS-02"]
    online = ticket_ok(cli, "sale-list", "--channel", "online")
    assert [row["pass_code"] for row in online] == ["PASS-02"]
    ranged = ticket_ok(cli, "sale-list", "--from-on", "2026-01-06", "--to-on", "2026-01-06")
    assert [row["pass_code"] for row in ranged] == ["PASS-02"]
    searched = ticket_ok(cli, "sale-list", "--search", "multi5")
    assert searched == []
    by_holder = ticket_ok(cli, "sale-list", "--search", "ana rey")
    assert len(by_holder) == 2
