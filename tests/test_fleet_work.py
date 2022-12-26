"""Work orders: opening, listing, exact line totals."""

from __future__ import annotations

from conftest import Cli
from fleet_support import TODAY, leaf_error, leaf_ok, seed_fleet_base, seed_work


def test_work_order_opens_with_zero_totals(cli: Cli) -> None:
    seed_fleet_base(cli)
    made = seed_work(cli, opened_on=TODAY)
    assert (made["status"], made["priority"], made["opened_on"]) == ("open", "high", TODAY)
    assert (made["part_lines"], made["parts_cents"], made["total_cents"]) == (0, 0, 0)
    shown = leaf_ok(cli, "work-show", "WO-01")
    assert shown["parts"] == [] and shown["labour"] == []


def test_work_list_orders_critical_first(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli, "WO-LOW", priority="low", fault="Cab light out")
    seed_work(cli, "WO-CRIT", priority="critical", fault="Track pin cracked")
    seed_work(cli, "WO-SLED", vehicle="SM-01", priority="critical", fault="Brake fade")
    rows = leaf_ok(cli, "work-list", status="open")
    assert [row["code"] for row in rows] == ["WO-CRIT", "WO-SLED", "WO-LOW"]
    sled = leaf_ok(cli, "work-list", vehicle="SM-01")
    assert [row["code"] for row in sled] == ["WO-SLED"]


def test_work_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli)
    leaf_error(
        cli, "duplicate_work_order_code", "work-add", "WO-01", vehicle="CAT-01", fault="Again"
    )
    leaf_error(cli, "vehicle_not_found", "work-add", "WO-02", vehicle="NOPE-01", fault="Ghost")
    leaf_error(cli, "work_order_not_found", "work-show", "WO-NOPE")


def test_part_lines_settle_exactly(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli)
    first = leaf_ok(
        cli, "work-part-add", "WO-01", name="Hydraulic hose", quantity="2", unit_cents="18750"
    )
    assert (first["line_total_cents"], first["parts_cents"]) == (37500, 37500)
    second = leaf_ok(cli, "work-part-add", "WO-01", name="Fittings", quantity="3", unit_cents="333")
    assert (second["part_lines"], second["parts_cents"], second["total_cents"]) == (2, 38499, 38499)
    shown = leaf_ok(cli, "work-show", "WO-01")
    assert [(p["name"], p["total_cents"]) for p in shown["parts"]] == [
        ("Hydraulic hose", 37500),
        ("Fittings", 999),
    ]


def test_part_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli)
    leaf_error(
        cli,
        "work_order_not_found",
        "work-part-add",
        "WO-NOPE",
        name="Hose",
        quantity="1",
        unit_cents="100",
    )
    code, _, err = cli.json(
        "fleet",
        "work-part-add",
        "WO-01",
        "--name",
        "Hose",
        "--quantity",
        "0",
        "--unit-cents",
        "100",
    )
    assert code == 2 and "quantity" in err


def test_labour_lines_round_half_up(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli, opened_on=TODAY)
    # 90 minutes at 12000 cents/hour is exactly 18000.
    first = leaf_ok(
        cli,
        "work-labour-add",
        "WO-01",
        minutes="90",
        rate_cents_per_hour="12000",
        member="M-01",
        worked_on=TODAY,
    )
    assert (first["line_total_cents"], first["labour_minutes"]) == (18000, 90)
    # 7 minutes at 10000/hour is 1166.66.. -> 1167 half up.
    second = leaf_ok(
        cli,
        "work-labour-add",
        "WO-01",
        minutes="7",
        rate_cents_per_hour="10000",
        mechanic="Alpine Diesel",
        worked_on=TODAY,
    )
    assert (second["labour_lines"], second["labour_cents"], second["total_cents"]) == (
        2,
        19167,
        19167,
    )
    shown = leaf_ok(cli, "work-show", "WO-01")
    assert [(row["member_code"], row["mechanic"]) for row in shown["labour"]] == [
        ("M-01", ""),
        (None, "Alpine Diesel"),
    ]


def test_labour_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli, opened_on=TODAY)
    leaf_error(
        cli,
        "mechanic_required",
        "work-labour-add",
        "WO-01",
        exit_code=2,
        minutes="30",
        rate_cents_per_hour="9000",
    )
    leaf_error(
        cli,
        "member_not_found",
        "work-labour-add",
        "WO-01",
        minutes="30",
        rate_cents_per_hour="9000",
        member="NOPE-01",
    )
    leaf_error(
        cli,
        "labour_before_open",
        "work-labour-add",
        "WO-01",
        exit_code=2,
        minutes="30",
        rate_cents_per_hour="9000",
        member="M-01",
        worked_on="2020-01-01",
    )


def test_close_requires_both_sides_accounted(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli, opened_on=TODAY)
    leaf_error(cli, "parts_unaccounted", "work-close", "WO-01", resolution="Fixed")
    leaf_ok(cli, "work-part-add", "WO-01", name="Hose", quantity="1", unit_cents="18750")
    leaf_error(cli, "labour_unaccounted", "work-close", "WO-01", resolution="Fixed")
    leaf_error(
        cli,
        "none_parts_contradiction",
        "work-close",
        "WO-01",
        resolution="Fixed",
        none_parts=True,
        none_labour=True,
    )
    closed = leaf_ok(
        cli,
        "work-close",
        "WO-01",
        resolution="Hose replaced, pressure tested",
        none_labour=True,
        closed_on=TODAY,
    )
    assert (closed["status"], closed["total_cents"], closed["none_labour"]) == (
        "closed",
        18750,
        True,
    )
    assert closed["none_parts"] is False
    leaf_error(
        cli,
        "work_order_not_open",
        "work-part-add",
        "WO-01",
        name="Late",
        quantity="1",
        unit_cents="1",
    )
    leaf_error(cli, "work_order_not_open", "work-close", "WO-01", resolution="Again")


def test_close_with_explicit_none_on_both_sides(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_work(cli, "WO-02", fault="Warning lamp only", opened_on=TODAY)
    closed = leaf_ok(
        cli,
        "work-close",
        "WO-02",
        resolution="Lamp reset, no fault found",
        none_parts=True,
        none_labour=True,
        closed_on=TODAY,
    )
    assert (closed["status"], closed["total_cents"]) == ("closed", 0)
    assert closed["none_parts"] is True and closed["none_labour"] is True
