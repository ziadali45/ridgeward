"""Exposure logs: recording, overlap rules, and listing."""

from conftest import Cli, area_helpers, flags, seed_member, seed_zone

_ok, _, _, _err = area_helpers("wellness")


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


def test_list_min_minutes_filter(cli: Cli) -> None:
    _seed(cli)
    _log(cli, started="2026-12-20T08:00", ended="2026-12-20T08:30")
    _log(cli, kind="rescue", started="2026-12-20T09:00", ended="2026-12-20T11:00")
    long_logs = _ok(cli, "exposure-list", "--min-minutes", "60")
    assert [(row["kind"], row["minutes"]) for row in long_logs] == [("rescue", 120)]
    assert _err(cli, "exposure-list", "--min-minutes", "0", exit_code=2) == "out_of_range"
