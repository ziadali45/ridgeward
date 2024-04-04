"""Dining waste report by venue and kind.

Split from ``dining_reports``: waste, spoilage, breakage, and
expiry over a window, answering negative when any waste lands
in it. Day summary and revenue stay in ``dining_reports``.
"""

from __future__ import annotations

from ridgeward import dining_venues, records
from ridgeward.dining_reports_common import dc, timeutil
from ridgeward.vocab_dining import WASTE_KINDS


def waste_report(
    conn: records.Connection,
    *,
    venue_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Waste, spoilage, breakage, and expiry by venue and kind."""
    venue_pk = records.record_id(dining_venues.get_venue(conn, venue_code)) if venue_code else None
    start_day, end_day = dc.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    rows = conn.execute(
        "SELECT v.code AS venue_code, mv.kind AS kind, COUNT(*) AS events, "
        "SUM(-mv.delta_units) AS units, SUM(mv.cost_cents) AS cost_cents "
        "FROM dining_stock_movements mv "
        "JOIN dining_ingredients g ON g.id = mv.ingredient_id "
        "JOIN dining_venues v ON v.id = g.venue_id "
        "WHERE mv.kind IN ('waste', 'spoilage', 'breakage', 'expired') "
        "AND (? IS NULL OR g.venue_id = ?) "
        "AND (? IS NULL OR date(mv.occurred_at) >= ?) "
        "AND (? IS NULL OR date(mv.occurred_at) <= ?) "
        "GROUP BY v.code, mv.kind ORDER BY v.code, mv.kind",
        (venue_pk, venue_pk, start, start, end, end),
    ).fetchall()
    report_rows = [
        {
            "venue_code": str(row["venue_code"]),
            "kind": str(row["kind"]),
            "events": int(row["events"]),
            "units": int(row["units"]),
            "cost_cents": int(row["cost_cents"]),
        }
        for row in rows
    ]
    by_kind = dict.fromkeys(WASTE_KINDS, 0)
    for report_row in report_rows:
        by_kind[str(report_row["kind"])] += dc.num(report_row, "cost_cents")
    return {
        "venue_code": venue_code.upper() if venue_code else None,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "events_total": sum(dc.num(row, "events") for row in report_rows),
        "units_total": sum(dc.num(row, "units") for row in report_rows),
        "waste_cents_total": sum(dc.num(row, "cost_cents") for row in report_rows),
        "waste_cents_by_kind": by_kind,
    }
