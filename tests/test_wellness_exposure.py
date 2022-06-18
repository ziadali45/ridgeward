"""Exposure logs: exact minutes, overlap refusal, totals by member/zone."""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone


def _ok(cli: Cli, *args: str) -> object:
    return cli.ok("wellness", *args)


def _err(cli: Cli, *args: str, exit_code: int = 1) -> str:
    return cli.error("wellness", *args, exit_code=exit_code)


def _span(start: str, end: str) -> tuple[str, ...]:
    return ("--from", start, "--to", end)


def _log(
    cli: Cli,
    member: str = "M-01",
    kind: str = "patrol",
    started: str = "2026-12-20T08:00",
    ended: str = "2026-12-20T12:30",
    zone: str | None = "T-01",
    **extra: str,
) -> object:
    return _ok(
        cli,
        "exposure-add",
        *flags(member=member, kind=kind, started_at=started, ended_at=ended, zone=zone),
        *flags(**extra),
    )


def _seed(cli: Cli) -> None:
    seed_zone(cli)
    seed_zone(cli, "T-02", kind="bowl")
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())


def test_add_exact_record_and_adjacent_log(cli: Cli) -> None:
    _seed(cli)
    record = _log(cli, altitude_m="2800", temperature_c_x10="-55", notes="wind slab check")
    assert record == {
        "id": 1,
        "member_code": "M-01",
        "zone_code": "T-01",
        "kind": "patrol",
        "started_at": "2026-12-20T08:00:00",
        "ended_at": "2026-12-20T12:30:00",
        "altitude_m": 2800,
        "temperature_c_x10": -55,
        "notes": "wind slab check",
        "minutes": 270,
    }
    # Back-to-back is not an overlap.
    adjacent = _log(cli, kind="rescue", started="2026-12-20T12:30", ended="2026-12-20T13:30")
    assert adjacent["minutes"] == 60
    # Zone and measurements are optional and stay null, never invented.
    bare = _log(
        cli,
        member="M-02",
        kind="training",
        started="2026-12-20T09:00",
        ended="2026-12-20T09:45",
        zone=None,
    )
    assert bare["zone_code"] is None
    assert bare["altitude_m"] is None
    assert bare["temperature_c_x10"] is None
    assert bare["minutes"] == 45
    audit = cli.ok("audit", "list", *flags(entity="exposure_log"))
    assert len(audit) == 3
    assert audit[0]["detail"] == {"member": "M-02", "kind": "training", "minutes": 45}


def test_overlap_refused_for_same_member_only(cli: Cli) -> None:
    _seed(cli)
    _log(cli)
    for started, ended in (
        ("2026-12-20T12:00", "2026-12-20T13:00"),
        ("2026-12-20T07:00", "2026-12-20T08:01"),
        ("2026-12-20T09:00", "2026-12-20T10:00"),
        ("2026-12-20T07:00", "2026-12-20T13:00"),
    ):
        assert (
            _err(
                cli,
                "exposure-add",
                *flags(
                    member="M-01",
                    kind="rescue",
                    started_at=started,
                    ended_at=ended,
                    zone="T-01",
                ),
            )
            == "exposure_overlap"
        )
    # Another member may be out at the same time.
    other = _log(cli, member="M-02", started="2026-12-20T09:00", ended="2026-12-20T10:00")
    assert other["minutes"] == 60
    assert len(_ok(cli, "exposure-list")) == 2


def test_exposure_validation(cli: Cli) -> None:
    _seed(cli)

    def bad(**overrides: str) -> str:
        values = {
            "member": "M-01",
            "kind": "patrol",
            "started_at": "2026-12-20T08:00",
            "ended_at": "2026-12-20T12:00",
            "zone": "T-01",
            **overrides,
        }
        return _err(cli, "exposure-add", *flags(**values), exit_code=2)

    assert bad(ended_at="2026-12-20T08:00") == "exposure_window_invalid"
    assert bad(ended_at="2026-12-20T07:59") == "exposure_window_invalid"
    assert bad(started_at="2026-12-20T00:00", ended_at="2026-12-20T16:01") == "exposure_too_long"
    assert bad(altitude_m="8850") == "out_of_range"
    assert bad(altitude_m="-1") == "out_of_range"
    assert bad(temperature_c_x10="-601") == "out_of_range"
    assert bad(temperature_c_x10="501") == "out_of_range"
    assert bad(started_at="2026-12-20") == "invalid_datetime"
    missing_member = _err(
        cli,
        "exposure-add",
        "--member",
        "M-99",
        "--kind",
        "patrol",
        "--started-at",
        "2026-12-20T08:00",
        "--ended-at",
        "2026-12-20T09:00",
    )
    assert missing_member == "member_not_found"
    missing_zone = _err(
        cli,
        "exposure-add",
        "--member",
        "M-01",
        "--kind",
        "rescue",
        "--zone",
        "T-99",
        "--started-at",
        "2026-12-20T10:00",
        "--ended-at",
        "2026-12-20T11:00",
    )
    assert missing_zone == "zone_not_found"
    # Exactly sixteen hours and the envelope edges are accepted.
    longest = _log(
        cli,
        kind="avalanche_control",
        started="2026-12-19T00:00",
        ended="2026-12-19T16:00",
        altitude_m="8849",
        temperature_c_x10="-600",
    )
    assert longest["minutes"] == 960


def test_list_filters(cli: Cli) -> None:
    _seed(cli)
    _log(cli)
    _log(cli, kind="lift_ops", started="2026-12-21T08:00", ended="2026-12-21T10:00", zone="T-02")
    _log(cli, member="M-02", started="2026-12-21T08:00", ended="2026-12-21T09:00")
    by_member = _ok(cli, "exposure-list", *flags(member="M-01"))
    assert [row["kind"] for row in by_member] == ["patrol", "lift_ops"]
    by_zone = _ok(cli, "exposure-list", *flags(zone="T-02"))
    assert [row["member_code"] for row in by_zone] == ["M-01"]
    by_kind = _ok(cli, "exposure-list", *flags(kind="patrol"))
    assert [row["member_code"] for row in by_kind] == ["M-01", "M-02"]
    by_window = _ok(cli, "exposure-list", *_span("2026-12-21", "2026-12-21"))
    assert len(by_window) == 2
    assert _ok(cli, "exposure-list", *_span("2026-12-01", "2026-12-02")) == []
    code, out, _ = cli.run("wellness", "exposure-list", *flags(kind="lift_ops"))
    assert code == 0
    assert "lift_ops" in out


def _totals_seed(cli: Cli) -> None:
    _seed(cli)
    _log(cli, altitude_m="2800", temperature_c_x10="-55")  # M-01 patrol 270
    _log(cli, kind="rescue", started="2026-12-20T12:30", ended="2026-12-20T13:30")
    # Crosses midnight: only the part inside a window counts.
    _log(cli, member="M-02", kind="training", started="2026-12-19T22:00", ended="2026-12-20T02:00")
    _log(
        cli,
        member="M-02",
        kind="patrol",
        started="2026-12-21T08:00",
        ended="2026-12-21T09:00",
        zone="T-02",
    )


def test_totals_clip_to_window(cli: Cli) -> None:
    _totals_seed(cli)
    totals = _ok(cli, "exposure-totals", *_span("2026-12-20", "2026-12-20"))
    assert totals == [
        {
            "member_code": "M-01",
            "from_on": "2026-12-20",
            "to_on": "2026-12-20",
            "total_minutes": 330,
            "by_kind": {"patrol": 270, "rescue": 60},
            "logs": 2,
            "max_altitude_m": 2800,
            "min_temperature_c_x10": -55,
            "avg_minutes_x100": 16500,
        },
        {
            "member_code": "M-02",
            "from_on": "2026-12-20",
            "to_on": "2026-12-20",
            "total_minutes": 120,
            "by_kind": {"training": 120},
            "logs": 1,
            "max_altitude_m": None,
            "min_temperature_c_x10": None,
            "avg_minutes_x100": 12000,
        },
    ]
    wider = _ok(cli, "exposure-totals", *flags(member="M-02"), *_span("2026-12-19", "2026-12-21"))
    assert wider[0]["total_minutes"] == 300
    assert wider[0]["by_kind"] == {"training": 240, "patrol": 60}
    assert wider[0]["logs"] == 2
    assert _ok(cli, "exposure-totals", *_span("2026-11-01", "2026-11-02")) == []


def test_totals_by_zone(cli: Cli) -> None:
    _totals_seed(cli)
    zones = _ok(cli, "exposure-zones", *_span("2026-12-20", "2026-12-21"))
    assert zones == [
        {
            "zone_code": "T-01",
            "from_on": "2026-12-20",
            "to_on": "2026-12-21",
            "total_minutes": 450,
            "by_kind": {"patrol": 270, "rescue": 60, "training": 120},
            "logs": 3,
            "max_altitude_m": 2800,
            "min_temperature_c_x10": -55,
            "members": 2,
            "avg_minutes_x100": 15000,
        },
        {
            "zone_code": "T-02",
            "from_on": "2026-12-20",
            "to_on": "2026-12-21",
            "total_minutes": 60,
            "by_kind": {"patrol": 60},
            "logs": 1,
            "max_altitude_m": None,
            "min_temperature_c_x10": None,
            "members": 1,
            "avg_minutes_x100": 6000,
        },
    ]


def test_every_kind_totals_separately(cli: Cli) -> None:
    _seed(cli)
    kinds = ["patrol", "rescue", "training", "avalanche_control", "lift_ops"]
    for index, kind in enumerate(kinds):
        _log(
            cli,
            kind=kind,
            started=f"2026-12-{15 + index}T08:00",
            ended=f"2026-12-{15 + index}T09:00",
        )
    totals = _ok(cli, "exposure-totals", *_span("2026-12-15", "2026-12-19"))
    assert totals[0]["by_kind"] == dict.fromkeys(kinds, 60)
    assert totals[0]["total_minutes"] == 300
    assert totals[0]["logs"] == 5


def test_year_boundary_clipping(cli: Cli) -> None:
    _seed(cli)
    _log(
        cli,
        kind="rescue",
        started="2026-12-31T23:00",
        ended="2027-01-01T01:30",
        altitude_m="0",
        temperature_c_x10="500",
    )
    december = _ok(cli, "exposure-totals", *_span("2026-12-31", "2026-12-31"))
    assert december[0]["total_minutes"] == 60
    january = _ok(cli, "exposure-totals", *_span("2027-01-01", "2027-01-01"))
    assert january[0]["total_minutes"] == 90
    listed = _ok(cli, "exposure-list", *flags(kind="rescue"))
    assert listed[0]["altitude_m"] == 0
    assert listed[0]["temperature_c_x10"] == 500
    assert listed[0]["minutes"] == 150


def test_zoneless_logs_skip_zone_totals(cli: Cli) -> None:
    _seed(cli)
    _log(cli, zone=None, started="2026-12-20T08:00", ended="2026-12-20T10:00")
    assert _ok(cli, "exposure-zones", *_span("2026-12-20", "2026-12-20")) == []
    totals = _ok(cli, "exposure-totals", *_span("2026-12-20", "2026-12-20"))
    assert totals[0]["total_minutes"] == 120


def test_totals_unknown_member_and_bad_window(cli: Cli) -> None:
    _seed(cli)
    assert _err(cli, "exposure-totals", *flags(member="M-99")) == "member_not_found"
    assert (
        _err(cli, "exposure-list", *_span("2026-12-21", "2026-12-20"), exit_code=2)
        == "window_invalid"
    )
    assert _err(cli, "exposure-list", *flags(zone="T-99")) == "zone_not_found"


def test_list_min_minutes_filter(cli: Cli) -> None:
    _seed(cli)
    _log(cli, started="2026-12-20T08:00", ended="2026-12-20T08:30")
    _log(cli, kind="rescue", started="2026-12-20T09:00", ended="2026-12-20T11:00")
    long_logs = _ok(cli, "exposure-list", "--min-minutes", "60")
    assert [(row["kind"], row["minutes"]) for row in long_logs] == [("rescue", 120)]
    assert _err(cli, "exposure-list", "--min-minutes", "0", exit_code=2) == "out_of_range"
