"""Wellness stand-downs: lifecycle, refusals, shift blocking.

Split from ``test_wellness_fatigue``, which keeps fatigue
flags, rest compliance, readiness, and the summary. A
stand-down is ordered, expires by derivation, and blocks
shift assignment while it stands.
"""

from conftest import Cli, area_helpers, flags, seed_member, seed_zone

ON = "2028-12-20"

_ok, _, _ans, _err = area_helpers("wellness")


def _standdown(
    cli: Cli,
    code: str = "SD-01",
    member: str = "M-02",
    ordered_by: str = "M-01",
    starts: str = "2028-12-28",
    ends: str = "2028-12-30",
    reason: str = "fatigue",
) -> object:
    return _ok(
        cli,
        "standdown-add",
        code,
        *flags(member=member, ordered_by=ordered_by, starts_on=starts, ends_on=ends, reason=reason),
    )


def _standdown_seed(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    seed_member(cli, "M-05", certs=())


def test_standdown_lifecycle_and_derived_expiry(cli: Cli) -> None:
    _standdown_seed(cli)
    created = _standdown(cli)
    assert created["status"] == "active"
    assert created["days"] == 3
    assert created["member_code"] == "M-02"
    assert created["ordered_by_code"] == "M-01"
    assert created["cleared_by_code"] is None
    past = _standdown(cli, code="SD-02", starts="2028-12-10", ends="2028-12-12", reason="illness")
    assert past["status"] == "expired"
    shown = _ok(cli, "standdown-show", "SD-02", *flags(as_of="2028-12-11"))
    assert shown["status"] == "active"
    active = _ok(cli, "standdown-list", *flags(status="active", as_of=ON))
    assert [row["code"] for row in active] == ["SD-01"]
    expired = _ok(cli, "standdown-list", *flags(status="expired", as_of=ON))
    assert [row["code"] for row in expired] == ["SD-02"]
    by_member = _ok(cli, "standdown-list", *flags(member="M-02", as_of=ON))
    assert [row["code"] for row in by_member] == ["SD-02", "SD-01"]
    covering = _ans(cli, 1, "standdown-active", *flags(on_date="2028-12-29"))
    assert [row["code"] for row in covering] == ["SD-01"]
    assert _ans(cli, 0, "standdown-active", *flags(on_date=ON)) == []
    cleared = _ok(
        cli,
        "standdown-clear",
        "SD-01",
        *flags(cleared_by="M-05", cleared_on="2028-12-29"),
    )
    assert cleared["status"] == "cleared"
    assert cleared["cleared_by_code"] == "M-05"
    assert cleared["cleared_on"] == "2028-12-29"
    audit = cli.ok("audit", "list", *flags(entity="stand_down"))
    assert [entry["action"] for entry in audit] == ["clear", "create", "create"]


def test_standdown_refusals(cli: Cli) -> None:
    _standdown_seed(cli)
    _standdown(cli)

    def add_error(**overrides: str) -> str:
        values = {
            "code": "SD-09",
            "member": "M-02",
            "ordered_by": "M-01",
            "starts_on": "2029-01-05",
            "ends_on": "2029-01-06",
            "reason": "fatigue",
            **overrides,
        }
        code = values.pop("code")
        return _err(cli, "standdown-add", code, *flags(**values))

    assert add_error(starts_on="2028-12-30", ends_on="2029-01-02") == "standdown_overlap"
    assert add_error(ordered_by="M-02") == "standdown_requires_lead"
    assert add_error(code="SD-01") == "duplicate_standdown_code"
    assert (
        _err(
            cli,
            "standdown-add",
            "SD-10",
            *flags(
                member="M-02",
                ordered_by="M-01",
                starts_on="2029-01-06",
                ends_on="2029-01-05",
                reason="fatigue",
            ),
            exit_code=2,
        )
        == "standdown_window_invalid"
    )
    assert _err(cli, "standdown-show", "SD-99") == "standdown_not_found"
    # Clearing: non-lead refused, then a lead succeeds exactly once.
    assert (
        _err(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-02", cleared_on="2028-12-29"))
        == "standdown_requires_lead"
    )
    _ok(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-01", cleared_on="2028-12-29"))
    assert (
        _err(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-01", cleared_on="2028-12-29"))
        == "standdown_not_active"
    )
    # A lead cannot clear their own stand-down.
    _standdown(cli, code="SD-03", member="M-05", starts="2029-01-10", ends="2029-01-11")
    assert (
        _err(cli, "standdown-clear", "SD-03", *flags(cleared_by="M-05", cleared_on="2029-01-10"))
        == "standdown_self_clear"
    )


def test_standdown_blocks_shift_assignment(cli: Cli) -> None:
    _standdown_seed(cli)
    _standdown(cli)
    for code, day in (("S-01", "2028-12-29"), ("S-02", "2028-12-31")):
        cli.ok(
            "shift",
            "add",
            code,
            *flags(zone="T-01", starts_at=f"{day}T08:00", ends_at=f"{day}T16:00"),
        )
    assert (
        cli.error("shift", "assign", "S-01", "M-02", *flags(role="patroller"))
        == "member_stood_down"
    )
    outside = cli.ok("shift", "assign", "S-02", "M-02", *flags(role="patroller"))
    assert outside["status"] == "assigned"
    _ok(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-01", cleared_on="2028-12-28"))
    freed = cli.ok("shift", "assign", "S-01", "M-02", *flags(role="patroller"))
    assert freed["status"] == "assigned"


def test_standdown_reason_filter_and_notes(cli: Cli) -> None:
    _standdown_seed(cli)
    noted = cli.ok(
        "wellness",
        "standdown-add",
        "SD-20",
        "--member",
        "M-02",
        "--ordered-by",
        "M-01",
        "--starts-on",
        "2029-02-01",
        "--ends-on",
        "2029-02-03",
        "--reason",
        "injury",
        "--notes",
        "knee review on return",
    )
    assert noted["notes"] == "knee review on return"
    assert noted["reason"] == "injury"
    _standdown(cli, code="SD-21", starts="2029-03-01", ends="2029-03-02", reason="personal")
    injury = _ok(cli, "standdown-list", *flags(reason="injury", as_of="2029-02-02"))
    assert [row["code"] for row in injury] == ["SD-20"]
    personal = _ok(cli, "standdown-list", *flags(reason="personal", as_of="2029-02-02"))
    assert personal[0]["status"] == "active"
    assert personal[0]["days"] == 2
