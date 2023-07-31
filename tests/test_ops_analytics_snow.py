"""Operations analytics: snowmaking efficiency and endurance."""

import ops_support as seed
from conftest import Cli


def _gun(cli: Cli, zone_id: int, code: str, status: str = "ready") -> int:
    return seed.snow_gun(cli, code, zone_id, f"Gun {code}", "fan", status, 400, "2020-01-01")


def _source(cli: Cli, code: str, capacity: int, level: int, refill: int = 0) -> int:
    return seed.snow_source(cli, code, f"Source {code}", capacity, level, refill, 20)


def _run(cli: Cli, code: str, gun_id: int, source_id: int, **over: object) -> int:
    fields: dict[str, object] = {
        "code": code,
        "gun_id": gun_id,
        "source_id": source_id,
        "operator_id": 1,
        "status": "completed",
        "starts_at": "2026-01-10T20:00:00",
        "ends_at": "2026-01-11T04:00:00",
        "actual_started_at": "2026-01-10T20:00:00",
        "actual_ended_at": "2026-01-11T04:00:00",
        "planned_water_litres": 100000,
        "wet_bulb_c_x10": -60,
        "water_litres": 96000,
        "energy_kwh_x10": 4800,
        "snow_depth_cm": 12,
    }
    fields.update(over)
    return seed.put(cli, "snow_runs", **fields)


def test_snow_gun_efficiency_per_cm(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    efficient = _gun(cli, zone_id, "GUN-01")
    thirsty = _gun(cli, zone_id, "GUN-02")
    source = _source(cli, "SRC-01", 1000000, 500000)
    _run(cli, "RUN-01", efficient, source)
    _run(cli, "RUN-02", thirsty, source, water_litres=240000, energy_kwh_x10=9600, snow_depth_cm=12)
    report = seed.report(cli, 1, "ops", "snow-gun-efficiency", attention=1)
    assert seed.values(report, "guns")[0] == [
        4800,
        "GUN-01",
        "ready",
        4000,
        800000,
        False,
        1,
        12,
        96000,
    ]
    assert seed.values(report, "guns")[1] == [
        9600,
        "GUN-02",
        "ready",
        8000,
        2000000,
        True,
        1,
        12,
        240000,
    ]
    seed.report(cli, 0, "ops", "snow-gun-efficiency", "--max-litres-per-cm", "25000", attention=0)


def test_snow_source_endurance_days(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    gun = _gun(cli, zone_id, "GUN-01")
    pond = _source(cli, "SRC-01", 1000000, 140000)
    lake = _source(cli, "SRC-02", 2000000, 1000000, refill=100)
    for index in range(7):
        day = f"2026-01-{10 + index:02d}"
        _run(
            cli,
            f"RUN-{index}",
            gun,
            pond,
            starts_at=f"{day}T20:00:00",
            ends_at=f"{day}T23:00:00",
            actual_started_at=f"{day}T20:00:00",
            actual_ended_at=f"{day}T23:00:00",
            water_litres=70000,
        )
    report = seed.report(
        cli, 1, "ops", "snow-source-endurance", "--as-of", "2026-01-16", attention=1
    )
    assert seed.values(report, "sources")[0] == [
        True,
        1000000,
        20,
        490000,
        140000,
        1400,
        True,
        7000000,
        0,
        "SRC-01",
    ]
    assert seed.values(report, "sources")[1] == [
        False,
        2000000,
        None,
        0,
        1000000,
        5000,
        False,
        -14400000,
        144000,
        "SRC-02",
    ]
    assert lake > pond


def test_snow_plan_adherence_drift(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    gun = _gun(cli, zone_id, "GUN-01")
    source = _source(cli, "SRC-01", 1000000, 500000)
    _run(
        cli,
        "RUN-01",
        gun,
        source,
        actual_started_at="2026-01-10T20:30:00",
        actual_ended_at="2026-01-11T04:30:00",
        planned_water_litres=100000,
        water_litres=130000,
    )
    _run(
        cli,
        "RUN-02",
        gun,
        source,
        starts_at="2026-01-11T20:00:00",
        ends_at="2026-01-12T04:00:00",
        actual_started_at="2026-01-11T20:10:00",
        actual_ended_at="2026-01-12T03:40:00",
        planned_water_litres=100000,
        water_litres=130000,
    )
    report = seed.report(cli, 1, "ops", "snow-plan-adherence", attention=1)
    assert seed.values(report, "guns")[0] == [-1500, 2000, "GUN-01", True, 200000, 2, 260000, 3000]


def test_snow_wetbulb_bands_cost(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    gun = _gun(cli, zone_id, "GUN-01")
    source = _source(cli, "SRC-01", 1000000, 500000)
    _run(cli, "RUN-01", gun, source, wet_bulb_c_x10=-100, water_litres=60000, snow_depth_cm=10)
    _run(cli, "RUN-02", gun, source, wet_bulb_c_x10=-60, water_litres=80000, snow_depth_cm=10)
    _run(cli, "RUN-03", gun, source, wet_bulb_c_x10=-10, water_litres=120000, snow_depth_cm=10)
    report = seed.report(cli, 1, "ops", "snow-wetbulb-bands", attention=1)
    bands = {band["band"]: band for band in report["bands"]}
    assert bands["below_-8"]["litres_per_cm_x100"] == 600000
    assert bands["-8_to_-5"]["litres_per_cm_x100"] == 800000
    assert bands["-5_to_-2"]["runs"] == 0
    assert bands["-5_to_-2"]["litres_per_cm_x100"] is None
    assert bands["above_-2"]["litres_per_cm_x100"] == 1200000


def test_snow_gun_idle_threshold(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    busy = _gun(cli, zone_id, "GUN-01")
    stale = _gun(cli, zone_id, "GUN-02")
    _gun(cli, zone_id, "GUN-03", status="maintenance")
    source = _source(cli, "SRC-01", 1000000, 500000)
    _run(
        cli,
        "RUN-01",
        busy,
        source,
        actual_started_at="2026-01-28T20:00:00",
        starts_at="2026-01-28T20:00:00",
        ends_at="2026-01-29T04:00:00",
        actual_ended_at="2026-01-29T04:00:00",
    )
    _run(cli, "RUN-02", stale, source, actual_started_at="2026-01-10T20:00:00")
    report = seed.report(cli, 1, "ops", "snow-gun-idle", "--as-of", "2026-01-31", attention=1)
    assert seed.values(report, "guns")[0] == [1, "GUN-01", "ready", 3, "2026-01-28", False]
    assert seed.values(report, "guns")[1] == [1, "GUN-02", "ready", 21, "2026-01-10", True]
    assert seed.values(report, "guns")[2] == [0, "GUN-03", "maintenance", None, None, False]
