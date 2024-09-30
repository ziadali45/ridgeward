"""Ticket product shape rules: what each kind and age band demands.

The product register sells the catalogue; whether a stated
product is a coherent shape is decided here -- validity days
inside the kind's bounds, points only on a points product, a
refund cutoff only on a season product, and age bounds that
never run backwards against the band defaults.
"""

from __future__ import annotations

from datetime import date

from ridgeward import validation
from ridgeward import vocab_ticketing as vocab
from ridgeward.errors import ValidationError


def kind_shape(
    kind: str, validity_days: int | None, points: int | None, cutoff: date | None
) -> tuple[int, int | None]:
    """Validity and points a kind demands, refusing the wrong shape."""
    low, high = vocab.KIND_VALIDITY_DAYS[kind]
    if kind == "day" and validity_days is None:
        validity_days = 1
    if validity_days is None:
        raise ValidationError(
            f"validity_days is required for a {kind} product", code="missing_field"
        )
    validity = validation.require_int(validity_days, "validity_days", minimum=low, maximum=high)
    if kind == "points":
        clean_points = validation.require_int(
            points, "points", minimum=1, maximum=vocab.MAX_PRODUCT_POINTS
        )
    elif points is not None:
        raise ValidationError(
            f"points only belong on a points product, not {kind}", code="points_not_allowed"
        )
    else:
        clean_points = None
    if kind == "season" and cutoff is None:
        raise ValidationError(
            "refund_cutoff_on is required for a season product", code="missing_field"
        )
    if kind != "season" and cutoff is not None:
        raise ValidationError(
            f"refund_cutoff_on only belongs on a season product, not {kind}",
            code="cutoff_not_allowed",
        )
    return validity, clean_points


def age_bounds(band: str, min_age: int | None, max_age: int | None) -> tuple[int, int | None]:
    default_low, default_high = vocab.AGE_BAND_BOUNDS[band]
    low = validation.require_int(
        default_low if min_age is None else min_age,
        "min_age",
        minimum=0,
        maximum=vocab.MAX_AGE_YEARS,
    )
    high = (
        default_high
        if max_age is None
        else validation.require_int(max_age, "max_age", minimum=0, maximum=vocab.MAX_AGE_YEARS)
    )
    if high is not None and high < low:
        raise ValidationError(
            f"max_age {high} must not be below min_age {low}", code="invalid_age_bounds"
        )
    return low, high
