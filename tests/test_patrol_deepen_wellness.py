"""Patrol-core deepening: wellness sleep debt."""

from conftest import Cli, flags, seed_member


def _checkin(cli: Cli, member: str, on: str, sleep: int, **extra: str) -> None:
    cli.ok(
        "wellness",
        "checkin",
        *flags(
            member=member,
            on_date=on,
            sleep_minutes=str(sleep),
            fatigue="3",
            soreness="2",
            **extra,
        ),
    )


def test_sleep_debt_flags_heavy_debt(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    seed_member(cli, "M-03", role="medic", certs=())
    # M-01: three 5-hour nights against an 8-hour target = 540 debt,
    # plus one 6-hour night = 660 total, over the 600 flag.
    for day in ("2026-01-08", "2026-01-09", "2026-01-10"):
        _checkin(cli, "M-01", day, 300)
    _checkin(cli, "M-01", "2026-01-11", 360)
    # M-02 sleeps 9 hours: no debt, and surplus never offsets.
    _checkin(cli, "M-02", "2026-01-10", 540)
    _checkin(cli, "M-02", "2026-01-11", 540)
    code, payload, _ = cli.json("wellness", "sleep-debt", "--on-date", "2026-01-11", "--days", "7")
    assert code == 1
    assert payload["from_on"] == "2026-01-05"
    assert payload["flagged_count"] == 1
    assert payload["members_without_checkins"] == 1
    rows = {row["member_code"]: row for row in payload["members"]}
    assert rows["M-01"]["debt_minutes"] == 660
    assert rows["M-01"]["checkins"] == 4
    assert rows["M-01"]["missing_days"] == 3
    assert rows["M-01"]["short_nights"] == 4
    assert rows["M-01"]["worst_sleep_minutes"] == 300
    assert rows["M-01"]["avg_sleep_minutes_x100"] == 31500
    assert rows["M-01"]["flagged"] is True
    assert rows["M-02"]["debt_minutes"] == 0
    assert rows["M-03"]["checkins"] == 0
    assert rows["M-03"]["avg_sleep_minutes_x100"] is None
    assert payload["members"][0]["member_code"] == "M-01"
    relaxed = cli.ok(
        "wellness",
        "sleep-debt",
        "--on-date",
        "2026-01-11",
        "--days",
        "7",
        "--flag-debt-minutes",
        "661",
    )
    assert relaxed["flagged_count"] == 0


def test_sleep_debt_no_members(cli: Cli) -> None:
    payload = cli.ok("wellness", "sleep-debt", "--on-date", "2026-01-11")
    assert payload["members"] == []
    assert payload["flagged_count"] == 0
    assert payload["members_without_checkins"] == 0
    assert payload["target_minutes"] == 480
    assert payload["from_on"] == "2026-01-05"
    assert payload["to_on"] == "2026-01-11"
    assert payload["days"] == 7
    assert payload["flag_debt_minutes"] == 600
    assert len(payload["members"]) == 0
