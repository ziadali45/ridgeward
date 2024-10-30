"""Grouped revenue engine shared by the guest-facing reports.

Split from ``dining_reports_common``: one RevenueWindow
question, grouped entries with exact totals, and the payload
envelope banquet, kids, lodge, spa, and tour revenue all
return. Day summaries and per-guest derivations stay with
the dining report commons.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ridgeward import records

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
