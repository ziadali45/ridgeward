"""Operational reports, aggregated in SQL rather than in Python loops."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import timeutil, validation
from ridgeward.dashboard_mountain import MOUNTAIN_COUNTS
from ridgeward.dashboard_patrol import PATROL_COUNTS
from ridgeward.dashboard_visitor import VISITOR_COUNTS
from ridgeward.errors import ValidationError


def coverage_gaps(conn: sqlite3.Connection, *, from_at: str, to_at: str) -> list[dict[str, object]]:
    """Shifts in the window whose active roster is below minimum staffing."""
    start = timeutil.parse_datetime(from_at, "from")
    end = timeutil.parse_datetime(to_at, "to")
    if end <= start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    rows = conn.execute(
        "SELECT s.code AS shift_code, z.code AS zone_code, s.starts_at, s.ends_at, "
        "s.min_staff, COUNT(a.id) AS assigned_count, "
        "s.min_staff - COUNT(a.id) AS shortfall "
        "FROM shifts s JOIN zones z ON z.id = s.zone_id "
        "LEFT JOIN assignments a ON a.shift_id = s.id "
        "  AND a.status IN ('assigned', 'confirmed') "
        "WHERE s.status IN ('planned', 'confirmed') "
        "AND s.starts_at >= ? AND s.starts_at < ? "
        "GROUP BY s.id HAVING COUNT(a.id) < s.min_staff "
        "ORDER BY s.starts_at, s.code",
        (timeutil.format_datetime(start), timeutil.format_datetime(end)),
    ).fetchall()
    return [dict(row) for row in rows]


def expiring_certifications(
    conn: sqlite3.Connection, *, within_days: int = 30, as_of: str | None = None
) -> list[dict[str, object]]:
    clean_days = validation.require_int(within_days, "within_days", minimum=0, maximum=3650)
    base = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    horizon = base + timedelta(days=clean_days)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, c.kind, c.expires_on, "
        "CAST(julianday(c.expires_on) - julianday(?) AS INTEGER) AS days_left "
        "FROM certifications c JOIN members m ON m.id = c.member_id "
        "WHERE m.status = 'active' AND c.expires_on >= ? AND c.expires_on <= ? "
        "ORDER BY c.expires_on, m.code, c.kind",
        (timeutil.format_date(base), timeutil.format_date(base), timeutil.format_date(horizon)),
    ).fetchall()
    return [dict(row) for row in rows]


def expired_certifications(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    base = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, c.kind, c.expires_on "
        "FROM certifications c JOIN members m ON m.id = c.member_id "
        "WHERE m.status = 'active' AND c.expires_on < ? "
        "AND NOT EXISTS (SELECT 1 FROM certifications newer "
        "  WHERE newer.member_id = c.member_id AND newer.kind = c.kind "
        "  AND newer.expires_on >= ?) "
        "ORDER BY c.expires_on, m.code, c.kind",
        (timeutil.format_date(base), timeutil.format_date(base)),
    ).fetchall()
    return [dict(row) for row in rows]


def incident_summary(
    conn: sqlite3.Connection, *, from_at: str | None = None, to_at: str | None = None
) -> dict[str, object]:
    start = timeutil.format_datetime(timeutil.parse_datetime(from_at, "from")) if from_at else None
    end = timeutil.format_datetime(timeutil.parse_datetime(to_at, "to")) if to_at else None
    if start and end and end <= start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    where = "WHERE (? IS NULL OR reported_at >= ?) AND (? IS NULL OR reported_at < ?)"
    params = (start, start, end, end)
    totals = conn.execute(
        f"SELECT COUNT(*) AS incidents, COALESCE(SUM(patient_count), 0) AS patients, "
        f"SUM(CASE WHEN status IN ('reported','dispatched','on_scene','transporting') "
        f"THEN 1 ELSE 0 END) AS open_incidents FROM incidents {where}",
        params,
    ).fetchone()
    by_severity = conn.execute(
        f"SELECT severity, COUNT(*) AS n FROM incidents {where} "
        "GROUP BY severity ORDER BY severity",
        params,
    ).fetchall()
    by_status = conn.execute(
        f"SELECT status, COUNT(*) AS n FROM incidents {where} GROUP BY status ORDER BY status",
        params,
    ).fetchall()
    by_zone = conn.execute(
        "SELECT COALESCE(z.code, '(no zone)') AS zone_code, COUNT(*) AS n "
        "FROM incidents i LEFT JOIN zones z ON z.id = i.zone_id "
        "WHERE (? IS NULL OR i.reported_at >= ?) AND (? IS NULL OR i.reported_at < ?) "
        "GROUP BY zone_code ORDER BY n DESC, zone_code",
        params,
    ).fetchall()
    response = conn.execute(
        "SELECT AVG((julianday(resolved_at) - julianday(reported_at)) * 24 * 60) "
        f"AS avg_resolution_minutes, COUNT(resolved_at) AS resolved_count "
        f"FROM incidents {where} AND resolved_at IS NOT NULL",
        params,
    ).fetchone()
    avg_minutes = response["avg_resolution_minutes"]
    return {
        "incidents": totals["incidents"],
        "patients": totals["patients"],
        "open_incidents": totals["open_incidents"] or 0,
        "by_severity": {row["severity"]: row["n"] for row in by_severity},
        "by_status": {row["status"]: row["n"] for row in by_status},
        "by_zone": {row["zone_code"]: row["n"] for row in by_zone},
        "resolved_count": response["resolved_count"],
        "avg_resolution_minutes": round(avg_minutes, 1) if avg_minutes is not None else None,
    }


def equipment_due(
    conn: sqlite3.Connection, *, within_days: int = 14, as_of: str | None = None
) -> list[dict[str, object]]:
    clean_days = validation.require_int(within_days, "within_days", minimum=0, maximum=3650)
    base = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    horizon = base + timedelta(days=clean_days)
    rows = conn.execute(
        "SELECT e.code, e.name, e.kind, e.status, z.code AS zone_code, e.next_due_on, "
        "CAST(julianday(e.next_due_on) - julianday(?) AS INTEGER) AS days_left "
        "FROM equipment e LEFT JOIN zones z ON z.id = e.zone_id "
        "WHERE e.status != 'retired' AND e.next_due_on IS NOT NULL "
        "AND e.next_due_on <= ? ORDER BY e.next_due_on, e.code",
        (timeutil.format_date(base), timeutil.format_date(horizon)),
    ).fetchall()
    return [dict(row) for row in rows]


def member_workload(
    conn: sqlite3.Connection, *, from_at: str, to_at: str
) -> list[dict[str, object]]:
    start = timeutil.parse_datetime(from_at, "from")
    end = timeutil.parse_datetime(to_at, "to")
    if end <= start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, COUNT(a.id) AS shifts, "
        "ROUND(SUM((julianday(s.ends_at) - julianday(s.starts_at)) * 24), 2) AS hours "
        "FROM assignments a JOIN shifts s ON s.id = a.shift_id "
        "JOIN members m ON m.id = a.member_id "
        "WHERE a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND s.starts_at >= ? AND s.starts_at < ? "
        "GROUP BY m.id ORDER BY hours DESC, m.code",
        (timeutil.format_datetime(start), timeutil.format_datetime(end)),
    ).fetchall()
    return [dict(row) for row in rows]


def zone_status_summary(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM zones GROUP BY status ORDER BY status"
    ).fetchall()
    return [dict(row) for row in rows]


LODGE_HOUSEKEEPING_OVERDUE_SQL = (
    "(SELECT COUNT(*) FROM lodge_housekeeping_tasks WHERE due_on < :today "
    "AND status IN ('pending', 'in_progress', 'cleaned')) "
    "AS lodge_housekeeping_overdue"
)
BANQUET_MILESTONES_OVERDUE_SQL = (
    "(SELECT COUNT(*) FROM banquet_milestones ms "
    "JOIN banquet_bookings b ON b.id = ms.booking_id "
    "WHERE ms.completed_at IS NULL AND ms.due_on < :today "
    "AND b.status IN ('enquiry', 'confirmed')) AS banquet_milestones_overdue"
)
# A loyalty lot's remaining points: posted points minus completed
# redemption allocations redeemed by today, the account-state rule.
_LOYALTY_REMAINING_SQL = (
    "e.points - COALESCE((SELECT SUM(a.points) "
    "FROM loyalty_redemption_allocations a "
    "JOIN loyalty_redemptions r ON r.id = a.redemption_id "
    "WHERE a.earn_id = e.id AND r.status = 'completed' "
    "AND r.redeemed_on <= :today), 0)"
)
LOYALTY_POINTS_EXPIRING_SOON_SQL = (
    f"(SELECT COALESCE(SUM({_LOYALTY_REMAINING_SQL}), 0) FROM loyalty_earns e "
    "WHERE e.status = 'posted' AND e.earned_on <= :today "
    "AND e.expires_on >= :today "
    "AND e.expires_on <= date(:today, '+30 days')) "
    "AS loyalty_points_expiring_soon"
)
LOYALTY_SUSPENDED_BALANCE_SQL = (
    f"(SELECT COALESCE(SUM({_LOYALTY_REMAINING_SQL}), 0) FROM loyalty_earns e "
    "JOIN loyalty_members m ON m.id = e.member_id "
    "WHERE e.status = 'posted' AND e.earned_on <= :today "
    "AND e.expires_on >= :today AND m.status = 'suspended') "
    "AS loyalty_suspended_balance_points"
)


def _count_group(
    conn: sqlite3.Connection, fragments: tuple[str, ...], params: dict[str, str]
) -> dict[str, object]:
    """Run one area's aliased count fragments as a single-row select."""
    row = conn.execute("SELECT " + ", ".join(fragments), params).fetchone()
    return dict(row)


def dashboard(conn: sqlite3.Connection) -> dict[str, object]:
    """One-screen operational snapshot for the morning briefing.

    Forecast counts cover active regions only: current means a live
    published bulletin, danger means that bulletin rates at least one
    band considerable (level 3) or worse, and stale means no live
    bulletin. Schedule counts read the most recently created draft
    plan, so an old discarded draft never masks the plan being built.
    Instructors count only while both the instructor and their member
    record are active (the teachable rule), bookings today exclude
    cancelled lessons, and passes count only inside their validity
    window, so a stale active pass never inflates the morning count.
    Round-09 counts read their registers exactly: an open event is
    taking entries (a full one is not), unclaimed lost property is
    still stored with no claim standing, an open complaint is
    unclosed, and an overdue SLA is any unclosed feedback past its
    response or resolution deadline, as the guest SLA report reads.
    Round-10 counts likewise: a full lot holds as many vehicles
    inside as its capacity (the occupancy report's rule, whatever
    the lot status), low stock is an active product at or below
    its reorder point, an overdue order is unreceived past its
    expected date, and tour counts read departures starting today
    with their live unsigned bookings, as the tour summary does.
    Round-11 counts read the kids, spa, and fleet registers the
    same way: enrolled and present children are today's sessions
    as the kids summary counts them, an open kids room without a
    lead has no present lead carer today, spa bookings today are
    the live (booked or confirmed) bookings starting today, an
    open pool without a check lacks an in-range latest water
    check today, and fleet service overdue is an active schedule
    at or past its meter interval, as service-due reads it.
    Round-12 counts read lodge, banquet, and loyalty the same
    way: confirmed arrivals today, live housekeeping and
    milestones overdue, live bookings today, and loyalty points
    posted and unexpired net of completed redemptions.
    """
    today = timeutil.format_date(timeutil.today_utc())
    moment = timeutil.now_stamp()
    params = {"today": today, "moment": moment}
    board = _count_group(conn, PATROL_COUNTS, params)
    board.update(_count_group(conn, MOUNTAIN_COUNTS, params))
    board.update(_count_group(conn, VISITOR_COUNTS, params))
    row = conn.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM lodge_properties WHERE status = 'open') "
        "  AS lodge_properties_open, "
        "(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'ready') AS lodge_rooms_ready, "
        "(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'occupied') "
        "  AS lodge_rooms_occupied, "
        "(SELECT COUNT(*) FROM lodge_reservations WHERE check_in_on = :today "
        "  AND status = 'confirmed') AS lodge_arrivals_today, "
        f"{LODGE_HOUSEKEEPING_OVERDUE_SQL}, "
        "(SELECT COUNT(*) FROM lodge_rooms "
        "  WHERE status IN ('maintenance', 'out_of_service')) "
        "  AS lodge_rooms_out_of_service, "
        "(SELECT COUNT(*) FROM banquet_spaces WHERE status = 'open') "
        "  AS banquet_spaces_open, "
        "(SELECT COUNT(*) FROM banquet_bookings WHERE date(starts_at) = :today "
        "  AND status IN ('enquiry', 'confirmed')) AS banquet_bookings_today, "
        "(SELECT COUNT(*) FROM banquet_bookings WHERE status = 'enquiry' "
        "  AND coordinator_id IS NULL) AS banquet_enquiries_without_coordinator, "
        f"{BANQUET_MILESTONES_OVERDUE_SQL}, "
        "(SELECT COUNT(*) FROM banquet_spaces WHERE status = 'maintenance') "
        "  AS banquet_spaces_maintenance, "
        "(SELECT COUNT(*) FROM loyalty_members WHERE status = 'active') "
        "  AS loyalty_members_active, "
        "(SELECT COUNT(*) FROM loyalty_campaigns WHERE status = 'active' "
        "  AND starts_on <= :today AND ends_on >= :today) AS loyalty_campaigns_live, "
        f"(SELECT COALESCE(SUM({_LOYALTY_REMAINING_SQL}), 0) FROM loyalty_earns e "
        "  WHERE e.status = 'posted' AND e.earned_on <= :today "
        "  AND e.expires_on >= :today) AS loyalty_points_outstanding, "
        f"{LOYALTY_POINTS_EXPIRING_SOON_SQL}, "
        f"{LOYALTY_SUSPENDED_BALANCE_SQL}",
        params,
    ).fetchone()
    board.update(dict(row))
    return board
