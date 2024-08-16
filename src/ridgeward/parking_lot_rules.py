"""Parking lot capacity and rate rules.

Split from ``parking_lots``, which keeps the register
declarations. The space mix must fit capacity, a stated
max stay has a floor, rates are bounded, and an update may
never shrink a space class below the vehicles already
inside it.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_parking import MAX_MAX_STAY_MINUTES, MIN_MAX_STAY_MINUTES


def _check_space_mix(capacity: int, ev_spaces: int, accessible_spaces: int) -> None:
    if ev_spaces + accessible_spaces > capacity:
        raise ValidationError(
            f"ev_spaces {ev_spaces} plus accessible_spaces {accessible_spaces} "
            f"exceed capacity {capacity}",
            code="spaces_exceed_capacity",
        )

def _check_max_stay(max_stay_minutes: int) -> int:
    clean = validation.require_int(
        max_stay_minutes, "max_stay_minutes", minimum=0, maximum=MAX_MAX_STAY_MINUTES
    )
    if 0 < clean < MIN_MAX_STAY_MINUTES:
        raise ValidationError(
            f"max_stay_minutes must be 0 (no limit) or at least {MIN_MAX_STAY_MINUTES}",
            code="out_of_range",
        )
    return clean

def _rate(value: int, field: str, maximum: int) -> int:
    return validation.require_int(value, field, minimum=0, maximum=maximum)

def _lot_midcheck(cleaned: dict[str, object]) -> None:
    _check_space_mix(
        int(str(cleaned["capacity"])),
        int(str(cleaned["ev_spaces"])),
        int(str(cleaned["accessible_spaces"])),
    )

def _lot_guard(
    _store: Store, lot: dict[str, object], updates: dict[str, object], _kw: dict[str, object]
) -> None:
    merged = {**lot, **updates}
    floors = (
        ("capacity", "occupancy"),
        ("ev_spaces", "ev_inside"),
        ("accessible_spaces", "accessible_inside"),
    )
    for field, inside_field in floors:
        if dc.num(merged, field) < dc.num(lot, inside_field):
            raise ConflictError(
                f"lot {lot['code']} {field} {merged[field]} below "
                f"{lot[inside_field]} already inside",
                code="capacity_below_occupancy",
            )
    _check_space_mix(
        dc.num(merged, "capacity"),
        dc.num(merged, "ev_spaces"),
        dc.num(merged, "accessible_spaces"),
    )
    standard_spaces = (
        dc.num(merged, "capacity")
        - dc.num(merged, "ev_spaces")
        - dc.num(merged, "accessible_spaces")
    )
    if standard_spaces < dc.num(lot, "standard_inside"):
        raise ConflictError(
            f"lot {lot['code']} standard spaces {standard_spaces} below "
            f"{lot['standard_inside']} already inside",
            code="capacity_below_occupancy",
        )
