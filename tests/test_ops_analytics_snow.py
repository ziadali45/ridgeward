"""Operations analytics: snowmaking efficiency and endurance."""

import ops_support as seed
from conftest import Cli, answer


def _gun(cli: Cli, zone_id: int, code: str, status: str = "ready") -> int:
    return seed.put(
        cli,
        "snow_guns",
        code=code,
        zone_id=zone_id,
        name=f"Gun {code}",
        kind="fan",
        status=status,
        rated_flow_lpm=400,
        installed_on="2020-01-01",
    )


def _source(cli: Cli, code: str, capacity: int, level: int, refill: int = 0) -> int:
    return seed.put(
        cli,
        "snow_sources",
        code=code,
        name=f"Source {code}",
        capacity_litres=capacity,
        level_litres=level,
        refill_lpm=refill,
        low_level_pct=20,
    )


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
    zone_id = seed.zone(cli)
    seed.member(cli)
    efficient = _gun(cli, zone_id, "GUN-01")
    thirsty = _gun(cli, zone_id, "GUN-02")
    source = _source(cli, "SRC-01", 1000000, 500000)
    _run(cli, "RUN-01", efficient, source)
    _run(cli, "RUN-02", thirsty, source, water_litres=240000, energy_kwh_x10=9600, snow_depth_cm=12)
    report = answer(cli, 1, "ops", "snow-gun-efficiency")
    assert isinstance(report, dict)
    assert report["guns"] == [
        {
            "gun_code": "GUN-01",
            "gun_status": "ready",
            "runs": 1,
            "water_litres": 96000,
            "energy_kwh_x10": 4800,
            "snow_depth_cm": 12,
            "litres_per_cm_x100": 800000,
            "kwh_per_cm_x100": 4000,
            "needs_attention": False,
        },
        {
            "gun_code": "GUN-02",
            "gun_status": "ready",
            "runs": 1,
            "water_litres": 240000,
            "energy_kwh_x10": 9600,
            "snow_depth_cm": 12,
            "litres_per_cm_x100": 2000000,
            "kwh_per_cm_x100": 8000,
            "needs_attention": True,
        },
    ]
    assert report["attention"] == 1
    raised = answer(cli, 0, "ops", "snow-gun-efficiency", "--max-litres-per-cm", "25000")
    assert isinstance(raised, dict)
    assert raised["attention"] == 0


def test_snow_source_endurance_days(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    seed.member(cli)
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
    report = answer(cli, 1, "ops", "snow-source-endurance", "--as-of", "2026-01-16")
    assert isinstance(report, dict)
    assert report["sources"] == [
        {
            "source_code": "SRC-01",
            "capacity_litres": 1000000,
            "level_litres": 140000,
            "level_pct_x100": 1400,
            "drawn_litres": 490000,
            "refill_litres_per_day": 0,
            "net_draw_litres_per_day_x100": 7000000,
            "days_remaining_x10": 20,
            "below_low_level": True,
            "needs_attention": True,
        },
        {
            "source_code": "SRC-02",
            "capacity_litres": 2000000,
            "level_litres": 1000000,
            "level_pct_x100": 5000,
            "drawn_litres": 0,
            "refill_litres_per_day": 144000,
            "net_draw_litres_per_day_x100": -14400000,
            "days_remaining_x10": None,
            "below_low_level": False,
            "needs_attention": False,
        },
    ]
    assert lake > pond
    assert report["attention"] == 1


def test_snow_plan_adherence_drift(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    seed.member(cli)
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
    report = answer(cli, 1, "ops", "snow-plan-adherence")
    assert isinstance(report, dict)
    assert report["guns"] == [
        {
            "gun_code": "GUN-01",
            "runs": 2,
            "avg_start_delay_minutes_x100": 2000,
            "avg_duration_variance_minutes_x100": -1500,
            "planned_water_litres": 200000,
            "water_litres": 260000,
            "water_variance_pct_x100": 3000,
            "needs_attention": True,
        }
    ]
    assert report["attention"] == 1


def test_snow_wetbulb_bands_cost(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    seed.member(cli)
    gun = _gun(cli, zone_id, "GUN-01")
    source = _source(cli, "SRC-01", 1000000, 500000)
    _run(cli, "RUN-01", gun, source, wet_bulb_c_x10=-100, water_litres=60000, snow_depth_cm=10)
    _run(cli, "RUN-02", gun, source, wet_bulb_c_x10=-60, water_litres=80000, snow_depth_cm=10)
    _run(cli, "RUN-03", gun, source, wet_bulb_c_x10=-10, water_litres=120000, snow_depth_cm=10)
    report = answer(cli, 1, "ops", "snow-wetbulb-bands")
    assert isinstance(report, dict)
    bands = {band["band"]: band for band in report["bands"]}
    assert bands["below_-8"]["litres_per_cm_x100"] == 600000
    assert bands["-8_to_-5"]["litres_per_cm_x100"] == 800000
    assert bands["-5_to_-2"]["runs"] == 0
    assert bands["-5_to_-2"]["litres_per_cm_x100"] is None
    assert bands["above_-2"]["litres_per_cm_x100"] == 1200000
    assert report["attention"] == 1


def test_snow_gun_idle_threshold(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    seed.member(cli)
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
    report = answer(cli, 1, "ops", "snow-gun-idle", "--as-of", "2026-01-31")
    assert isinstance(report, dict)
    assert report["guns"] == [
        {
            "gun_code": "GUN-01",
            "gun_status": "ready",
            "completed_runs": 1,
            "last_run_on": "2026-01-28",
            "idle_days": 3,
            "needs_attention": False,
        },
        {
            "gun_code": "GUN-02",
            "gun_status": "ready",
            "completed_runs": 1,
            "last_run_on": "2026-01-10",
            "idle_days": 21,
            "needs_attention": True,
        },
        {
            "gun_code": "GUN-03",
            "gun_status": "maintenance",
            "completed_runs": 0,
            "last_run_on": None,
            "idle_days": None,
            "needs_attention": False,
        },
    ]
    assert report["attention"] == 1
