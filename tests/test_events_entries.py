"""Entries: categories, exact fees, bibs, waitlist, withdrawal, check-in."""

from __future__ import annotations

from conftest import Cli
from event_support import (
    add_event,
    check_in,
    checkin_error,
    enter,
    enter_seniors,
    entry_error,
    event_error,
    event_ok,
    open_event,
)


def test_categories_from_age_on_start_date_and_sex(event_cli: Cli) -> None:
    open_event(event_cli, capacity="10")
    cases = [
        ("ENT-01", "Kid F", "2016-06-01", "female", 9, "u12_female"),
        ("ENT-02", "Teen M", "2011-03-01", "male", 14, "u16_male"),
        ("ENT-03", "Junior F", "2009-02-14", "female", 17, "u18_female"),
        ("ENT-04", "Senior M", "1988-05-01", "male", 37, "senior_male"),
        ("ENT-05", "Master F", "1980-05-01", "female", 45, "masters_female"),
        ("ENT-06", "Birthday M", "2014-02-14", "male", 12, "u16_male"),
    ]
    for code, name, birth, sex, age, category in cases:
        entry = enter(event_cli, code, name, birth, sex)
        assert (entry["age_at_start"], entry["category"]) == (age, category)
        assert entry["status"] == "entered"
        assert (entry["fee_due_cents"], entry["fee_paid_cents"], entry["net_cents"]) == (
            2500,
            2500,
            2500,
        )
    women = event_ok(event_cli, "entry-list", "--event", "RACE-01", "--category", "senior_female")
    assert women == []
    juniors = event_ok(event_cli, "entry-list", "--category", "u16_male")
    assert [row["code"] for row in juniors] == ["ENT-02", "ENT-06"]


def test_entry_refusals(event_cli: Cli) -> None:
    add_event(event_cli, "DRAFT-01")
    entry_error(
        event_cli, "event_not_open", "ENT-01", "Ana", "1990-05-01", "female", event="DRAFT-01"
    )
    open_event(event_cli, kind="enduro")
    entry_error(event_cli, "age_outside_kind", "ENT-01", "Young", "2016-06-01", "male", exit_code=2)
    entry_error(
        event_cli,
        "fee_mismatch",
        "ENT-01",
        "Ana",
        "1990-05-01",
        "female",
        exit_code=2,
        fee_paid_cents="2499",
    )
    entry_error(
        event_cli,
        "entered_after_start",
        "ENT-01",
        "Ana",
        "1990-05-01",
        "female",
        exit_code=2,
        entered_on="2026-02-15",
    )
    enter(event_cli, "ENT-01", "Ana Senior", "1990-05-01", "female", bib="7")
    entry_error(event_cli, "duplicate_entrant", "ENT-02", "Ana Senior", "1990-05-01", "female")
    entry_error(event_cli, "duplicate_bib", "ENT-02", "Ben Senior", "1988-05-01", "male", bib="7")
    entry_error(event_cli, "duplicate_entry_code", "ENT-01", "Ben Senior", "1988-05-01", "male")


def test_capacity_waitlist_promotion_and_refund(event_cli: Cli) -> None:
    open_event(event_cli, capacity="2")
    enter_seniors(event_cli, 2)
    assert event_ok(event_cli, "show", "RACE-01")["status"] == "full"
    third = enter(event_cli, "ENT-03", "Cid Senior", "1992-05-01", "female")
    fourth = enter(event_cli, "ENT-04", "Dee Senior", "1991-05-01", "female")
    assert (third["status"], third["waitlist_position"]) == ("waitlisted", 1)
    assert (fourth["status"], fourth["waitlist_position"]) == ("waitlisted", 2)
    entry_error(
        event_cli, "capacity_full", "ENT-05", "Eli Senior", "1990-01-01", "male", no_waitlist="yes"
    )
    checkin_error(event_cli, "entry_waitlisted", "ENT-03", "21")
    withdrawn = event_ok(
        event_cli, "entry-withdraw", "ENT-01", "--on", "2026-02-10", "--reason", "Injury"
    )
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["refund_cents_this_withdrawal"] == 2500
    assert (withdrawn["fee_refunded_cents"], withdrawn["net_cents"]) == (2500, 0)
    assert withdrawn["promoted_entry"] == "ENT-03"
    promoted = event_ok(event_cli, "entry-show", "ENT-03")
    assert (promoted["status"], promoted["waitlist_position"]) == ("entered", None)
    assert event_ok(event_cli, "entry-show", "ENT-04")["waitlist_position"] == 1
    assert event_ok(event_cli, "show", "RACE-01")["status"] == "full"
    event_ok(event_cli, "entry-withdraw", "ENT-04", "--on", "2026-02-11")
    event_ok(event_cli, "entry-withdraw", "ENT-02", "--on", "2026-02-11")
    reopened = event_ok(event_cli, "show", "RACE-01")
    assert (reopened["status"], reopened["spots_remaining"]) == ("open", 1)
    assert (reopened["gross_cents"], reopened["refunded_cents"], reopened["net_cents"]) == (
        10000,
        7500,
        2500,
    )
    event_error(event_cli, "entry_not_withdrawable", "entry-withdraw", "ENT-02")


def test_check_in_issues_and_confirms_bib(event_cli: Cli) -> None:
    open_event(event_cli)
    enter(event_cli, "ENT-01", "Ana Senior", "1990-05-01", "female", bib="11")
    enter(event_cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    checkin_error(event_cli, "bib_mismatch", "ENT-01", "12")
    confirmed = event_ok(event_cli, "check-in", "ENT-01", "--at", "2026-02-14T08:15:00")
    assert (confirmed["status"], confirmed["bib_number"]) == ("checked_in", 11)
    assert confirmed["checked_in_at"] == "2026-02-14T08:15:00"
    checkin_error(event_cli, "bib_required", "ENT-02", exit_code=2)
    checkin_error(event_cli, "duplicate_bib", "ENT-02", "11")
    issued = check_in(event_cli, "ENT-02", "12")
    assert (issued["status"], issued["bib_number"]) == ("checked_in", 12)
    checkin_error(event_cli, "entry_not_entered", "ENT-02", "12")
    shown = event_ok(event_cli, "entry-show", "ENT-01")
    assert shown["result"] is None
    assert shown["protests"] == []
    checked = event_ok(event_cli, "entry-list", "--status", "checked_in")
    assert [row["code"] for row in checked] == ["ENT-01", "ENT-02"]
