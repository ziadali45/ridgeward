"""Error journal: refusals recorded, summarised, and pruned."""

from conftest import Cli, answer, flags, seed_zone_and_member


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
    assert [event["command"] for event in events] == ["zone add", "member show"]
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
    assert summary["internal_errors"] == 0
    assert summary["first_at"] <= summary["last_at"]
    actors = {row["actor"]: row["events"] for row in summary["by_actor"]}
    assert actors == {"dispatch": 2}
    commands = {row["command"]: row["events"] for row in summary["by_command"]}
    assert commands == {"member show": 1, "zone add": 1}


def test_empty_journal_summary_is_success(cli: Cli) -> None:
    summary = answer(cli, 0, "errors", "summary")
    assert isinstance(summary, dict) and summary["total"] == 0


def test_prune_keeps_recent_and_is_audited(cli: Cli) -> None:
    _fail_twice(cli)
    result = cli.ok("errors", "prune", "--older-than-days", "30")
    assert isinstance(result, dict) and result["deleted"] == 0
    audit = cli.ok("audit", "list", *flags(entity="error_journal"))
    assert isinstance(audit, list) and len(audit) == 1
    assert audit[0]["action"] == "prune"


def test_journal_validation_is_loud(cli: Cli) -> None:
    assert cli.validation_error("errors", "list", "--limit", "0") == "out_of_range"
    assert cli.validation_error("errors", "summary", "--days", "0") == "out_of_range"
    assert cli.validation_error("errors", "prune", "--older-than-days", "0") == "out_of_range"
    tracked = cli.ok("errors", "list", *flags(command="errors list"))
    assert isinstance(tracked, list) and len(tracked) == 1
    assert tracked[0]["code"] == "out_of_range"


def test_unexpected_failure_is_journalled_as_internal_error(cli: Cli, monkeypatch: object) -> None:
    """A bug is tracked, not a traceback, and leaks no exception text."""
    import json

    import pytest

    from ridgeward import handlers_ops

    def boom(store: object, settings: object, args: object) -> object:
        raise RuntimeError("patient detail that must not render")

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    monkeypatch.setattr(handlers_ops, "cmd_dashboard", boom)
    code, _, err = cli.json("dashboard")
    assert code == 2
    lines = err.strip().splitlines()
    # The structured log line carries the exception type only; the
    # rendered error is the last line, as for typed errors.
    assert json.loads(lines[0])["event"] == "command_internal_error"
    assert json.loads(lines[0])["error"] == "RuntimeError"
    assert json.loads("\n".join(lines[1:])) == {
        "error": "internal_error",
        "message": "internal error",
    }
    assert "patient detail" not in err
    monkeypatch.undo()
    events = cli.ok("errors", "list")
    assert isinstance(events, list)
    assert events[0]["code"] == "internal_error"
    assert events[0]["exit_code"] == 2
    assert events[0]["command"] == "dashboard"
    assert events[0]["message"] == "internal error: RuntimeError"


def test_journal_actor_and_exit_code_filters(cli: Cli) -> None:
    _fail_twice(cli)
    mine = cli.ok("errors", "list", *flags(actor="dispatch", **{"exit-code": "1"}))
    assert isinstance(mine, list) and len(mine) == 2
    nobody = cli.ok("errors", "list", *flags(actor="night-owl"))
    assert nobody == []
    unusable = cli.ok("errors", "list", *flags(**{"exit-code": "2"}))
    assert unusable == []
    bad = cli.validation_error("errors", "list", *flags(**{"exit-code": "3"}))
    assert bad == "out_of_range"


def test_trend_zero_fills_quiet_days(cli: Cli) -> None:
    _fail_twice(cli)
    code, payload, _ = cli.json("errors", "trend", "--days", "3")
    assert code == 1
    assert isinstance(payload, dict) and payload["total"] == 2
    series = payload["series"]
    assert isinstance(series, list) and len(series) == 3
    assert [entry["events"] for entry in series] == [0, 0, 2]
    assert payload["busiest_day"] == series[-1]["day"]
    assert cli.validation_error("errors", "trend", "--days", "367") == "out_of_range"


def test_list_until_bounds_the_window(cli: Cli) -> None:
    _fail_twice(cli)
    past = cli.ok("errors", "list", *flags(until="2000-01-01T00:00"))
    assert past == []
    future = cli.ok("errors", "list", *flags(until="2999-01-01T00:00"))
    assert isinstance(future, list) and len(future) == 2
    windowed = cli.ok(
        "errors", "list", *flags(since="2000-01-01T00:00", until="2999-01-01T00:00")
    )
    assert isinstance(windowed, list) and len(windowed) == 2
    bad = cli.validation_error(
        "errors", "list", *flags(since="2999-01-01T00:00", until="2000-01-01T00:00")
    )
    assert bad == "invalid_window"


def test_summary_groups_state_recurrence(cli: Cli) -> None:
    _fail_twice(cli)
    code, summary, _ = cli.json("errors", "summary", "--days", "7")
    assert code == 1 and isinstance(summary, dict)
    for row in summary["by_code"]:
        assert row["first_at"] <= row["last_at"]
        assert row["active_days"] == 1
    code, trend, _ = cli.json("errors", "trend", "--days", "3")
    assert code == 1 and isinstance(trend, dict)
    assert trend["days_with_errors"] == 1
    assert trend["internal_error_days"] == 0
