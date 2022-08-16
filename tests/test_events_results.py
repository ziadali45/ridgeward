"""Results, rankings, podiums, protests, completion, and reports."""

from __future__ import annotations

from conftest import Cli, answer
from event_support import (
    check_in,
    enter,
    event_error,
    event_ok,
    open_event,
    raced_field,
    record,
    seed_event_base,
    start_event,
)


def test_ranking_ties_gaps_and_non_finishers(cli: Cli) -> None:
    seed_event_base(cli)
    raced_field(cli)
    record(cli, "ENT-01", "finished", "61234")
    record(cli, "ENT-02", "finished", "60000")
    record(cli, "ENT-03", "finished", "61234")
    dns = record(cli, "ENT-04", "dns")
    assert dns["finish_time_ms"] is None
    rows = event_ok(cli, "result-list", "--event", "RACE-01")
    assert [(row["entry_code"], row["rank"], row["gap_ms"]) for row in rows] == [
        ("ENT-02", 1, 0),
        ("ENT-01", 2, 1234),
        ("ENT-03", 2, 1234),
        ("ENT-04", None, None),
    ]
    women = event_ok(cli, "result-list", "--event", "RACE-01", "--category", "senior_female")
    assert [(row["entry_code"], row["rank"]) for row in women] == [
        ("ENT-01", 1),
        ("ENT-03", 1),
        ("ENT-04", None),
    ]
    event_error(
        cli,
        "duplicate_result",
        "result-record",
        "--entry",
        "ENT-01",
        "--outcome",
        "finished",
        "--finish-time-ms",
        "59000",
    )
    completed = event_ok(cli, "status", "RACE-01", "completed")
    assert completed["status"] == "completed"
    assert completed["resulted_entries"] == 4


def test_result_shape_and_entry_state_refusals(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli, capacity="4")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    enter(cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    check_in(cli, "ENT-01", "11")
    event_error(
        cli,
        "event_not_running",
        "result-record",
        "--entry",
        "ENT-01",
        "--outcome",
        "finished",
        "--finish-time-ms",
        "60000",
    )
    start_event(cli)
    event_error(
        cli,
        "finish_time_not_allowed",
        "result-record",
        "--entry",
        "ENT-01",
        "--outcome",
        "dnf",
        "--finish-time-ms",
        "60000",
        exit_code=2,
    )
    event_error(
        cli,
        "entry_not_checked_in",
        "result-record",
        "--entry",
        "ENT-02",
        "--outcome",
        "finished",
        "--finish-time-ms",
        "60000",
    )
    event_error(
        cli,
        "entry_not_dns",
        "result-record",
        "--entry",
        "ENT-01",
        "--outcome",
        "dns",
    )
    dnf = record(cli, "ENT-01", "dnf")
    assert (dnf["outcome"], dnf["finish_time_ms"], dnf["amendments"]) == ("dnf", None, 0)
    event_error(cli, "entries_unresulted", "status", "RACE-01", "completed")
    record(cli, "ENT-02", "dns")
    assert event_ok(cli, "status", "RACE-01", "completed")["status"] == "completed"


def test_start_refunds_waitlist_and_podium_ties(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli, capacity="3")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    enter(cli, "ENT-02", "Bea Senior", "1991-05-01", "female")
    enter(cli, "ENT-03", "Cid Senior", "1992-05-01", "female")
    enter(cli, "ENT-04", "Dee Senior", "1993-05-01", "female")
    for code, bib in (("ENT-01", "11"), ("ENT-02", "12"), ("ENT-03", "13")):
        check_in(cli, code, bib)
    started = start_event(cli)
    assert (started["refunded_count"], started["refunded_cents_this_move"]) == (1, 2500)
    waitlisted = event_ok(cli, "entry-show", "ENT-04")
    assert (waitlisted["status"], waitlisted["refund_reason"]) == (
        "refunded",
        "waitlist_not_promoted",
    )
    record(cli, "ENT-01", "finished", "60000")
    record(cli, "ENT-02", "finished", "61000")
    record(cli, "ENT-03", "finished", "61000")
    podium = event_ok(cli, "podium", "--event", "RACE-01")
    assert podium["podium_places"] == 3
    category = podium["categories"][0]
    assert category["category"] == "senior_female"
    assert [(row["entry_code"], row["rank"]) for row in category["podium"]] == [
        ("ENT-01", 1),
        ("ENT-02", 2),
        ("ENT-03", 2),
    ]


def test_protest_window_amendment_and_rejection(cli: Cli) -> None:
    seed_event_base(cli)
    raced_field(cli)
    record(cli, "ENT-01", "finished", "61234")
    record(cli, "ENT-02", "dq")
    record(cli, "ENT-03", "finished", "62000")
    record(cli, "ENT-04", "dns")
    event_error(
        cli,
        "protest_window_closed",
        "protest-file",
        "PR-01",
        "--entry",
        "ENT-02",
        "--filed-by",
        "Ben Senior",
        "--grounds",
        "Gate judge error",
        "--at",
        "2026-02-14T12:31:00",
    )
    filed = event_ok(
        cli,
        "protest-file",
        "PR-01",
        "--entry",
        "ENT-02",
        "--filed-by",
        "Ben Senior",
        "--grounds",
        "Gate judge error",
        "--at",
        "2026-02-14T12:30:00",
    )
    assert filed["status"] == "filed"
    event_error(
        cli,
        "duplicate_open_protest",
        "protest-file",
        "PR-02",
        "--entry",
        "ENT-02",
        "--filed-by",
        "Ben Senior",
        "--grounds",
        "Again",
        "--at",
        "2026-02-14T12:30:00",
    )
    event_error(cli, "open_protests", "status", "RACE-01", "completed")
    event_error(
        cli,
        "amendment_no_change",
        "protest-decide",
        "PR-01",
        "--decision",
        "upheld",
        "--outcome",
        "dq",
        exit_code=2,
    )
    decided = event_ok(
        cli,
        "protest-decide",
        "PR-01",
        "--decision",
        "upheld",
        "--outcome",
        "finished",
        "--finish-time-ms",
        "60500",
        "--at",
        "2026-02-14T12:45:00",
        "--decision-notes",
        "Video review",
    )
    assert decided["status"] == "upheld"
    assert (decided["amended_outcome"], decided["amended_finish_time_ms"]) == ("finished", 60500)
    assert decided["result"]["amendments"] == 1
    rows = event_ok(cli, "result-list", "--event", "RACE-01")
    assert [(row["entry_code"], row["rank"]) for row in rows[:2]] == [
        ("ENT-02", 1),
        ("ENT-01", 2),
    ]
    event_error(
        cli,
        "protest_already_decided",
        "protest-decide",
        "PR-01",
        "--decision",
        "rejected",
    )
    event_ok(
        cli,
        "protest-file",
        "PR-02",
        "--entry",
        "ENT-01",
        "--filed-by",
        "Ana Senior",
        "--grounds",
        "Timing drift",
        "--at",
        "2026-02-14T12:20:00",
    )
    rejected = event_ok(
        cli,
        "protest-decide",
        "PR-02",
        "--decision",
        "rejected",
        "--at",
        "2026-02-14T12:50:00",
    )
    assert rejected["result"]["finish_time_ms"] == 61234
    assert rejected["result"]["amendments"] == 0
    assert [row["code"] for row in event_ok(cli, "protest-list", "--status", "upheld")] == ["PR-01"]
    assert event_ok(cli, "status", "RACE-01", "completed")["status"] == "completed"
    audit = cli.ok("audit", "list", "--entity", "event_result")
    assert audit[0]["action"] == "amend"
    assert audit[0]["detail"]["from_outcome"] == "dq"
    assert audit[0]["detail"]["to_finish_time_ms"] == 60500


def test_reports_exact_and_negative(cli: Cli) -> None:
    seed_event_base(cli)
    raced_field(cli)
    record(cli, "ENT-01", "finished", "60000")
    summary = answer(cli, 1, "event", "summary", "--as-of", "2026-02-14")
    assert summary["events_starting"] == 1
    assert summary["events_running"] == 1
    assert (summary["confirmed_entries"], summary["checked_in_entries"]) == (4, 3)
    assert (summary["results_recorded"], summary["finishers"]) == (1, 1)
    assert summary["unresulted_running"] == 3
    assert summary["attention"] == 3
    assert (summary["gross_cents"], summary["refunded_cents"], summary["net_cents"]) == (
        10000,
        0,
        10000,
    )
    entries = answer(cli, 1, "event", "entries-report", "--event", "RACE-01")
    assert entries["entries_total"] == 4
    assert entries["attention"] == 1
    by_category = {row["category"]: row for row in entries["rows"]}
    assert by_category["senior_female"]["entries"] == 3
    assert by_category["senior_male"]["net_cents"] == 2500
    results = answer(cli, 1, "event", "results-report", "--event", "RACE-01")
    assert results["finishers_total"] == 1
    assert results["events"][0]["fastest_ms"] == 60000
    assert results["events"][0]["unresulted"] == 3
    assert results["attention"] == 3
    revenue = event_ok(cli, "revenue", "--by", "kind")
    assert revenue["rows"] == [
        {
            "group": "race",
            "entries": 4,
            "gross_cents": 10000,
            "refunded_cents": 0,
            "net_cents": 10000,
        }
    ]
    by_day = event_ok(
        cli, "revenue", "--by", "day", "--from-on", "2026-02-01", "--to-on", "2026-02-01"
    )
    assert by_day["totals"]["net_cents"] == 10000
    empty = event_ok(cli, "revenue", "--by", "event", "--from-on", "2026-03-01")
    assert empty["rows"] == []
    assert empty["totals"]["entries"] == 0
