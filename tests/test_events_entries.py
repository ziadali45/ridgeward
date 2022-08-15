"""Entries: categories, exact fees, bibs, waitlist, withdrawal, check-in."""

from __future__ import annotations

from conftest import Cli
from event_support import (
    add_event,
    check_in,
    enter,
    event_error,
    event_ok,
    open_event,
    seed_event_base,
)


def test_categories_from_age_on_start_date_and_sex(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli, capacity="10")
    cases = [
        ("ENT-01", "Kid F", "2016-06-01", "female", 9, "u12_female"),
        ("ENT-02", "Teen M", "2011-03-01", "male", 14, "u16_male"),
        ("ENT-03", "Junior F", "2009-02-14", "female", 17, "u18_female"),
        ("ENT-04", "Senior M", "1988-05-01", "male", 37, "senior_male"),
        ("ENT-05", "Master F", "1980-05-01", "female", 45, "masters_female"),
        ("ENT-06", "Birthday M", "2014-02-14", "male", 12, "u16_male"),
    ]
    for code, name, birth, sex, age, category in cases:
        entry = enter(cli, code, name, birth, sex)
        assert (entry["age_at_start"], entry["category"]) == (age, category)
        assert entry["status"] == "entered"
        assert (entry["fee_due_cents"], entry["fee_paid_cents"], entry["net_cents"]) == (
            2500,
            2500,
            2500,
        )
    women = event_ok(cli, "entry-list", "--event", "RACE-01", "--category", "senior_female")
    assert women == []
    juniors = event_ok(cli, "entry-list", "--category", "u16_male")
    assert [row["code"] for row in juniors] == ["ENT-02", "ENT-06"]


def test_entry_refusals(cli: Cli) -> None:
    seed_event_base(cli)
    add_event(cli, "DRAFT-01")
    event_error(
        cli,
        "event_not_open",
        "entry-add",
        "ENT-01",
        "--event",
        "DRAFT-01",
        "--entrant",
        "Ana",
        "--birth-date",
        "1990-05-01",
        "--sex",
        "female",
        "--entered-on",
        "2026-02-01",
    )
    open_event(cli, kind="enduro")
    event_error(
        cli,
        "age_outside_kind",
        "entry-add",
        "ENT-01",
        "--event",
        "RACE-01",
        "--entrant",
        "Young",
        "--birth-date",
        "2016-06-01",
        "--sex",
        "male",
        "--entered-on",
        "2026-02-01",
        exit_code=2,
    )
    event_error(
        cli,
        "fee_mismatch",
        "entry-add",
        "ENT-01",
        "--event",
        "RACE-01",
        "--entrant",
        "Ana",
        "--birth-date",
        "1990-05-01",
        "--sex",
        "female",
        "--entered-on",
        "2026-02-01",
        "--fee-paid-cents",
        "2499",
        exit_code=2,
    )
    event_error(
        cli,
        "entered_after_start",
        "entry-add",
        "ENT-01",
        "--event",
        "RACE-01",
        "--entrant",
        "Ana",
        "--birth-date",
        "1990-05-01",
        "--sex",
        "female",
        "--entered-on",
        "2026-02-15",
        exit_code=2,
    )
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female", bib="7")
    event_error(
        cli,
        "duplicate_entrant",
        "entry-add",
        "ENT-02",
        "--event",
        "RACE-01",
        "--entrant",
        "Ana Senior",
        "--birth-date",
        "1990-05-01",
        "--sex",
        "female",
        "--entered-on",
        "2026-02-01",
    )
    event_error(
        cli,
        "duplicate_bib",
        "entry-add",
        "ENT-02",
        "--event",
        "RACE-01",
        "--entrant",
        "Ben Senior",
        "--birth-date",
        "1988-05-01",
        "--sex",
        "male",
        "--entered-on",
        "2026-02-01",
        "--bib",
        "7",
    )
    event_error(
        cli,
        "duplicate_entry_code",
        "entry-add",
        "ENT-01",
        "--event",
        "RACE-01",
        "--entrant",
        "Ben Senior",
        "--birth-date",
        "1988-05-01",
        "--sex",
        "male",
        "--entered-on",
        "2026-02-01",
    )


def test_capacity_waitlist_promotion_and_refund(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli, capacity="2")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    enter(cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    assert event_ok(cli, "show", "RACE-01")["status"] == "full"
    third = enter(cli, "ENT-03", "Cid Senior", "1992-05-01", "female")
    fourth = enter(cli, "ENT-04", "Dee Senior", "1991-05-01", "female")
    assert (third["status"], third["waitlist_position"]) == ("waitlisted", 1)
    assert (fourth["status"], fourth["waitlist_position"]) == ("waitlisted", 2)
    event_error(
        cli,
        "capacity_full",
        "entry-add",
        "ENT-05",
        "--event",
        "RACE-01",
        "--entrant",
        "Eli Senior",
        "--birth-date",
        "1990-01-01",
        "--sex",
        "male",
        "--entered-on",
        "2026-02-01",
        "--no-waitlist",
    )
    event_error(cli, "entry_waitlisted", "check-in", "ENT-03", "--bib", "21")
    withdrawn = event_ok(
        cli, "entry-withdraw", "ENT-01", "--on", "2026-02-10", "--reason", "Injury"
    )
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["refund_cents_this_withdrawal"] == 2500
    assert (withdrawn["fee_refunded_cents"], withdrawn["net_cents"]) == (2500, 0)
    assert withdrawn["promoted_entry"] == "ENT-03"
    promoted = event_ok(cli, "entry-show", "ENT-03")
    assert (promoted["status"], promoted["waitlist_position"]) == ("entered", None)
    assert event_ok(cli, "entry-show", "ENT-04")["waitlist_position"] == 1
    assert event_ok(cli, "show", "RACE-01")["status"] == "full"
    event_ok(cli, "entry-withdraw", "ENT-04", "--on", "2026-02-11")
    event_ok(cli, "entry-withdraw", "ENT-02", "--on", "2026-02-11")
    reopened = event_ok(cli, "show", "RACE-01")
    assert (reopened["status"], reopened["spots_remaining"]) == ("open", 1)
    assert (reopened["gross_cents"], reopened["refunded_cents"], reopened["net_cents"]) == (
        10000,
        7500,
        2500,
    )
    event_error(cli, "entry_not_withdrawable", "entry-withdraw", "ENT-02")


def test_check_in_issues_and_confirms_bib(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli)
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female", bib="11")
    enter(cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    event_error(
        cli, "bib_mismatch", "check-in", "ENT-01", "--bib", "12", "--at", "2026-02-14T08:15:00"
    )
    confirmed = event_ok(cli, "check-in", "ENT-01", "--at", "2026-02-14T08:15:00")
    assert (confirmed["status"], confirmed["bib_number"]) == ("checked_in", 11)
    assert confirmed["checked_in_at"] == "2026-02-14T08:15:00"
    event_error(
        cli, "bib_required", "check-in", "ENT-02", "--at", "2026-02-14T08:15:00", exit_code=2
    )
    event_error(
        cli, "duplicate_bib", "check-in", "ENT-02", "--bib", "11", "--at", "2026-02-14T08:15:00"
    )
    issued = check_in(cli, "ENT-02", "12")
    assert (issued["status"], issued["bib_number"]) == ("checked_in", 12)
    event_error(cli, "entry_not_entered", "check-in", "ENT-02", "--bib", "12")
    shown = event_ok(cli, "entry-show", "ENT-01")
    assert shown["result"] is None
    assert shown["protests"] == []
    checked = event_ok(cli, "entry-list", "--status", "checked_in")
    assert [row["code"] for row in checked] == ["ENT-01", "ENT-02"]
