"""Ticket sales: validity, points, age bands, and exact-cent pricing."""

from conftest import Cli, flags
from ticketing_support import (
    ADULT_BIRTH,
    CHILD_BIRTH,
    SENIOR_BIRTH,
    YOUTH_BIRTH,
    sale_flags,
    seed_product,
    sell_partner_pass,
    sell_pass,
    ticket_error,
    ticket_ok,
    ticket_validation_error,
)


def test_sell_derives_validity_points_and_age(ticket_cli: Cli) -> None:
    day = sell_pass(ticket_cli)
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
    multi = sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    assert (multi["valid_from"], multi["valid_until"]) == ("2026-01-10", "2026-01-14")
    season = sell_pass(ticket_cli, "PASS-03", product="SEASON")
    assert season["valid_until"] == "2026-05-09"
    points = sell_pass(ticket_cli, "PASS-04", product="POINTS20")
    assert (points["points_initial"], points["points_balance"], points["points_used"]) == (
        20,
        20,
        0,
    )
    assert points["valid_until"] == "2026-04-09"
    youth = sell_pass(ticket_cli, "PASS-05", product="DAY-YOUTH", birth_date=YOUTH_BIRTH)
    assert youth["age_at_sale"] == 14
    shown = ticket_ok(ticket_cli, "pass-show", "PASS-04")
    assert shown["sale"]["product_code"] == "POINTS20"
    assert shown["scans"] == []
    listed = ticket_ok(ticket_cli, "pass-list", "--kind", "points")
    assert [row["code"] for row in listed] == ["PASS-04"]
    by_product = ticket_ok(ticket_cli, "pass-list", "--product", "MULTI5")
    assert [row["code"] for row in by_product] == ["PASS-02"]
    searched = ticket_ok(ticket_cli, "pass-list", "--search", "ana")
    assert len(searched) == 5


def test_sell_age_band_boundaries(ticket_cli: Cli) -> None:
    seed_product(ticket_cli, "DAY-CHILD", age_band="child", price_cents="3000")
    seed_product(ticket_cli, "DAY-SENIOR", age_band="senior", price_cents="6000")
    # Turning thirteen on the sale date is a youth; the day before is not.
    teen = sell_pass(ticket_cli, "PASS-10", product="DAY-YOUTH", birth_date="2013-01-05")
    assert teen["age_at_sale"] == 13
    ticket_validation_error(
        ticket_cli,
        "age_outside_band",
        "sell",
        "PASS-11",
        *flags(product="DAY-YOUTH", holder="Kid", birth_date="2013-01-06", sold_on="2026-01-05"),
    )
    child = sell_pass(ticket_cli, "PASS-12", product="DAY-CHILD", birth_date=CHILD_BIRTH)
    assert child["age_at_sale"] == 5
    senior = sell_pass(ticket_cli, "PASS-13", product="DAY-SENIOR", birth_date="1961-01-05")
    assert senior["age_at_sale"] == 65
    ticket_validation_error(
        ticket_cli,
        "age_outside_band",
        "sell",
        "PASS-14",
        *flags(product="DAY-ADULT", holder="Old", birth_date=SENIOR_BIRTH, sold_on="2026-01-05"),
    )
    ticket_validation_error(
        ticket_cli,
        "age_outside_band",
        "sell",
        "PASS-15",
        *flags(product="DAY-ADULT", holder="Young", birth_date=YOUTH_BIRTH, sold_on="2026-01-05"),
    )
    ticket_validation_error(
        ticket_cli,
        "invalid_birth_date",
        "sell",
        "PASS-16",
        *flags(product="DAY-ADULT", holder="Future", birth_date="2027-01-01", sold_on="2026-01-05"),
    )


def test_sell_channel_discount_and_commission_exact_cents(ticket_cli: Cli) -> None:
    seed_product(ticket_cli, "ODD-DAY", price_cents="7999")
    online = sell_pass(
        ticket_cli, "PASS-20", product="ODD-DAY", channel="online", discount_pct="15"
    )
    # 15 percent of 7999 is 1199.85, rounded half up to 1200.
    assert online["sale"]["discount_cents"] == 1200
    assert online["sale"]["paid_cents"] == 6799
    assert online["sale"]["commission_cents"] == 0
    partner = sell_partner_pass(ticket_cli, "PASS-21")
    assert partner["sale"]["list_price_cents"] == 30000
    assert partner["sale"]["discount_cents"] == 9000
    assert partner["sale"]["paid_cents"] == 21000
    assert partner["sale"]["commission_cents"] == 2100
    assert partner["sale"]["net_cents"] == 18900
    assert partner["sale"]["partner_name"] == "Hotel Alpina"
    window = sell_pass(ticket_cli, "PASS-22", discount_pct="10")
    assert (window["sale"]["discount_cents"], window["sale"]["paid_cents"]) == (800, 7200)
    refusals = (
        ("PASS-23", "discount_exceeds_channel_cap", {"discount_pct": "11"}),
        ("PASS-24", "discount_exceeds_channel_cap", {"channel": "online", "discount_pct": "21"}),
        ("PASS-25", "invalid_int", {"channel": "partner", "partner": "Hotel Alpina"}),
        ("PASS-26", "missing_field", {"channel": "partner", "commission_pct": "10"}),
        ("PASS-27", "commission_not_allowed", {"commission_pct": "5"}),
        ("PASS-28", "partner_not_allowed", {"channel": "online", "partner": "Hotel Alpina"}),
        (
            "PASS-29",
            "out_of_range",
            {"channel": "partner", "commission_pct": "51", "partner": "Hotel Alpina"},
        ),
    )
    for code, expected, overrides in refusals:
        ticket_validation_error(ticket_cli, expected, "sell", code, *sale_flags(**overrides))


def test_sell_refusals_and_sale_views(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli)
    sell_pass(ticket_cli, "PASS-02", product="MULTI5", channel="online", sold_on="2026-01-06")
    ticket_error(
        ticket_cli,
        "duplicate_pass_code",
        "sell",
        "PASS-01",
        *flags(product="DAY-ADULT", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on="2026-01-05"),
    )
    ticket_error(
        ticket_cli,
        "product_not_found",
        "sell",
        "PASS-30",
        *flags(product="NOPE", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on="2026-01-05"),
    )
    ticket_validation_error(
        ticket_cli,
        "valid_from_before_sale",
        "sell",
        "PASS-31",
        *sale_flags(
            valid_from="2026-01-04",
        ),
    )
    ticket_error(ticket_cli, "pass_not_found", "pass-show", "PASS-99")
    ticket_error(ticket_cli, "pass_not_found", "sale-show", "PASS-99")
    sale = ticket_ok(ticket_cli, "sale-show", "PASS-02")
    assert sale["pass_code"] == "PASS-02"
    assert sale["channel"] == "online"
    assert sale["sold_on"] == "2026-01-06"
    rows = ticket_ok(ticket_cli, "sale-list")
    assert [row["pass_code"] for row in rows] == ["PASS-01", "PASS-02"]
    online = ticket_ok(ticket_cli, "sale-list", "--channel", "online")
    assert [row["pass_code"] for row in online] == ["PASS-02"]
    ranged = ticket_ok(ticket_cli, "sale-list", "--from-on", "2026-01-06", "--to-on", "2026-01-06")
    assert [row["pass_code"] for row in ranged] == ["PASS-02"]
    searched = ticket_ok(ticket_cli, "sale-list", "--search", "multi5")
    assert searched == []
    by_holder = ticket_ok(ticket_cli, "sale-list", "--search", "ana rey")
    assert len(by_holder) == 2
