"""Member hours equity: who carries the roster, and how lopsided.

Certification and fill-rate reports stay in
``ops_people_reports``; this module measures assigned shift
minutes per active member over a window, zeros included, so a
bench that is really one person is visible before they burn out.
"""

from __future__ import annotations

import sqlite3

from ridgeward import ops_analytics_common as oc

_SHIFT_MINUTES = (
    "(CAST(strftime('%s', s.ends_at) AS INTEGER) "
    "- CAST(strftime('%s', s.starts_at) AS INTEGER)) / 60"
)


def member_hours_equity(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Assigned shift minutes per active member, and how lopsided they are.

    Confirmed and completed assignments count. Every active member
    is listed, including zeros, so the bench is visible; the
    max-to-min ratio covers members who worked at all.
    ``attention`` fires when one member carries over forty percent
    of all minutes or the ratio reaches three to one.
    """
    start, end, bounds = oc.window_bounds(from_on, to_on)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.role, "
        f"(SELECT COALESCE(SUM({_SHIFT_MINUTES}), 0) FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id WHERE a.member_id = m.id "
        "AND a.status IN ('confirmed', 'completed') AND s.status != 'cancelled' "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?)) AS minutes, "
        "(SELECT COUNT(*) FROM assignments a JOIN shifts s ON s.id = a.shift_id "
        "WHERE a.member_id = m.id AND a.status IN ('confirmed', 'completed') "
        "AND s.status != 'cancelled' "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?)) AS shifts "
        "FROM members m WHERE m.status = 'active' ORDER BY m.code",
        bounds + bounds,
    ).fetchall()
    total = sum(int(row["minutes"]) for row in rows)
    members: list[dict[str, object]] = []
    for row in rows:
        minutes = int(row["minutes"])
        members.append(
            {
                "member_code": str(row["member_code"]),
                "role": str(row["role"]),
                "shifts": int(row["shifts"]),
                "minutes": minutes,
                "share_pct_x100": oc.pct_x100(minutes, total),
            }
        )
    worked = [int(str(m["minutes"])) for m in members if int(str(m["minutes"])) > 0]
    ratio = oc.scaled_x100(max(worked), min(worked)) if worked else None
    top_share = max(
        (int(str(m["share_pct_x100"])) for m in members if m["share_pct_x100"] is not None),
        default=None,
    )
    attention = (
        1
        if (top_share is not None and top_share > 4000) or (ratio is not None and ratio >= 300)
        else 0
    )
    return oc.windowed(
        start, end, attention, total_minutes=total, members=members, max_min_ratio_x100=ratio
    )
