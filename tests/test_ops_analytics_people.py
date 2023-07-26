"""Operations analytics: members, shifts, training, schedule."""

import ops_support as seed
from conftest import Cli, answer


def _cert(cli: Cli, member_id: int, kind: str, expires: str) -> int:
    return seed.put(
        cli,
        "certifications",
        member_id=member_id,
        kind=kind,
        issued_on="2025-01-01",
        expires_on=expires,
    )


def test_cert_expiry_forecast_sole_holder(cli: Cli) -> None:
    first = seed.member(cli, "M-01")
    second = seed.member(cli, "M-02", role="patroller")
    third = seed.member(cli, "M-03", role="medic")
    fourth = seed.member(cli, "M-04", role="patroller")
    _cert(cli, first, "patrol", "2026-02-10")
    _cert(cli, second, "patrol", "2027-01-01")
    _cert(cli, third, "first_aid", "2026-01-15")
    _cert(cli, fourth, "avalanche_level_1", "2026-02-20")
    report = answer(cli, 1, "ops", "cert-expiry-forecast", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["kinds"] == [
        {
            "kind": "avalanche_level_1",
            "holders": 1,
            "valid_holders": 1,
            "expiring": 1,
            "expired": 0,
            "sole_holder_risk": True,
        },
        {
            "kind": "first_aid",
            "holders": 1,
            "valid_holders": 0,
            "expiring": 1,
            "expired": 1,
            "sole_holder_risk": True,
        },
        {
            "kind": "patrol",
            "holders": 2,
            "valid_holders": 2,
            "expiring": 1,
            "expired": 0,
            "sole_holder_risk": False,
        },
    ]
    assert [e["member_code"] for e in report["expiring"]] == ["M-03", "M-01", "M-04"]
    assert report["expiring"][0]["days_until_expiry"] == -17
    assert report["attention"] == 3


def test_shift_fill_rate_by_zone(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    members = [seed.member(cli, f"M-0{index}") for index in range(1, 5)]
    first = seed.put(
        cli,
        "shifts",
        code="SH-01",
        zone_id=zone_id,
        starts_at="2026-02-02T08:00:00",
        ends_at="2026-02-02T16:00:00",
        min_staff=3,
        status="confirmed",
    )
    second = seed.put(
        cli,
        "shifts",
        code="SH-02",
        zone_id=zone_id,
        starts_at="2026-02-03T08:00:00",
        ends_at="2026-02-03T16:00:00",
        min_staff=2,
        status="planned",
    )
    for member_id, status in [
        (members[0], "confirmed"),
        (members[1], "assigned"),
        (members[2], "declined"),
    ]:
        seed.put(
            cli,
            "assignments",
            shift_id=first,
            member_id=member_id,
            assignment_role="patroller",
            status=status,
        )
    for member_id in members[:2]:
        seed.put(
            cli,
            "assignments",
            shift_id=second,
            member_id=member_id,
            assignment_role="patroller",
            status="confirmed",
        )
    report = answer(
        cli, 1, "ops", "shift-fill-rate", "--from-on", "2026-02-01", "--to-on", "2026-02-28"
    )
    assert isinstance(report, dict)
    assert report["zones"] == [
        {
            "zone_code": "T-01",
            "shifts": 2,
            "min_staff": 5,
            "assigned": 4,
            "understaffed_shifts": 1,
            "fill_rate_pct_x100": 8000,
        }
    ]
    assert report["attention"] == 1


def test_member_hours_equity_spread(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    busy = seed.member(cli, "M-01")
    light = seed.member(cli, "M-02", role="patroller")
    seed.member(cli, "M-03", role="medic")
    for index, hours in enumerate((8, 8, 8)):
        shift = seed.put(
            cli,
            "shifts",
            code=f"SH-0{index}",
            zone_id=zone_id,
            starts_at=f"2026-02-0{index + 2}T08:00:00",
            ends_at=f"2026-02-0{index + 2}T{8 + hours}:00:00",
            min_staff=1,
            status="confirmed",
        )
        seed.put(
            cli,
            "assignments",
            shift_id=shift,
            member_id=busy,
            assignment_role="lead",
            status="confirmed",
        )
    shift = seed.put(
        cli,
        "shifts",
        code="SH-09",
        zone_id=zone_id,
        starts_at="2026-02-05T08:00:00",
        ends_at="2026-02-05T12:00:00",
        min_staff=1,
        status="confirmed",
    )
    seed.put(
        cli,
        "assignments",
        shift_id=shift,
        member_id=light,
        assignment_role="patroller",
        status="completed",
    )
    report = answer(cli, 1, "ops", "member-hours-equity")
    assert isinstance(report, dict)
    assert report["total_minutes"] == 1680
    assert report["members"] == [
        {
            "member_code": "M-01",
            "role": "lead",
            "shifts": 3,
            "minutes": 1440,
            "share_pct_x100": 8571,
        },
        {
            "member_code": "M-02",
            "role": "patroller",
            "shifts": 1,
            "minutes": 240,
            "share_pct_x100": 1429,
        },
        {"member_code": "M-03", "role": "medic", "shifts": 0, "minutes": 0, "share_pct_x100": 0},
    ]
    assert report["max_min_ratio_x100"] == 600
    assert report["attention"] == 1


def test_training_throughput_by_kind(cli: Cli) -> None:
    instructor = seed.member(cli)
    members = [seed.member(cli, f"M-1{index}", role="patroller") for index in range(5)]
    course = seed.put(
        cli,
        "courses",
        code="CRS-01",
        title="Patrol refresher",
        certification_kind="patrol",
        duration_minutes=240,
        provider="Internal",
    )
    session = seed.put(
        cli,
        "course_sessions",
        code="SES-01",
        course_id=course,
        starts_at="2026-02-10T09:00:00",
        ends_at="2026-02-10T13:00:00",
        location="Hut",
        instructor_member_id=instructor,
        capacity=10,
    )
    outcomes = [
        ("attended", 90),
        ("attended", 80),
        ("absent", None),
        ("absent", None),
        ("excused", None),
    ]
    for member_id, (status, score) in zip(members, outcomes, strict=True):
        seed.put(
            cli,
            "attendance",
            session_id=session,
            member_id=member_id,
            status=status,
            score_percent=score,
        )
    report = answer(cli, 1, "ops", "training-throughput")
    assert isinstance(report, dict)
    assert report["kinds"] == [
        {
            "certification_kind": "patrol",
            "sessions": 1,
            "capacity": 10,
            "enrolled": 2,
            "attended": 2,
            "absent": 2,
            "excused": 1,
            "attendance_rate_pct_x100": 5000,
            "seat_use_pct_x100": 2000,
            "avg_score_x100": 8500,
            "needs_attention": True,
        }
    ]
    assert report["attention"] == 1


def test_schedule_plan_risk_gaps(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    member_id = seed.member(cli)
    plan = seed.put(
        cli,
        "schedule_plans",
        code="PLAN-01",
        starts_on="2026-02-05",
        ends_on="2026-02-11",
        status="approved",
        force_approved=1,
    )
    later = seed.put(
        cli,
        "schedule_plans",
        code="PLAN-02",
        starts_on="2026-03-01",
        ends_on="2026-03-07",
        status="draft",
        force_approved=0,
    )
    slots = [
        (plan, "patroller", "filled", member_id),
        (plan, "patroller", "unfilled", None),
        (plan, "medic", "unfilled", None),
        (later, "medic", "unfilled", None),
    ]
    for index, (plan_id, role, status, who) in enumerate(slots):
        seed.put(
            cli,
            "plan_assignments",
            plan_id=plan_id,
            requirement_id=1,
            member_id=who,
            zone_id=zone_id,
            role=role,
            priority="normal",
            on_date="2026-02-05",
            seat=index + 1,
            starts_at="2026-02-05T08:00:00",
            ends_at="2026-02-05T16:00:00",
            status=status,
        )
    report = answer(cli, 1, "ops", "schedule-plan-risk", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["plans"] == [
        {
            "plan_code": "PLAN-01",
            "status": "approved",
            "starts_on": "2026-02-05",
            "force_approved": True,
            "filled": 1,
            "unfilled": 2,
            "risky": True,
        },
        {
            "plan_code": "PLAN-02",
            "status": "draft",
            "starts_on": "2026-03-01",
            "force_approved": False,
            "filled": 0,
            "unfilled": 1,
            "risky": False,
        },
    ]
    assert report["roles"] == [
        {"role": "medic", "filled": 0, "unfilled": 2, "unfilled_rate_pct_x100": 10000},
        {"role": "patroller", "filled": 1, "unfilled": 1, "unfilled_rate_pct_x100": 5000},
    ]
    assert report["attention"] == 2
