"""Work orders: opening, listing, exact line totals."""

from __future__ import annotations

from conftest import Cli
from fleet_support import TODAY, err, ok, refusals, seed_work


def test_work_order_opens_with_zero_totals(fleet: Cli) -> None:
    made = seed_work(fleet, opened_on=TODAY)
    assert (made["status"], made["priority"], made["opened_on"]) == ("open", "high", TODAY)
    assert (made["part_lines"], made["parts_cents"], made["total_cents"]) == (0, 0, 0)
    shown = ok(fleet, "work-show", "WO-01")
    assert shown["parts"] == [] and shown["labour"] == []


def test_work_list_orders_critical_first(fleet: Cli) -> None:
    seed_work(fleet, "WO-LOW", priority="low", fault="Cab light out")
    seed_work(fleet, "WO-CRIT", priority="critical", fault="Track pin cracked")
    seed_work(fleet, "WO-SLED", vehicle="SM-01", priority="critical", fault="Brake fade")
    rows = ok(fleet, "work-list", status="open")
    assert [row["code"] for row in rows] == ["WO-CRIT", "WO-SLED", "WO-LOW"]
    sled = ok(fleet, "work-list", vehicle="SM-01")
    assert [row["code"] for row in sled] == ["WO-SLED"]


def test_work_refusals(fleet: Cli) -> None:
    seed_work(fleet)
    err(fleet, "duplicate_work_order_code", "work-add", "WO-01", vehicle="CAT-01", fault="Again")
    err(fleet, "vehicle_not_found", "work-add", "WO-02", vehicle="NOPE-01", fault="Ghost")
    err(fleet, "work_order_not_found", "work-show", "WO-NOPE")


def test_part_lines_settle_exactly(fleet: Cli) -> None:
    seed_work(fleet)
    first = ok(
        fleet, "work-part-add", "WO-01", name="Hydraulic hose", quantity="2", unit_cents="18750"
    )
    assert (first["line_total_cents"], first["parts_cents"]) == (37500, 37500)
    second = ok(fleet, "work-part-add", "WO-01", name="Fittings", quantity="3", unit_cents="333")
    assert (second["part_lines"], second["parts_cents"], second["total_cents"]) == (2, 38499, 38499)
    shown = ok(fleet, "work-show", "WO-01")
    assert [(p["name"], p["total_cents"]) for p in shown["parts"]] == [
        ("Hydraulic hose", 37500),
        ("Fittings", 999),
    ]


def test_part_refusals(fleet: Cli) -> None:
    seed_work(fleet)
    refusals(
        fleet,
        (
            (
                "work_order_not_found",
                "work-part-add",
                "WO-NOPE",
                {"name": "Hose", "quantity": "1", "unit_cents": "100"},
            )
        ),
    )
    code, _, stderr = fleet.json(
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
    assert code == 2 and "quantity" in stderr


def test_labour_lines_round_half_up(fleet: Cli) -> None:
    seed_work(fleet, opened_on=TODAY)
    # 90 minutes at 12000 cents/hour is exactly 18000.
    first = ok(
        fleet,
        "work-labour-add",
        "WO-01",
        minutes="90",
        rate_cents_per_hour="12000",
        member="M-01",
        worked_on=TODAY,
    )
    assert (first["line_total_cents"], first["labour_minutes"]) == (18000, 90)
    # 7 minutes at 10000/hour is 1166.66.. -> 1167 half up.
    second = ok(
        fleet,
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
    shown = ok(fleet, "work-show", "WO-01")
    assert [(row["member_code"], row["mechanic"]) for row in shown["labour"]] == [
        ("M-01", ""),
        (None, "Alpine Diesel"),
    ]


def test_labour_refusals(fleet: Cli) -> None:
    seed_work(fleet, opened_on=TODAY)
    base = {"minutes": "30", "rate_cents_per_hour": "9000"}
    refusals(
        fleet,
        (
            ("mechanic_required", "work-labour-add", "WO-01", dict(base)),
            ("member_not_found", "work-labour-add", "WO-01", {**base, "member": "NOPE-01"}),
            (
                "labour_before_open",
                "work-labour-add",
                "WO-01",
                {**base, "member": "M-01", "worked_on": "2020-01-01"},
            ),
        ),
    )


def test_close_requires_both_sides_accounted(fleet: Cli) -> None:
    seed_work(fleet, opened_on=TODAY)
    err(fleet, "parts_unaccounted", "work-close", "WO-01", resolution="Fixed")
    ok(fleet, "work-part-add", "WO-01", name="Hose", quantity="1", unit_cents="18750")
    err(fleet, "labour_unaccounted", "work-close", "WO-01", resolution="Fixed")
    refusals(
        fleet,
        (
            (
                "none_parts_contradiction",
                "work-close",
                "WO-01",
                {"resolution": "Fixed", "none_parts": True, "none_labour": True},
            )
        ),
    )
    closed = ok(
        fleet,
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
    refusals(
        fleet,
        (
            (
                "work_order_not_open",
                "work-part-add",
                "WO-01",
                {"name": "Late", "quantity": "1", "unit_cents": "1"},
            ),
            ("work_order_not_open", "work-close", "WO-01", {"resolution": "Again"}),
        ),
    )


def test_close_with_explicit_none_on_both_sides(fleet: Cli) -> None:
    seed_work(fleet, "WO-02", fault="Warning lamp only", opened_on=TODAY)
    closed = ok(
        fleet,
        "work-close",
        "WO-02",
        resolution="Lamp reset, no fault found",
        none_parts=True,
        none_labour=True,
        closed_on=TODAY,
    )
    assert (closed["status"], closed["total_cents"]) == ("closed", 0)
    assert closed["none_parts"] is True and closed["none_labour"] is True
