"""Operations analytics: members, shifts, training, schedule."""

import ops_support as seed
from conftest import Cli


def _cert(cli: Cli, member_id: int, kind: str, expires: str) -> int:
    return seed.certification(cli, member_id, kind, "2025-01-01", expires)


def test_cert_expiry_forecast_sole_holder(cli: Cli) -> None:
    first = seed.member(cli, "M-01")
    second = seed.member(cli, "M-02", role="patroller")
    third = seed.member(cli, "M-03", role="medic")
    fourth = seed.member(cli, "M-04", role="patroller")
    _cert(cli, first, "patrol", "2026-02-10")
    _cert(cli, second, "patrol", "2027-01-01")
    _cert(cli, third, "first_aid", "2026-01-15")
    _cert(cli, fourth, "avalanche_level_1", "2026-02-20")
    report = seed.report(
        cli, 1, "ops", "cert-expiry-forecast", "--as-of", "2026-02-01", attention=3
    )
    assert seed.values(report, "kinds")[0] == [0, 1, 1, "avalanche_level_1", True, 1]
    assert seed.values(report, "kinds")[1] == [1, 1, 1, "first_aid", True, 0]
    assert seed.values(report, "kinds")[2] == [0, 1, 2, "patrol", False, 2]
    assert [e["member_code"] for e in report["expiring"]] == ["M-03", "M-01", "M-04"]
    assert report["expiring"][0]["days_until_expiry"] == -17


def test_shift_fill_rate_by_zone(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    members = [seed.member(cli, f"M-0{index}") for index in range(1, 5)]
    first = seed.shift(
        cli, "SH-01", zone_id, "2026-02-02T08:00:00", "2026-02-02T16:00:00", 3, "confirmed"
    )
    second = seed.shift(
        cli, "SH-02", zone_id, "2026-02-03T08:00:00", "2026-02-03T16:00:00", 2, "planned"
    )
    for member_id, status in [
        (members[0], "confirmed"),
        (members[1], "assigned"),
        (members[2], "declined"),
    ]:
        seed.assignment(cli, first, member_id, "patroller", status)
    for member_id in members[:2]:
        seed.assignment(cli, second, member_id, "patroller", "confirmed")
    report = seed.report(
        cli,
        1,
        "ops",
        "shift-fill-rate",
        "--from-on",
        "2026-02-01",
        "--to-on",
        "2026-02-28",
        attention=1,
    )
    assert seed.values(report, "zones")[0] == [4, 8000, 5, 2, 1, "T-01"]


def test_member_hours_equity_spread(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    busy = seed.member(cli, "M-01")
    light = seed.member(cli, "M-02", role="patroller")
    seed.member(cli, "M-03", role="medic")
    for index, hours in enumerate((8, 8, 8)):
        shift = seed.shift(
            cli,
            f"SH-0{index}",
            zone_id,
            f"2026-02-0{index + 2}T08:00:00",
            f"2026-02-0{index + 2}T{8 + hours}:00:00",
            1,
            "confirmed",
        )
        seed.assignment(cli, shift, busy, "lead", "confirmed")
    shift = seed.shift(
        cli, "SH-09", zone_id, "2026-02-05T08:00:00", "2026-02-05T12:00:00", 1, "confirmed"
    )
    seed.assignment(cli, shift, light, "patroller", "completed")
    report = seed.report(cli, 1, "ops", "member-hours-equity", attention=1)
    assert report["total_minutes"] == 1680
    assert seed.values(report, "members")[0] == ["M-01", 1440, "lead", 8571, 3]
    assert seed.values(report, "members")[1] == ["M-02", 240, "patroller", 1429, 1]
    assert seed.values(report, "members")[2] == ["M-03", 0, "medic", 0, 0]
    assert report["max_min_ratio_x100"] == 600


def test_training_throughput_by_kind(cli: Cli) -> None:
    instructor = seed.member(cli)
    members = [seed.member(cli, f"M-1{index}", role="patroller") for index in range(5)]
    course = seed.course(cli, "CRS-01", "Patrol refresher", "patrol", 240, "Internal")
    session = seed.course_session(
        cli, "SES-01", course, "2026-02-10T09:00:00", "2026-02-10T13:00:00", "Hut", instructor, 10
    )
    outcomes = [
        ("attended", 90),
        ("attended", 80),
        ("absent", None),
        ("absent", None),
        ("excused", None),
    ]
    for member_id, (status, score) in zip(members, outcomes, strict=True):
        seed.attendance(cli, session, member_id, status, score)
    report = seed.report(cli, 1, "ops", "training-throughput", attention=1)
    assert seed.values(report, "kinds")[0] == [2, 5000, 2, 8500, 10, "patrol", 2, 1, True, 2000, 1]


def test_schedule_plan_risk_gaps(cli: Cli) -> None:
    zone_id, member_id = seed.base(cli)
    plan = seed.schedule_plan(cli, "PLAN-01", "2026-02-05", "2026-02-11", "approved", 1)
    later = seed.schedule_plan(cli, "PLAN-02", "2026-03-01", "2026-03-07", "draft", 0)
    slots = [
        (plan, "patroller", "filled", member_id),
        (plan, "patroller", "unfilled", None),
        (plan, "medic", "unfilled", None),
        (later, "medic", "unfilled", None),
    ]
    for index, (plan_id, role, status, who) in enumerate(slots):
        seed.plan_assignment(
            cli,
            plan_id,
            1,
            who,
            zone_id,
            role,
            "normal",
            "2026-02-05",
            index + 1,
            "2026-02-05T08:00:00",
            "2026-02-05T16:00:00",
            status,
        )
    report = seed.report(cli, 1, "ops", "schedule-plan-risk", "--as-of", "2026-02-01", attention=2)
    assert seed.values(report, "plans")[0] == [
        1,
        True,
        "PLAN-01",
        True,
        "2026-02-05",
        "approved",
        2,
    ]
    assert seed.values(report, "plans")[1] == [0, False, "PLAN-02", False, "2026-03-01", "draft", 1]
    assert seed.values(report, "roles")[0] == [0, "medic", 2, 10000]
    assert seed.values(report, "roles")[1] == [1, "patroller", 1, 5000]
