"""Lodge reservations: pricing, deposit, inventory, settlement."""

from __future__ import annotations

from conftest import Cli
from lodge_support import (
    DAY,
    as_dict,
    as_list,
    confirm,
    lodge_error,
    lodge_ok,
    reservation_refused,
    seed_lodge_base,
    seed_reservation,
    seed_season,
)


def test_season_straddle_pricing_and_deposit_earned_confirm(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_season(cli)  # 11 January at 15,000 bps
    res = as_dict(seed_reservation(cli))
    # Night one at base, night two at one-and-a-half, each exact.
    assert res["nightly_rates_cents"] == [9999, 14999]
    assert (res["nights"], res["room_total_cents"], res["deposit_due_cents"]) == (2, 24998, 6250)
    assert (
        res["deposit_paid_cents"],
        res["deposit_shortfall_cents"],
        res["deposit_met"],
        res["status"],
    ) == (5000, 1250, False, "held")
    lodge_error(cli, "deposit_not_met", "reservation-status", "RES-01", "confirmed")
    payment = as_dict(
        lodge_ok(
            cli,
            "payment-add",
            "--reservation",
            "RES-01",
            "--method",
            "card",
            "--amount-cents",
            "1250",
        )
    )
    assert (payment["purpose"], payment["deposit_paid_cents"], payment["deposit_met"]) == (
        "deposit",
        6250,
        True,
    )
    confirmed = as_dict(confirm(cli))
    assert (confirmed["status"], confirmed["balance_cents"]) == ("confirmed", 18748)
    shown = as_dict(lodge_ok(cli, "reservation-show", "RES-01"))
    assert [p["amount_cents"] for p in shown["payments"]] == [5000, 1250]
    assert shown["charges"] == []
    # Repricing the type never rewrites the sold stay.
    lodge_ok(cli, "room-type-update", "DBL", "--base-rate-cents", "20000")
    assert as_dict(lodge_ok(cli, "reservation-show", "RES-01"))["room_total_cents"] == 24998


def test_inventory_capacity_and_stay_validation(cli: Cli) -> None:
    seed_lodge_base(cli)  # two physical rooms of the type
    seed_reservation(cli)
    seed_reservation(cli, "RES-02", guest="Ben Ito")
    reservation_refused(cli, "room_type_sold_out", "RES-03", guest="Cleo Park")
    # A stay starting on the others' check-out day shares no night.
    touching = as_dict(
        seed_reservation(
            cli, "RES-03", guest="Cleo Park", check_in_on="2026-01-12", check_out_on="2026-01-13"
        )
    )
    assert (touching["nights"], touching["room_total_cents"]) == (1, 9999)
    reservation_refused(
        cli,
        "capacity_exceeded",
        "RES-04",
        party_size="3",
        check_in_on="2026-02-01",
        check_out_on="2026-02-02",
    )
    reservation_refused(cli, "invalid_interval", "RES-05", exit_code=2, check_out_on=DAY)
    reservation_refused(cli, "deposit_exceeds_total", "RES-06", exit_code=2, deposit_cents="19999")
    reservation_refused(cli, "room_type_not_found", "RES-07", room_type="NOPE")
    listed = as_list(
        lodge_ok(cli, "reservation-list", "--status", "held", "--from-on", DAY, "--to-on", DAY)
    )
    assert [row["code"] for row in listed] == ["RES-01", "RES-02"]


def test_cancellation_tiers_settle_against_deposit(cli: Cli) -> None:
    seed_lodge_base(cli)
    # Seven days out: free, the whole deposit comes back.
    seed_reservation(cli)
    free = as_dict(
        lodge_ok(
            cli,
            "reservation-status",
            "RES-01",
            "cancelled",
            "--reason",
            "plans changed",
            "--at",
            "2026-01-03T09:00",
        )
    )
    assert (
        free["days_before"],
        free["fee_pct"],
        free["cancellation_fee_cents"],
        free["refund_cents"],
        free["folio_status"],
    ) == (7, 0, 0, 5000, "settled")
    # Three days out: a quarter of 19,998 is 5,000, exactly the deposit.
    seed_reservation(cli, "RES-02")
    quarter = as_dict(
        lodge_ok(
            cli,
            "reservation-status",
            "RES-02",
            "cancelled",
            "--reason",
            "illness",
            "--at",
            "2026-01-07T09:00",
        )
    )
    assert (
        quarter["days_before"],
        quarter["cancellation_fee_cents"],
        quarter["refund_cents"],
        quarter["balance_due_cents"],
    ) == (3, 5000, 0, 0)
    # The day before: three quarters leaves a balance beyond the deposit.
    seed_reservation(cli, "RES-03")
    late = as_dict(
        lodge_ok(
            cli,
            "reservation-status",
            "RES-03",
            "cancelled",
            "--reason",
            "storm",
            "--at",
            "2026-01-09T09:00",
        )
    )
    assert (
        late["days_before"],
        late["fee_pct"],
        late["cancellation_fee_cents"],
        late["refund_cents"],
        late["balance_due_cents"],
        late["folio_status"],
    ) == (1, 75, 14999, 0, 9999, "open")
    paid = as_dict(
        lodge_ok(
            cli,
            "payment-add",
            "--reservation",
            "RES-03",
            "--method",
            "bank_transfer",
            "--amount-cents",
            "9999",
        )
    )
    assert (paid["purpose"], paid["balance_cents"], paid["folio_status"]) == ("folio", 0, "settled")
    # On the check-in date cancellation is refused outright.
    seed_reservation(cli, "RES-04")
    lodge_error(
        cli,
        "cancellation_after_checkin",
        "reservation-status",
        "RES-04",
        "cancelled",
        "--reason",
        "too late",
        "--at",
        f"{DAY}T09:00",
    )


def test_no_show_keeps_first_night_from_confirmed_only(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    lodge_error(
        cli,
        "invalid_state_transition",
        "reservation-status",
        "RES-01",
        "no_show",
        "--at",
        f"{DAY}T20:00",
    )
    confirm(cli)
    lodge_error(
        cli,
        "no_show_before_checkin",
        "reservation-status",
        "RES-01",
        "no_show",
        "--at",
        "2026-01-09T20:00",
    )
    settled = as_dict(
        lodge_ok(
            cli,
            "reservation-status",
            "RES-01",
            "no_show",
            "--at",
            f"{DAY}T20:00",
            "--reason",
            "never arrived",
        )
    )
    assert (
        settled["cancellation_fee_cents"],
        settled["refund_cents"],
        settled["balance_due_cents"],
        settled["guest_no_shows"],
    ) == (9999, 0, 4999, 1)
    lodge_error(cli, "invalid_state_transition", "reservation-status", "RES-01", "confirmed")
