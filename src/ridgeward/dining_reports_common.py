"""Shared report arithmetic for the guest-facing areas, split from dining_common.

Day summaries, status counts, and per-guest derivations the
banquet, dining, kids, lodge, spa, and tour reports share.
The grouped-revenue engine lives in ``grouped_revenue``;
dining_common keeps the write-side mechanics: tax, bill
splitting, set cleaning, and status prologues."""

from __future__ import annotations

from datetime import date

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.dining_common import as_of_date, ratio_round

# Re-exported for the report modules, which state their SQL and
# figures locally but share these mechanics under one import.
__all__ = ["dc", "timeutil", "validation"]


def day_sum(from_clause: str, day_expr: str, expr: str, condition: str = "") -> str:
    """One day aggregate subquery over the summary's ``d`` day row.

    Kids, spa, and tour summaries each state their from clause and
    day expression once, beside their summary SQL; the expression
    and condition are literal fragments from that definition,
    never user input.
    """
    return (
        f"(SELECT COALESCE(SUM({expr}), 0) FROM {from_clause}, d "
        f"WHERE {day_expr} = d.day{condition})"
    )


def day_summary(
    conn: records.Connection, as_of: str | None, sql: str, fields_text: str
) -> tuple[dict[str, object], str]:
    """The integer field block of a day summary report.

    Dining and tour summaries share the shape: one aggregate query
    bound to the as-of day, every named field an exact integer,
    then each area adds its own derived figures and attention
    count. Returns the report and the day text for follow-up
    queries in the same window.
    """
    day_text = timeutil.format_date(as_of_date(as_of))
    row = conn.execute(sql, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    for field in fields_text.split():
        report[field] = int(row[field])
    return report, day_text


def status_counts(
    conn: records.Connection, sql: str, day_text: str, statuses: tuple[str, ...]
) -> dict[str, int]:
    """Counts by status for one day, every status present at zero.

    The query selects ``status`` and ``n`` grouped by status; the
    literal SQL stays at the call site, only the zero-filling
    shape every summary repeats lives here.
    """
    counts = dict.fromkeys(statuses, 0)
    for row in conn.execute(sql, (day_text,)).fetchall():
        counts[str(row["status"])] = int(row["n"])
    return counts


def per_unit(numerator: int, denominator: int) -> int:
    """Exact cents per guest/night/enrolment, zero when none."""
    return ratio_round(numerator, denominator) if denominator else 0


def net_per_guest(entry: dict[str, object]) -> None:
    """Derive one grouped entry's net cents per guest, in place.

    Banquet, spa, and tour revenue all state guests and net
    cents per group and read the same per-guest figure off
    them, so the derivation lives with the grouped-revenue
    mechanics instead of as a closure per area.
    """
    entry["net_per_guest_cents"] = per_unit(
        records.int_field(entry, "net_cents"), records.int_field(entry, "guests")
    )


def net_per_guest_total(totals: dict[str, int]) -> dict[str, int]:
    """The totals-side net cents per guest, as an extra-totals part."""
    return {"net_per_guest_cents": per_unit(totals["net_cents"], totals["guests"])}


def window_span(start: str | None, end: str | None) -> tuple[date, date]:
    """Both ends of a report window, defaulting to today.

    One stated end pins the other to it, so a single-day report
    needs only one bound.
    """
    if start:
        first = timeutil.parse_stored_date(start)
        return first, timeutil.parse_stored_date(end) if end else first
    if end:
        last = timeutil.parse_stored_date(end)
        return last, last
    today = as_of_date(None)
    return today, today
