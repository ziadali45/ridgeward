"""Shared report arithmetic for the guest-facing areas, split from dining_common.

Day summaries, status counts, grouped entries, and exact-cent
revenue payloads the banquet, dining, kids, lodge, spa, and tour
reports share. dining_common keeps the write-side mechanics:
tax, bill splitting, set cleaning, and status prologues."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.dining_common import as_of_date, ratio_round

# Re-exported for the report modules, which state their SQL and
# figures locally but share these mechanics under one import.
__all__ = ["dc", "timeutil", "validation"]

# The hooks every grouped-revenue caller may supply: derive one
# entry in place, add exact totals, or adjust entries and totals
# together once both are known.
Derive = Callable[[dict[str, object]], None]
ExtraTotals = Callable[[dict[str, int]], dict[str, int]]
TotalsDerive = Callable[[list[dict[str, object]], dict[str, int]], None]


@dataclass(frozen=True)
class RevenueWindow:
    """One grouped-revenue question: grouped by what, over which days.

    Either end may be open; the grouping name is the caller's
    validated choice, stated once instead of travelling as three
    loose arguments through every revenue helper.
    """

    grouping: str
    start: str | None
    end: str | None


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


def grouped_entries(
    rows: list[records.Row], fields: tuple[str, ...], *, group_key: str = "group"
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Grouped revenue rows and their exact totals.

    Each query selects ``grp`` plus integer figure columns; the
    entry shape and the summing are the same in every area, so
    only the literal SQL and the derived per-unit figures stay
    at the call site. ``group_key`` names the group in the entry
    where an area states it as its day rather than a group.
    """
    totals = dict.fromkeys(fields, 0)
    entries: list[dict[str, object]] = []
    for row in rows:
        entry: dict[str, object] = {group_key: str(row["grp"])}
        for field in fields:
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        entries.append(entry)
    return entries, totals


def revenue_payload(
    entries: list[dict[str, object]],
    window: RevenueWindow,
    totals: dict[str, int],
    extra_totals: dict[str, int] | None = None,
) -> dict[str, object]:
    """The grouped-revenue envelope every area returns."""
    return {
        "rows": entries,
        "by": window.grouping,
        "from_on": window.start,
        "to_on": window.end,
        "totals": {**totals, **(extra_totals or {})},
        "refunds_total": totals["refund_cents"],
    }


def grouped_revenue(
    conn: records.Connection,
    sql: str,
    fields: tuple[str, ...],
    window: RevenueWindow,
    *,
    derive: Derive | None = None,
    extra: ExtraTotals | None = None,
    totals_derive: TotalsDerive | None = None,
) -> dict[str, object]:
    """Run one grouped revenue query and build its payload.

    The literal SQL states its joins and money columns with the
    window bound twice at each end; grouping, per-entry derived
    figures, and extra totals stay declared at the call site.
    """
    rows = conn.execute(sql, (window.start, window.start, window.end, window.end)).fetchall()
    entries, totals = grouped_entries(rows, fields)
    if derive is not None:
        for entry in entries:
            derive(entry)
    if totals_derive is not None:
        totals_derive(entries, totals)
    return revenue_payload(entries, window, totals, extra(totals) if extra else None)


def booking_revenue(
    conn: records.Connection,
    select_sql: str,
    group_sql: str,
    money_fields: tuple[str, ...],
    window: RevenueWindow,
    *,
    derive: Derive | None = None,
    extra: ExtraTotals | None = None,
) -> dict[str, object]:
    """Grouped booking revenue over the starts_at window."""
    sql = (
        select_sql
        + "WHERE (? IS NULL OR date(b.starts_at) >= ?) "
        + "AND (? IS NULL OR date(b.starts_at) <= ?) "
        + f"GROUP BY {group_sql} ORDER BY grp"
    )
    return grouped_revenue(
        conn,
        sql,
        ("bookings", "guests", *money_fields),
        window,
        derive=derive,
        extra=extra,
    )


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
