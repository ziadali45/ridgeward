"""Shared mechanics for the snowmaking modules.

Exact integer arithmetic for derived production rates, the weather
verdict, and interval checks. Member, date, and update mechanics are
reused from ``terrain_common`` and ``records`` rather than copied:
they are the same rules (active member, no future install date, audited updates)
under a second name.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from ridgeward import records, terrain_common, timeutil, validation, vocab_snowmaking
from ridgeward.errors import ValidationError

# Re-exported for the snowmaking modules, which state their runs
# locally but share these mechanics under one import.
__all__ = ["records", "timeutil", "validation", "vocab_snowmaking"]

past_date = terrain_common.past_date
as_of_date = terrain_common.as_of_date
apply_updates = records.apply_updates
grouped_counts = terrain_common.grouped_counts
overdue_days = terrain_common.overdue_days


def ratio_round(numerator: int, denominator: int) -> int:
    """Round-half-up integer division for non-negative values."""
    return (2 * numerator + denominator) // (2 * denominator)


def flow_lpm_x10(water_litres: int, duration_minutes: int) -> int:
    """Tenths of a litre per minute over a run."""
    return ratio_round(water_litres * 10, duration_minutes)


def kwh_per_m3_x100(energy_kwh_x10: int, water_litres: int) -> int | None:
    """Hundredths of a kWh per cubic metre of water; None at no water."""
    if water_litres <= 0:
        return None
    return ratio_round(energy_kwh_x10 * 10_000, water_litres)


def pct_x10(part: int, whole: int) -> int | None:
    """Tenths of a percent, or None when there is nothing to rate."""
    if whole <= 0:
        return None
    return ratio_round(part * 1_000, whole)



def average_x10(total: int, count: int) -> int:
    """A signed average in tenths, half up on magnitude.

    Early stays early and a refunded day stays negative, so the
    sign rides outside the rounding instead of through it; no
    observations average to zero. Commerce and parking reports
    reuse it through ``dining_common`` rather than restating it.
    """
    if count <= 0 or total == 0:
        return 0
    magnitude = ratio_round(abs(total) * 10, count)
    return -magnitude if total < 0 else magnitude


def bps(part: int, whole: int) -> int:
    """Basis points of a base, signed, zero when the base is not positive.

    250 of 10,000 is 250 bps; -1 of 3 is -3,333 bps, the mirror
    of the positive rounding, so a loss rate reads the same way
    a gain rate does. Commerce reports and work-order variance
    reuse it through ``dining_common`` rather than restating it.
    """
    if whole <= 0 or part == 0:
        return 0
    magnitude = ratio_round(abs(part) * 10_000, whole)
    return -magnitude if part < 0 else magnitude


def verdict(wet_bulb_c_x10: int, wind_kmh: int) -> str:
    """Judge a forecast window for making snow that stays put."""
    if wet_bulb_c_x10 <= vocab_snowmaking.SUITABLE_WET_BULB_C_X10 and (
        wind_kmh <= vocab_snowmaking.SUITABLE_WIND_KMH
    ):
        return "suitable"
    if wet_bulb_c_x10 <= vocab_snowmaking.MAX_RUN_WET_BULB_C_X10 and (
        wind_kmh <= vocab_snowmaking.MARGINAL_WIND_KMH
    ):
        return "marginal"
    return "unsuitable"


def require_wet_bulb(value: int | None, field: str = "wet_bulb_c_x10") -> int:
    return validation.require_int(
        value,
        field,
        minimum=vocab_snowmaking.MIN_WET_BULB_C_X10,
        maximum=vocab_snowmaking.MAX_WET_BULB_C_X10,
    )


def require_run_wet_bulb(value: int | None) -> int:
    """A run's wet bulb, refusing air too warm to freeze droplets."""
    clean = require_wet_bulb(value)
    if clean > vocab_snowmaking.MAX_RUN_WET_BULB_C_X10:
        raise ValidationError(
            f"wet_bulb_c_x10 must be at most {vocab_snowmaking.MAX_RUN_WET_BULB_C_X10} "
            f"(-2.0 C) to make snow, got {clean}",
            code="wet_bulb_too_warm",
        )
    return clean


def interval(
    starts_at: str | None,
    ends_at: str | None,
    *,
    start_field: str = "starts_at",
    end_field: str = "ends_at",
    max_hours: int,
) -> tuple[datetime, datetime, int]:
    """Parse a required interval; returns start, end, whole minutes."""
    if not starts_at or not ends_at:
        raise ValidationError(f"{start_field} and {end_field} are required", code="missing_field")
    start = timeutil.parse_datetime(starts_at, start_field)
    end = timeutil.parse_datetime(ends_at, end_field)
    minutes = int((end - start).total_seconds()) // 60
    if end <= start or minutes < 1:
        raise ValidationError(f"{end_field} must be after {start_field}", code="invalid_interval")
    if end - start > timedelta(hours=max_hours):
        raise ValidationError(
            f"interval must be at most {max_hours} hours", code="interval_too_long"
        )
    return start, end, minutes


def window_bounds(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    """An optional report window as stored date text, either end open."""
    first, last = date_range(from_on, to_on)
    return (
        timeutil.format_date(first) if first else None,
        timeutil.format_date(last) if last else None,
    )


def date_range(from_on: str | None, to_on: str | None) -> tuple[date | None, date | None]:
    """An optional inclusive date range for reports, ordered."""
    start = timeutil.parse_date(from_on, "from") if from_on else None
    end = timeutil.parse_date(to_on, "to") if to_on else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to must not be before from", code="invalid_interval")
    return start, end
