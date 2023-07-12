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
