"""Daily check-ins: submit/update, history, trends, missing report."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_member, seed_zone


def _ok(cli: Cli, *args: str) -> object:
    return cli.ok("wellness", *args)


def _err(cli: Cli, *args: str, exit_code: int = 1) -> str:
    return cli.error("wellness", *args, exit_code=exit_code)


def _ans(cli: Cli, expected: int, *args: str) -> object:
    return answer(cli, expected, "wellness", *args)


def _window(start: str, end: str) -> tuple[str, ...]:
    return ("--from", start, "--to", end)


def _checkin(
    cli: Cli,
    member: str = "M-01",
    on: str = "2026-12-20",
    sleep: str = "480",
    fatigue: str = "2",
    soreness: str = "1",
    illness: bool = False,
) -> object:
    return _ok(
        cli,
        "checkin",
        *flags(
            member=member,
            on_date=on,
            sleep_minutes=sleep,
            fatigue=fatigue,
            soreness=soreness,
            illness=illness,
        ),
    )


def test_submit_then_resubmit_updates_in_place(cli: Cli) -> None:
    seed_member(cli, certs=())
    created = _checkin(cli)
    assert created == {
        "id": 1,
        "member_code": "M-01",
        "member_name": "Member M-01",
        "on_date": "2026-12-20",
        "sleep_minutes": 480,
        "fatigue": 2,
        "soreness": 1,
        "illness": False,
        "notes": "",
        "action": "created",
    }
    updated = _checkin(cli, sleep="390", fatigue="4", soreness="3", illness=True)
    assert updated["id"] == 1
    assert updated["action"] == "updated"
    assert updated["sleep_minutes"] == 390
    assert updated["illness"] is True
    listed = _ok(cli, "checkin-list", *flags(on_date="2026-12-20"))
    assert len(listed) == 1
    assert listed[0]["fatigue"] == 4
    audit = cli.ok("audit", "list", *flags(entity="wellness_checkin"))
    assert [(entry["action"], entry["actor"]) for entry in audit] == [
        ("update", "dispatch"),
        ("create", "dispatch"),
    ]


def test_checkin_validation_and_not_found(cli: Cli) -> None:
    seed_member(cli, certs=())

    def bad(**overrides: str) -> str:
        values = {"sleep": "480", "fatigue": "2", "soreness": "1", **overrides}
        return _err(
            cli,
            "checkin",
            *flags(
                member="M-01",
                on_date=values.pop("on", "2026-12-20"),
                sleep_minutes=values["sleep"],
                fatigue=values["fatigue"],
                soreness=values["soreness"],
            ),
            exit_code=2,
        )

    assert bad(on="2999-01-01") == "date_in_future"
    assert bad(sleep="1441") == "out_of_range"
    assert bad(sleep="-1") == "out_of_range"
    assert bad(fatigue="0") == "out_of_range"
    assert bad(soreness="6") == "out_of_range"
    assert bad(on="20-12-2026") == "invalid_date"
    assert (
        cli.error(
            "wellness",
            "checkin",
            *flags(
                member="M-99",
                on_date="2026-12-20",
                sleep_minutes="480",
                fatigue="2",
                soreness="1",
            ),
        )
        == "member_not_found"
    )
    assert _err(cli, "checkin-show", "M-01", *flags(on_date="2026-12-20")) == "checkin_not_found"
    # Boundary values are accepted exactly.
    edge = _checkin(cli, sleep="1440", fatigue="5", soreness="5")
    assert edge["sleep_minutes"] == 1440
    zero = _checkin(cli, on="2026-12-21", sleep="0", fatigue="1", soreness="1")
    assert zero["sleep_minutes"] == 0


def test_list_filters_history_and_show(cli: Cli) -> None:
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    _checkin(cli, on="2026-12-18", fatigue="2")
    _checkin(cli, on="2026-12-19", fatigue="3", illness=True)
    _checkin(cli, member="M-02", on="2026-12-19", fatigue="5", illness=True)
    _checkin(cli, on="2026-12-20", fatigue="1")

    shown = _ok(cli, "checkin-show", "M-02", *flags(on_date="2026-12-19"))
    assert shown["fatigue"] == 5
    assert shown["member_name"] == "Member M-02"

    window = _ok(cli, "checkin-list", *_window("2026-12-19", "2026-12-20"))
    assert [(row["on_date"], row["member_code"]) for row in window] == [
        ("2026-12-19", "M-01"),
        ("2026-12-19", "M-02"),
        ("2026-12-20", "M-01"),
    ]
    ill = _ok(cli, "checkin-list", *_window("2026-12-18", "2026-12-20"), "--illness-only")
    assert [row["member_code"] for row in ill] == ["M-01", "M-02"]
    mine = _ok(cli, "checkin-list", *flags(member="M-02", on_date="2026-12-19"))
    assert len(mine) == 1

    history = _ok(cli, "checkin-history", "M-01", *_window("2026-12-19", "2026-12-31"))
    assert [row["on_date"] for row in history] == ["2026-12-19", "2026-12-20"]
    assert (
        _err(cli, "checkin-history", "M-01", *_window("2026-12-20", "2026-12-19"), exit_code=2)
        == "window_invalid"
    )
    assert _err(cli, "checkin-history", "M-99") == "member_not_found"


def test_trends_exact_hundredths(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli, on="2026-12-01", sleep="480", fatigue="2", soreness="1")
    _checkin(cli, on="2026-12-02", sleep="360", fatigue="4", soreness="3", illness=True)
    _checkin(cli, on="2026-12-04", sleep="300", fatigue="5", soreness="5")
    trends = _ok(cli, "checkin-trends", "M-01", *_window("2026-12-01", "2026-12-04"))
    assert trends == {
        "member_code": "M-01",
        "from_on": "2026-12-01",
        "to_on": "2026-12-04",
        "window_days": 4,
        "checkins": 3,
        "coverage_basis_points": 7500,
        "missing_days": 1,
        "longest_streak_days": 2,
        "trailing_streak_days": 1,
        "avg_sleep_minutes_x100": 38000,
        "avg_fatigue_x100": 366,
        "avg_soreness_x100": 300,
        "min_sleep_minutes": 300,
        "illness_days": 1,
        "high_fatigue_days": 2,
        "low_sleep_days": 1,
    }
    empty = _ok(cli, "checkin-trends", "M-01", *_window("2026-11-01", "2026-11-07"))
    assert empty["checkins"] == 0
    assert empty["avg_sleep_minutes_x100"] is None
    assert empty["min_sleep_minutes"] is None
    assert empty["coverage_basis_points"] == 0


def _roster(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    cli.ok(
        "shift",
        "add",
        "S-01",
        *flags(zone="T-01", starts_at="2026-12-20T08:00", ends_at="2026-12-20T16:00"),
    )
    cli.ok("shift", "assign", "S-01", "M-01", *flags(role="lead"))
    cli.ok("shift", "assign", "S-01", "M-02", *flags(role="patroller"))


def test_missing_checkins_report(cli: Cli) -> None:
    _roster(cli)
    _checkin(cli)
    missing = _ans(cli, 1, "checkin-missing", *flags(on_date="2026-12-20"))
    assert missing == [
        {
            "member_code": "M-02",
            "member_name": "Member M-02",
            "on_date": "2026-12-20",
            "shift_codes": ["S-01"],
        }
    ]
    _checkin(cli, member="M-02")
    assert _ans(cli, 0, "checkin-missing", *flags(on_date="2026-12-20")) == []
    # A date nobody is rostered has nobody missing.
    assert _ans(cli, 0, "checkin-missing", *flags(on_date="2026-12-21")) == []


def test_checkin_text_output_and_actor(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli)
    code, out, _ = cli.run("wellness", "checkin-list", *flags(on_date="2026-12-20"))
    assert code == 0
    assert "M-01" in out
    assert "480" in out
    assert (
        cli.error(
            "wellness",
            "checkin",
            *flags(
                member="M-01",
                on_date="2026-12-20",
                sleep_minutes="480",
                fatigue="2",
                soreness="1",
            ),
            actor=None,
            exit_code=2,
        )
        == "actor_required"
    )


def test_notes_round_trip_and_clear_on_update(cli: Cli) -> None:
    seed_member(cli, certs=())
    noted = _ok(
        cli,
        "checkin",
        "--member",
        "M-01",
        "--on-date",
        "2026-12-20",
        "--sleep-minutes",
        "450",
        "--fatigue",
        "3",
        "--soreness",
        "2",
        "--notes",
        "  poor sleep, tent noise  ",
    )
    assert noted["notes"] == "poor sleep, tent noise"
    cleared = _checkin(cli, sleep="450", fatigue="3", soreness="2")
    assert cleared["action"] == "updated"
    assert cleared["notes"] == ""


def test_default_date_is_today(cli: Cli) -> None:
    from datetime import UTC, datetime

    seed_member(cli, certs=())
    today = datetime.now(UTC).date().isoformat()
    submitted = _ok(
        cli,
        "checkin",
        "--member",
        "M-01",
        "--sleep-minutes",
        "500",
        "--fatigue",
        "1",
        "--soreness",
        "1",
    )
    assert submitted["on_date"] == today
    shown = _ok(cli, "checkin-show", "M-01")
    assert shown["id"] == submitted["id"]
    listed = _ok(cli, "checkin-list")
    assert [row["member_code"] for row in listed] == ["M-01"]


def test_missing_ignores_declined_and_cancelled(cli: Cli) -> None:
    _roster(cli)
    cli.ok("shift", "assignment-status", "S-01", "M-02", "declined")
    assert _ans(cli, 1, "checkin-missing", *flags(on_date="2026-12-20")) == [
        {
            "member_code": "M-01",
            "member_name": "Member M-01",
            "on_date": "2026-12-20",
            "shift_codes": ["S-01"],
        }
    ]
    cli.ok("shift", "status", "S-01", "cancelled")
    assert _ans(cli, 0, "checkin-missing", *flags(on_date="2026-12-20")) == []


def test_missing_groups_multiple_shifts(cli: Cli) -> None:
    _roster(cli)
    cli.ok(
        "shift",
        "add",
        "S-02",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-20T18:00",
        "--ends-at",
        "2026-12-20T22:00",
    )
    cli.ok("shift", "assign", "S-02", "M-02", *flags(role="patroller"))
    missing = _ans(cli, 1, "checkin-missing", *flags(on_date="2026-12-20"))
    by_code = {row["member_code"]: row["shift_codes"] for row in missing}
    assert by_code == {"M-01": ["S-01"], "M-02": ["S-01", "S-02"]}


def test_trends_default_window_is_28_days(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli, on="2026-12-20", sleep="420", fatigue="2", soreness="2")
    trends = _ok(cli, "checkin-trends", "M-01", "--to", "2026-12-20")
    assert trends["from_on"] == "2026-11-23"
    assert trends["window_days"] == 28
    assert trends["checkins"] == 1
    assert trends["coverage_basis_points"] == 357
    assert trends["avg_sleep_minutes_x100"] == 42000


def test_list_unknown_member_refused(cli: Cli) -> None:
    seed_member(cli, certs=())
    assert _err(cli, "checkin-list", *flags(member="M-99")) == "member_not_found"
    assert _err(cli, "checkin-trends", "M-99") == "member_not_found"


def test_list_min_fatigue_filter(cli: Cli) -> None:
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    _checkin(cli, on="2026-12-20", fatigue="2")
    _checkin(cli, member="M-02", on="2026-12-20", fatigue="4")
    tired = _ok(cli, "checkin-list", "--on-date", "2026-12-20", "--min-fatigue", "4")
    assert [row["member_code"] for row in tired] == ["M-02"]
    assert _err(cli, "checkin-list", "--min-fatigue", "9", exit_code=2) == "out_of_range"
