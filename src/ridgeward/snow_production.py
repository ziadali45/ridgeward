"""Completing and recording snowmaking runs: actuals and water draw.

Completion validates the measured actuals (wet bulb, water, energy,
depth, flow against the gun rating), draws the water from the
source as an audited adjustment inside the same transaction, and
stops the gun. Recording lands the same actuals for work logged
after the fact.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import (
    records,
    snow_guns,
    snow_runs,
    snow_sources,
    snowmaking_common,
    timeutil,
    validation,
    vocab_snowmaking,
)
from ridgeward.errors import ValidationError
from ridgeward.store import Store


def validate_actuals(
    gun: dict[str, object], minutes: int, actuals: tuple[int, int, int, int]
) -> tuple[int, int, int, int]:
    """Validate completion actuals, including flow against the rating.

    ``actuals`` is (wet_bulb_c_x10, water_litres, energy_kwh_x10,
    snow_depth_cm) as measured at the gun.
    """
    wet_bulb_c_x10, water_litres, energy_kwh_x10, snow_depth_cm = actuals
    wet_bulb = snowmaking_common.require_run_wet_bulb(wet_bulb_c_x10)
    water = validation.require_int(
        water_litres, "water_litres", minimum=1, maximum=vocab_snowmaking.MAX_WATER_LITRES
    )
    energy = validation.require_int(
        energy_kwh_x10, "energy_kwh_x10", minimum=0, maximum=vocab_snowmaking.MAX_ENERGY_KWH_X10
    )
    depth = validation.require_int(
        snow_depth_cm, "snow_depth_cm", minimum=0, maximum=vocab_snowmaking.MAX_SNOW_DEPTH_CM
    )
    rated = int(str(gun["rated_flow_lpm"]))
    if water * vocab_snowmaking.MAX_FLOW_RATED_DEN > (
        rated * minutes * vocab_snowmaking.MAX_FLOW_RATED_NUM
    ):
        raise ValidationError(
            f"water_litres {water} over {minutes} minutes exceeds 150 percent of "
            f"gun {gun['code']} rated flow {rated} lpm",
            code="flow_above_rated",
        )
    return wet_bulb, water, energy, depth


def _draw_for_run(
    store: Store,
    actor: str,
    source: dict[str, object],
    *,
    run_id: int,
    run_code: object,
    water: int,
    end_stamp: str,
) -> dict[str, object]:
    """Draw a completed run's water as an audited source adjustment."""
    return snow_sources.apply_adjustment(
        store,
        actor,
        source,
        kind="draw",
        litres=water,
        reason=f"snow run {run_code}",
        at_stamp=end_stamp,
        run_id=run_id,
    )


def complete_run(
    store: Store,
    actor: str,
    code: str,
    *,
    ended_at: str,
    wet_bulb_c_x10: int,
    water_litres: int,
    energy_kwh_x10: int,
    snow_depth_cm: int,
) -> dict[str, object]:
    with store.write_transaction():
        run = snow_runs.get_run(store.conn, code)
        records.require_transition(
            vocab_snowmaking.RUN_TRANSITIONS,
            str(run["status"]),
            "completed",
            "snow run",
            str(run["code"]),
        )
        gun = snow_guns.get_gun(store.conn, str(run["gun_code"]))
        start, _planned_end = snow_runs.effective_interval(run)
        end = timeutil.parse_datetime(ended_at, "ended_at")
        minutes = int((end - start).total_seconds()) // 60
        if end <= start or minutes < 1:
            raise ValidationError("ended_at must be after the run start", code="invalid_interval")
        if end - start > timedelta(hours=vocab_snowmaking.MAX_RUN_HOURS):
            raise ValidationError(
                f"a run lasts at most {vocab_snowmaking.MAX_RUN_HOURS} hours",
                code="interval_too_long",
            )
        measured = (wet_bulb_c_x10, water_litres, energy_kwh_x10, snow_depth_cm)
        wet_bulb, water, energy, depth = validate_actuals(gun, minutes, measured)
        snow_runs.require_no_overlap(store.conn, gun, start, end, exclude_id=records.record_id(run))
        source = snow_sources.get_source(store.conn, str(run["source_code"]))
        stamp = timeutil.now_stamp()
        store.conn.execute(
            "UPDATE snow_runs SET status = 'completed', actual_ended_at = ?, "
            "wet_bulb_c_x10 = ?, water_litres = ?, energy_kwh_x10 = ?, "
            "snow_depth_cm = ?, updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(end), wet_bulb, water, energy, depth, stamp, run["id"]),
        )
        adjustment = _draw_for_run(
            store,
            actor,
            source,
            run_id=records.record_id(run),
            run_code=run["code"],
            water=water,
            end_stamp=timeutil.format_datetime(end),
        )
        gun_status = snow_runs.stop_gun(store, gun)
        store.audit(
            actor,
            "complete",
            "snow_run",
            records.record_id(run),
            {"code": run["code"], "gun": gun["code"], "water_litres": water},
        )
    completed = snow_runs.get_run(store.conn, code)
    completed["gun_status"] = gun_status
    completed["source_level_litres"] = adjustment["source_level_litres"]
    completed["source_low"] = adjustment["source_low"]
    return completed


def record_run(
    store: Store,
    actor: str,
    *,
    code: str,
    operator_code: str,
    gun_code: str,
    source_code: str,
    started_at: str,
    ended_at: str,
    wet_bulb_c_x10: int,
    water_litres: int,
    energy_kwh_x10: int,
    snow_depth_cm: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "run code")
    start, end, minutes = snowmaking_common.interval(
        started_at,
        ended_at,
        start_field="started_at",
        end_field="ended_at",
        max_hours=vocab_snowmaking.MAX_RUN_HOURS,
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        gun, source, operator_pk = snow_runs.resolve_parties(
            store, gun_code, source_code, operator_code
        )
        measured = (wet_bulb_c_x10, water_litres, energy_kwh_x10, snow_depth_cm)
        wet_bulb, water, energy, depth = validate_actuals(gun, minutes, measured)
        snow_runs.require_no_overlap(store.conn, gun, start, end)
        records.ensure_code_available(
            store.conn, "snow_runs", clean_code, "snow run", "duplicate_run_code"
        )
        run_id = store.insert_audited(
            actor,
            "record",
            "snow_run",
            "INSERT INTO snow_runs(code, gun_id, source_id, operator_id, status, "
            "starts_at, ends_at, actual_started_at, actual_ended_at, "
            "wet_bulb_c_x10, water_litres, energy_kwh_x10, snow_depth_cm, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?, "
            "?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                gun["id"],
                source["id"],
                operator_pk,
                timeutil.format_datetime(start),
                timeutil.format_datetime(end),
                timeutil.format_datetime(start),
                timeutil.format_datetime(end),
                wet_bulb,
                water,
                energy,
                depth,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "gun": gun["code"], "water_litres": water},
        )
        adjustment = _draw_for_run(
            store,
            actor,
            source,
            run_id=run_id,
            run_code=clean_code,
            water=water,
            end_stamp=timeutil.format_datetime(end),
        )
        gun_status = snow_runs.stop_gun(store, gun) if gun["status"] == "running" else gun["status"]
    recorded = snow_runs.get_run(store.conn, clean_code)
    recorded["gun_status"] = gun_status
    recorded["source_level_litres"] = adjustment["source_level_litres"]
    recorded["source_low"] = adjustment["source_low"]
    return recorded
