"""Roster payroll: pay rates and exact payroll summaries.

Split from roster: availability blocks stay there, feeding
shift assignment; payroll is exact integer arithmetic in
USD cents, with weekly overtime at time-and-a-half.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation
from ridgeward.store import Store

OVERTIME_WEEKLY_MINUTES = 40 * 60


def set_pay_rate(
    store: Store, actor: str, *, member_code: str, hourly_rate_cents: int, effective_from: str
) -> dict[str, object]:
    clean_rate = validation.require_int(
        hourly_rate_cents, "hourly_rate_cents", minimum=1, maximum=1000000
    )
    effective = timeutil.parse_date(effective_from, "effective_from")
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        store.execute_audited(
            actor,
            "pay_rate",
            "member",
            records.record_id(member),
            "INSERT INTO pay_rates(member_id, hourly_rate_cents, effective_from, "
            "created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(member_id, effective_from) DO UPDATE SET "
            "hourly_rate_cents = excluded.hourly_rate_cents",
            (
                records.record_id(member),
                clean_rate,
                timeutil.format_date(effective),
                timeutil.now_stamp(),
            ),
            {"member": member["code"], "hourly_rate_cents": clean_rate},
        )
    return {
        "member_code": member["code"],
        "hourly_rate_cents": clean_rate,
        "effective_from": timeutil.format_date(effective),
    }


def list_pay_rates(
    conn: records.Connection, *, member_code: str | None = None
) -> list[dict[str, object]]:
    member_pk = records.record_id(members.get_member(conn, member_code)) if member_code else None
    rows = conn.execute(
        "SELECT p.*, m.code AS member_code FROM pay_rates p "
        "JOIN members m ON m.id = p.member_id "
        "WHERE (? IS NULL OR p.member_id = ?) ORDER BY m.code, p.effective_from",
        (member_pk, member_pk),
    ).fetchall()
    fields = ("id", "member_code", "hourly_rate_cents", "effective_from")
    return [records.row_dict(row, fields) for row in rows]


def payroll_summary(
    conn: records.Connection, *, from_at: str, to_at: str
) -> list[dict[str, object]]:
    """Gross pay per member for rostered shifts starting in the window.

    Minutes are aggregated per member per ISO week in SQL; the overtime
    split and cent arithmetic happen here with integers only. The rate
    is the latest one effective on or before the window start; members
    without a rate are reported with null pay, never silently zero.
    """
    start, end = timeutil.shift_window(from_at, to_at)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, "
        "strftime('%Y-%W', s.starts_at) AS week, "
        "SUM(CAST(ROUND((julianday(s.ends_at) - julianday(s.starts_at)) * 24 * 60) AS INTEGER)) "
        "  AS minutes, "
        "(SELECT p.hourly_rate_cents FROM pay_rates p WHERE p.member_id = m.id "
        " AND p.effective_from <= date(?) ORDER BY p.effective_from DESC LIMIT 1) "
        "  AS hourly_rate_cents "
        "FROM assignments a JOIN shifts s ON s.id = a.shift_id "
        "JOIN members m ON m.id = a.member_id "
        "WHERE a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND s.starts_at >= ? AND s.starts_at < ? "
        "GROUP BY m.id, week ORDER BY m.code, week",
        (
            timeutil.format_datetime(start),
            timeutil.format_datetime(start),
            timeutil.format_datetime(end),
        ),
    ).fetchall()
    by_member: dict[str, dict[str, object]] = {}
    for row in rows:
        entry = by_member.setdefault(
            str(row["member_code"]),
            {
                "member_code": row["member_code"],
                "member_name": row["member_name"],
                "hourly_rate_cents": row["hourly_rate_cents"],
                "total_minutes": 0,
                "regular_minutes": 0,
                "overtime_minutes": 0,
                "gross_cents": None,
            },
        )
        minutes = int(row["minutes"])
        regular = min(minutes, OVERTIME_WEEKLY_MINUTES)
        entry["total_minutes"] = int(str(entry["total_minutes"])) + minutes
        entry["regular_minutes"] = int(str(entry["regular_minutes"])) + regular
        entry["overtime_minutes"] = int(str(entry["overtime_minutes"])) + (minutes - regular)
    for entry in by_member.values():
        rate = entry["hourly_rate_cents"]
        if rate is not None:
            regular = int(str(entry["regular_minutes"]))
            overtime = int(str(entry["overtime_minutes"]))
            # (regular*rate + overtime*rate*1.5) / 60, exact integer math.
            entry["gross_cents"] = (
                2 * regular * int(str(rate)) + 3 * overtime * int(str(rate))
            ) // 120
    return [by_member[code] for code in sorted(by_member)]
