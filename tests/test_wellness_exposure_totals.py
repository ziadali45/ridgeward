"""Exposure totals by window, zone, and kind."""

from conftest import Cli, flags
from test_wellness_exposure import _err, _log, _ok, _seed, _span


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
