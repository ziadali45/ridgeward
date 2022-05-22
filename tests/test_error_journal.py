"""Error journal: refusals recorded, summarised, and pruned."""

from __future__ import annotations

from conftest import Cli, flags, seed_zone_and_member


def _fail_twice(cli: Cli) -> None:
    seed_zone_and_member(cli)
    assert cli.error("member", "show", "M-99") == "member_not_found"
    assert (
        cli.error("zone", "add", "T-01", *flags(name="Duplicate", kind="trail"), exit_code=1)
        == "duplicate_zone_code"
    )


def test_refusals_are_journalled_with_code_and_command(cli: Cli) -> None:
    _fail_twice(cli)
    events = cli.ok("errors", "list")
    assert isinstance(events, list)
    assert [event["code"] for event in events] == [
        "duplicate_zone_code",
        "member_not_found",
    ]
    assert [event["command"] for event in events] == ["zone", "member"]
    assert [event["exit_code"] for event in events] == [1, 1]
    assert all(event["actor"] == "dispatch" for event in events)


def test_journal_filters_and_summary(cli: Cli) -> None:
    _fail_twice(cli)
    only = cli.ok("errors", "list", *flags(code="member_not_found"))
    assert isinstance(only, list) and len(only) == 1
    code, summary, _ = cli.json("errors", "summary", "--days", "7")
    assert code == 1  # errors exist: a negative answer, not success
    assert isinstance(summary, dict)
    assert summary["total"] == 2
    assert summary["negative_answers"] == 2
    assert summary["unusable_input"] == 0
    by_code = {row["code"]: row["events"] for row in summary["by_code"]}
    assert by_code == {"duplicate_zone_code": 1, "member_not_found": 1}


def test_empty_journal_summary_is_success(cli: Cli) -> None:
    code, summary, _ = cli.json("errors", "summary")
    assert code == 0
    assert isinstance(summary, dict) and summary["total"] == 0


def test_prune_keeps_recent_and_is_audited(cli: Cli) -> None:
    _fail_twice(cli)
    result = cli.ok("errors", "prune", "--older-than-days", "30")
    assert isinstance(result, dict) and result["deleted"] == 0
    audit = cli.ok("audit", "list", *flags(entity="error_journal"))
    assert isinstance(audit, list) and len(audit) == 1
    assert audit[0]["action"] == "prune"


def test_journal_validation_is_loud(cli: Cli) -> None:
    assert cli.error("errors", "list", "--limit", "0", exit_code=2) == "out_of_range"
    assert cli.error("errors", "summary", "--days", "0", exit_code=2) == "out_of_range"
    assert cli.error("errors", "prune", "--older-than-days", "0", exit_code=2) == "out_of_range"
