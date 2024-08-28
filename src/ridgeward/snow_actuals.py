"""Snowmaking run actuals: validation and water draw.

Split from ``snow_production``, which keeps completing and
recording runs. Measured actuals are checked against the
gun rating here, and a completed run's water leaves its
source as an audited adjustment in the same transaction.
"""

from __future__ import annotations

from ridgeward import snow_source_adjustments, snowmaking_common, validation, vocab_snowmaking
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
    return snow_source_adjustments.apply_adjustment(
        store,
        actor,
        source,
        kind="draw",
        litres=water,
        reason=f"snow run {run_code}",
        at_stamp=end_stamp,
        run_id=run_id,
    )
