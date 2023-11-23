"""Shared mechanics for the commerce reports.

One window rule, one signed basis-point rule, and one ageing
rule serve every commerce leaf, so two reports over the same
window can never disagree about which days or buckets a cent
belongs to. Money stays exact integer cents throughout; a rate
is basis points of a stated base, rounded half up on magnitude.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import EnvironmentError_, ValidationError
from ridgeward.vocab_commerce import AGE_BUCKETS, AREAS, LEAD_BUCKETS


def window(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    """An optional inclusive commerce window as stored date text."""
    return dc.window_bounds(from_on, to_on)


def required_window(from_on: str | None, to_on: str | None) -> tuple[date, date]:
    """A commerce window with both ends stated, for yield maths.

    Yield divides by the days in the window, so an open end
    would silently change the denominator; both ends are
    required and ordered instead of defaulted.
    """
    if not from_on or not to_on:
        raise ValidationError(
            "this report needs both --from-on and --to-on", code="window_required"
        )
    first, last = dc.date_range(from_on, to_on)
    if first is None or last is None:
        raise EnvironmentError_("internal record shape broken: stated window lost an end")
    return first, last


def as_of_day(as_of: str | None) -> date:
    """The ageing anchor: a stated day, else today (UTC)."""
    return dc.as_of_date(as_of)


def bps(part: int, whole: int) -> int:
    """Basis points of a base, signed, zero when the base is not positive.

    250 of 10,000 is 250 bps; -1 of 3 is -3,333 bps, the mirror
    of the positive rounding, so a loss rate reads the same way
    a gain rate does.
    """
    if whole <= 0 or part == 0:
        return 0
    magnitude = dc.ratio_round(abs(part) * 10_000, whole)
    return -magnitude if part < 0 else magnitude


def per_unit(cents: int, units: int) -> int:
    """Exact cents per unit, signed, zero when there are no units."""
    if units <= 0 or cents == 0:
        return 0
    magnitude = dc.ratio_round(abs(cents), units)
    return -magnitude if cents < 0 else magnitude


def average_x10(total: int, count: int) -> int:
    """A signed average in tenths, for days and guests per booking."""
    if count <= 0 or total == 0:
        return 0
    magnitude = dc.ratio_round(abs(total) * 10, count)
    return -magnitude if total < 0 else magnitude


def bucket_of(days: int, buckets: tuple[tuple[str, int | None], ...]) -> str:
    """The ageing or lead bucket a day count falls in.

    A negative age (a refund dated after the anchor) lands in
    the first bucket rather than vanishing: the money exists,
    only its dating is odd, and the report must still foot.
    """
    for label, oldest in buckets:
        if oldest is None or days <= oldest:
            return label
    return buckets[-1][0]


def age_bucket(days: int) -> str:
    """The refund/receivable ageing bucket for a day count."""
    return bucket_of(days, AGE_BUCKETS)


def lead_bucket(days: int) -> str:
    """The booking lead-time bucket for a day count."""
    return bucket_of(days, LEAD_BUCKETS)


def blank_buckets(
    buckets: tuple[tuple[str, int | None], ...],
) -> dict[str, dict[str, int]]:
    """Zeroed count-and-cents buckets in vocabulary order."""
    return {label: {"count": 0, "cents": 0} for label, _ in buckets}


def bucket_rows(buckets: dict[str, dict[str, int]]) -> list[dict[str, object]]:
    """Ageing buckets as ordered rows, empty buckets kept at zero."""
    return [
        {"bucket": label, "count": figures["count"], "cents": figures["cents"]}
        for label, figures in buckets.items()
    ]


def num(payload: dict[str, object], field: str) -> int:
    """One exact integer figure from a report payload."""
    return dc.num(payload, field)


def row_totals(rows: list[dict[str, object]], fields: tuple[str, ...]) -> dict[str, int]:
    """Each named figure summed over the report rows, exactly."""
    return {field: sum(num(row, field) for row in rows) for field in fields}


def totals_of(payload: dict[str, object]) -> dict[str, object]:
    """The totals block of an area revenue payload."""
    return records.dict_value(payload["totals"], "totals")


def area_choice(area: str | None) -> str | None:
    """An optional single-area filter, validated against the areas."""
    if area is None:
        return None
    return validation.require_choice(area, "area", AREAS)


def window_payload(
    rows: list[dict[str, object]],
    totals: object,
    attention: int,
    **head: object,
) -> dict[str, object]:
    """The commerce report envelope: stated head fields, then rows.

    Each leaf declares only what heads its report -- the window,
    a grouping, a threshold -- in the order it has always stated
    them; rows, totals, and the attention count close every
    payload in that order, so two leaves cannot drift apart.
    """
    return {**head, "rows": rows, "totals": totals, "attention": attention}


def attention_over(rows: list[dict[str, object]], field: str, limit: int) -> int:
    """Rows whose exact figure passes a stated limit, counted."""
    return sum(1 for row in rows if num(row, field) > limit)


def day_text(day: date) -> str:
    """A date as the stored ISO text every query binds."""
    return timeutil.format_date(day)


def query(conn: sqlite3.Connection, sql: str, values: tuple[object, ...] = ()) -> list[sqlite3.Row]:
    """Run one aggregate query; commerce never writes."""
    return conn.execute(sql, values).fetchall()


def scalar(conn: sqlite3.Connection, sql: str, values: tuple[object, ...] = ()) -> int:
    """One exact integer from a single-value aggregate query."""
    row = conn.execute(sql, values).fetchone()
    return int(row[0]) if row is not None and row[0] is not None else 0


def rows_of(payload: dict[str, object]) -> list[dict[str, object]]:
    """The row list of an area report payload, narrowed once."""
    return records.dict_list(payload["rows"], "rows")
