"""Commerce loyalty movement: liability foots opening to closing."""

from commerce_support import commerce
from conftest import Cli
from loyalty_support import earn_points, loyalty_ok, seed_programme, seed_reward


def test_loyalty_movement_earn_and_redeem(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli)
    earn_points(cli, "EARN-01", "1000", "2026-01-10")
    loyalty_ok(
        cli,
        "redeem-add",
        "RED-01",
        "--member",
        "ANA",
        "--reward",
        "DAY-PASS",
        "--redeemed-on",
        "2026-02-01",
    )
    report = commerce(
        cli,
        "loyalty-movement",
        "--from-on",
        "2026-01-01",
        "--to-on",
        "2026-02-28",
        "--point-value-cents",
        "2",
    )
    assert report["opening_points"] == 0
    assert report["earned_points"] == 1000
    assert report["redeemed_points"] == 300
    assert report["expired_points"] == 0
    assert report["closing_points"] == 700
    assert report["reconciles"] is True
    assert report["closing_liability_cents"] == 1400
    assert report["liability_movement_cents"] == 1400
    assert report["redeemed_value_cents"] == 8000
    assert report["redemption_bps"] == 3000
    assert report["earn_rows"] == [{"group": "goodwill", "lots": 1, "points": 1000}]
    assert report["redemption_rows"] == [
        {"group": "DAY-PASS", "redemptions": 1, "points": 300, "value_cents": 8000}
    ]


def test_loyalty_movement_expiry_is_breakage(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "500", "2026-01-10", expiry_months="1")
    report = commerce(cli, "loyalty-movement", "--from-on", "2026-02-01", "--to-on", "2026-02-28")
    assert report["opening_points"] == 500
    assert report["expired_points"] == 500
    assert report["closing_points"] == 0
    assert report["breakage_bps"] == 10000
    assert report["reconciles"] is True
