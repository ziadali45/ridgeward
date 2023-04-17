"""Operational reports, aggregated in SQL rather than in Python loops."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import timeutil, validation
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


# Open-work counts the dashboard and the metrics gauges share, stated
# once so the two surfaces can never drift: kids incidents today the
# parents have not been told about, open pools whose latest water
# check today is missing or out of range (the spa summary rule),
# open fleet work orders, and active service schedules at or past
# their meter interval (the service-due overdue rule). Every value
# still arrives as a bound parameter.
KIDS_UNNOTIFIED_TODAY_SQL = (
    "(SELECT COUNT(*) FROM kids_incidents WHERE date(occurred_at) = :today "
    "AND parent_notified = 0) AS kids_unnotified_incidents_today"
)
SPA_POOLS_WITHOUT_CHECK_SQL = (
    "(SELECT COUNT(*) FROM spa_rooms r WHERE r.kind = 'pool' "
    "AND r.status = 'open' AND NOT EXISTS (SELECT 1 FROM spa_water_checks w "
    "WHERE w.room_id = r.id AND date(w.checked_at) = :today AND w.in_range = 1 "
    "AND w.id = (SELECT w2.id FROM spa_water_checks w2 WHERE w2.room_id = r.id "
    "AND date(w2.checked_at) = :today ORDER BY w2.checked_at DESC, w2.id DESC "
    "LIMIT 1))) AS spa_pools_open_without_check"
)
FLEET_WORK_OPEN_SQL = (
    "(SELECT COUNT(*) FROM fleet_work_orders WHERE status = 'open') AS fleet_work_orders_open"
)
FLEET_SERVICE_OVERDUE_SQL = (
    "(SELECT COUNT(*) FROM fleet_service_schedules s "
    "JOIN vehicles v ON v.id = s.vehicle_id WHERE s.status = 'active' "
    "AND ((s.interval_hours IS NOT NULL "
    "AND v.engine_hours >= s.last_hours + s.interval_hours) "
    "OR (s.interval_km IS NOT NULL "
    "AND v.odometer_km >= s.last_km + s.interval_km))) "
    "AS fleet_service_overdue"
)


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
    Round-12 counts read the lodge, banquet, and loyalty
    registers the same way: arrivals are confirmed reservations
    checking in today, housekeeping overdue is a live task due
    before today, banquet bookings today are live bookings
    starting today, milestones overdue sit on live bookings, and
    loyalty points are posted, unexpired lots net of completed
    redemptions, expiring soon inside the 30-day warning window.
    """
    today = timeutil.format_date(timeutil.today_utc())
    moment = timeutil.now_stamp()
    # Shared fragments keep the three forecast counts and the two
    # latest-draft counts reading from one definition each; every
    # value still arrives as a bound parameter.
    live_bulletin = (
        "EXISTS (SELECT 1 FROM forecast_bulletins b WHERE b.region_id = r.id "
        "AND b.status = 'published' AND b.valid_from <= :moment AND b.valid_until > :moment)"
    )
    danger_bulletin = (
        "EXISTS (SELECT 1 FROM forecast_bulletins b "
        "JOIN forecast_ratings fr ON fr.bulletin_id = b.id "
        "WHERE b.region_id = r.id AND b.status = 'published' "
        "AND b.valid_from <= :moment AND b.valid_until > :moment AND fr.level >= 3)"
    )
    active_regions = "(SELECT COUNT(*) FROM forecast_regions r WHERE r.status = 'active' AND "
    latest_draft = (
        "(SELECT id FROM schedule_plans WHERE status = 'draft' "
        "ORDER BY created_at DESC, id DESC LIMIT 1)"
    )
    draft_seats = "(SELECT COUNT(*) FROM plan_assignments a WHERE a.status = 'unfilled' "
    row = conn.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM members WHERE status = 'active') AS active_members, "
        "(SELECT COUNT(*) FROM zones WHERE status = 'open') AS open_zones, "
        "(SELECT COUNT(*) FROM zones WHERE status = 'closed') AS closed_zones, "
        "(SELECT COUNT(*) FROM incidents WHERE status IN "
        "  ('reported','dispatched','on_scene','transporting')) AS open_incidents, "
        "(SELECT COUNT(*) FROM equipment WHERE status = 'out_of_service') "
        "  AS equipment_out_of_service, "
        "(SELECT COUNT(*) FROM equipment WHERE status != 'retired' "
        "  AND next_due_on < :today) AS equipment_overdue, "
        "(SELECT COUNT(*) FROM certifications c JOIN members m ON m.id = c.member_id "
        "  WHERE m.status = 'active' AND c.expires_on < :today) AS expired_certifications, "
        "(SELECT COUNT(*) FROM dispatch_assignments WHERE status IN "
        "  ('assigned','en_route','on_scene','returning')) AS open_dispatches, "
        "(SELECT COUNT(*) FROM patients WHERE status = 'under_care') "
        "  AS patients_under_care, "
        "(SELECT COUNT(*) FROM material_stock "
        "  WHERE quantity_on_hand <= low_threshold) AS low_stock_items, "
        "(SELECT COUNT(*) FROM evacuation_events WHERE status = 'in_progress') "
        "  AS evacuations_in_progress, "
        "(SELECT COUNT(*) FROM search_operations WHERE status = 'active') "
        "  AS active_searches, "
        "(SELECT COUNT(*) FROM weather_alerts WHERE status != 'resolved') "
        "  AS open_weather_alerts, "
        "(SELECT COUNT(*) FROM grooming_runs WHERE status = 'in_progress') "
        "  AS grooming_in_progress, "
        "(SELECT COUNT(*) FROM maintenance_records WHERE status = 'scheduled' "
        "  AND due_on IS NOT NULL AND due_on < :today) AS maintenance_overdue, "
        "(SELECT COUNT(*) FROM signs WHERE status != 'removed' "
        "  AND next_due_on IS NOT NULL AND next_due_on < :today) AS signs_overdue_inspection, "
        "(SELECT COUNT(*) FROM volunteers WHERE status = 'active') AS active_volunteers, "
        "(SELECT COUNT(*) FROM invoices WHERE status IN ('issued', 'partially_paid') "
        "  AND due_on IS NOT NULL AND due_on < :today) AS invoices_overdue, "
        "(SELECT COUNT(*) FROM command_posts WHERE status = 'active') "
        "  AS active_command_posts, "
        "(SELECT COUNT(*) FROM resource_orders "
        "  WHERE status IN ('requested', 'approved', 'ordered')) AS open_resource_orders, "
        "(SELECT COUNT(*) FROM flight_requests "
        "  WHERE status IN ('requested', 'approved', 'launched')) AS open_flight_requests, "
        "(SELECT COUNT(*) FROM backcountry_permits "
        "  WHERE status IN ('active', 'overdue') "
        "  AND expected_return_at < datetime('now')) AS overdue_parties, "
        f"{active_regions}{live_bulletin}) AS forecast_current_regions, "
        f"{active_regions}{danger_bulletin}) AS forecast_danger_regions, "
        f"{active_regions}NOT {live_bulletin}) AS forecast_stale_regions, "
        f"{draft_seats}AND a.plan_id = {latest_draft}) "
        "  AS schedule_latest_draft_unfilled_seats, "
        f"{draft_seats}AND a.priority IN ('high', 'critical') "
        f"AND a.plan_id = {latest_draft}) AS schedule_latest_draft_blocking_unfilled, "
        "(SELECT COUNT(*) FROM assets WHERE status = 'quarantined') AS assets_quarantined, "
        "(SELECT COUNT(*) FROM recall_notices WHERE status = 'open') AS recalls_open, "
        "(SELECT COUNT(*) FROM purchase_orders "
        "  WHERE status IN ('sent', 'partially_received') "
        "  AND expected_on IS NOT NULL AND expected_on < :today) AS purchase_orders_overdue, "
        "(SELECT COUNT(*) FROM boundary_segments WHERE status = 'needs_repair') "
        "  AS segments_needs_repair, "
        "(SELECT COUNT(*) FROM boundary_segments "
        "  WHERE status != 'closed' AND next_due_on < :today) AS segment_checks_overdue, "
        "(SELECT COUNT(*) FROM boundary_repairs "
        "  WHERE status IN ('open', 'in_progress') AND due_on < :today) "
        "  AS boundary_repairs_overdue, "
        "(SELECT COUNT(*) FROM terrain_features WHERE status = 'closed') "
        "  AS features_closed, "
        "(SELECT COUNT(*) FROM terrain_features WHERE status = 'maintenance') "
        "  AS features_maintenance, "
        "(SELECT COUNT(*) FROM debriefs WHERE status = 'scheduled' "
        "  AND scheduled_at < :moment) AS debriefs_overdue, "
        "(SELECT COUNT(*) FROM debrief_actions "
        "  WHERE status IN ('open', 'in_progress') AND due_on < :today) "
        "  AS debrief_actions_overdue, "
        "(SELECT COUNT(*) FROM stand_downs WHERE status = 'active' "
        "  AND starts_on <= :today AND ends_on >= :today) AS standdowns_active, "
        "(SELECT COUNT(*) FROM wellness_checkins c WHERE c.on_date = :today "
        "  AND (c.fatigue >= 4 OR c.sleep_minutes < 360 OR c.illness = 1)) "
        "  AS wellness_flags_today, "
        "(SELECT COUNT(*) FROM error_events WHERE at >= date(:today, '-7 days')) "
        "  AS error_events_7d, "
        "(SELECT COUNT(*) FROM snow_guns WHERE status = 'running') AS snow_guns_running, "
        "(SELECT COUNT(*) FROM snow_guns WHERE status = 'maintenance') "
        "  AS snow_guns_maintenance, "
        "(SELECT COUNT(*) FROM snow_sources "
        "  WHERE level_litres * 100 <= capacity_litres * low_level_pct) "
        "  AS snow_sources_low, "
        "(SELECT COUNT(*) FROM snow_service_tasks "
        "  WHERE status IN ('open', 'in_progress') AND due_on < :today) "
        "  AS snow_service_overdue, "
        "(SELECT COUNT(*) FROM facilities WHERE status = 'restricted') "
        "  AS facilities_restricted, "
        "(SELECT COUNT(*) FROM facilities WHERE status = 'closed') AS facilities_closed, "
        "(SELECT COUNT(*) FROM work_orders "
        "  WHERE status IN ('open', 'in_progress', 'blocked') AND due_on < :today) "
        "  AS work_orders_overdue, "
        "(SELECT COUNT(*) FROM contractors WHERE status = 'active' "
        "  AND insurance_expires_on < :today) AS contractors_insurance_expired, "
        "(SELECT COUNT(*) FROM k9_dogs WHERE status = 'operational') AS dogs_operational, "
        "(SELECT COUNT(*) FROM k9_deployments WHERE returned_at IS NULL) "
        "  AS k9_deployments_open, "
        "(SELECT COUNT(*) FROM lifts WHERE status = 'operating') AS lifts_operating, "
        "(SELECT COUNT(*) FROM lifts WHERE status = 'maintenance') "
        "  AS lifts_maintenance, "
        "(SELECT COUNT(*) FROM lifts WHERE status = 'closed') AS lifts_closed, "
        "(SELECT COUNT(*) FROM lift_defects WHERE severity = 'critical' "
        "  AND status IN ('open', 'in_progress')) AS lift_defects_critical_open, "
        "(SELECT COUNT(*) FROM school_instructors i JOIN members m ON m.id = i.member_id "
        "  WHERE i.status = 'active' AND m.status = 'active') AS instructors_active, "
        "(SELECT COUNT(*) FROM lesson_bookings WHERE date(starts_at) = :today "
        "  AND status != 'cancelled') AS bookings_today, "
        "(SELECT COUNT(*) FROM rentals WHERE status = 'out' AND due_at < :moment) "
        "  AS rentals_overdue, "
        "(SELECT COUNT(*) FROM ticket_passes WHERE status = 'active' "
        "  AND valid_from <= :today AND valid_until >= :today) AS passes_active, "
        "(SELECT COUNT(*) FROM ticket_scans WHERE result = 'refused' "
        "  AND date(scanned_at) = :today) AS scans_refused_today, "
        "(SELECT COUNT(*) FROM events WHERE status = 'open') AS events_open, "
        "(SELECT COUNT(*) FROM events WHERE status = 'running') AS events_running, "
        "(SELECT COUNT(*) FROM dining_venues WHERE status = 'open') AS venues_open, "
        "(SELECT COUNT(*) FROM dining_tabs WHERE status = 'open') AS tabs_open, "
        "(SELECT COUNT(*) FROM guest_lost_items WHERE status = 'stored') "
        "  AS lost_items_unclaimed, "
        "(SELECT COUNT(*) FROM guest_feedback WHERE kind = 'complaint' "
        "  AND status != 'closed') AS complaints_open, "
        "(SELECT COUNT(*) FROM guest_feedback WHERE status != 'closed' "
        "  AND ((responded_at IS NULL AND response_due_at < :moment) "
        "  OR resolution_due_at < :moment)) AS sla_overdue, "
        "(SELECT COUNT(*) FROM parking_lots WHERE status = 'open') AS lots_open, "
        "(SELECT COUNT(*) FROM parking_lots l WHERE (SELECT COUNT(*) "
        "  FROM parking_entries e WHERE e.lot_id = l.id AND e.status = 'inside') "
        "  >= l.capacity) AS lots_full, "
        "(SELECT COUNT(*) FROM parking_entries WHERE status = 'inside') "
        "  AS vehicles_inside, "
        "(SELECT COUNT(*) FROM parking_incidents WHERE status = 'open') "
        "  AS parking_incidents_open, "
        "(SELECT COUNT(*) FROM retail_shops WHERE status = 'open') AS shops_open, "
        "(SELECT COUNT(*) FROM retail_products WHERE status = 'active' "
        "  AND stock_units <= reorder_point) AS low_stock_products, "
        "(SELECT COUNT(*) FROM retail_sales WHERE status = 'open') "
        "  AS retail_sales_open, "
        "(SELECT COUNT(*) FROM retail_purchase_orders WHERE status != 'received' "
        "  AND expected_on IS NOT NULL AND expected_on < :today) "
        "  AS retail_orders_overdue, "
        "(SELECT COUNT(*) FROM tour_departures WHERE date(starts_at) = :today) "
        "  AS tour_departures_today, "
        "(SELECT COUNT(*) FROM tour_departures WHERE date(starts_at) = :today "
        "  AND status = 'weather_hold') AS tour_weather_holds_today, "
        "(SELECT COUNT(*) FROM tour_bookings b JOIN tour_departures d "
        "  ON d.id = b.departure_id WHERE date(d.starts_at) = :today "
        "  AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0) "
        "  AS tour_unsigned_bookings_today, "
        "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'open') AS kids_rooms_open, "
        "(SELECT COUNT(*) FROM kids_enrolments WHERE session_date = :today "
        "  AND status = 'enrolled') AS kids_enrolled_today, "
        "(SELECT COUNT(*) FROM kids_attendance a JOIN kids_enrolments e "
        "  ON e.id = a.enrolment_id WHERE e.session_date = :today "
        "  AND a.status = 'present') AS kids_present_today, "
        "(SELECT COUNT(*) FROM kids_rooms r WHERE r.status = 'open' AND NOT EXISTS "
        "  (SELECT 1 FROM kids_carers c WHERE c.room_id = r.id "
        "  AND c.duty_date = :today AND c.status = 'present' AND c.role = 'lead')) "
        "  AS kids_open_rooms_without_lead, "
        f"{KIDS_UNNOTIFIED_TODAY_SQL}, "
        "(SELECT COUNT(*) FROM spa_rooms WHERE status = 'open') AS spa_rooms_open, "
        "(SELECT COUNT(*) FROM spa_rooms WHERE kind = 'pool' "
        "  AND status = 'open') AS spa_pools_open, "
        f"{SPA_POOLS_WITHOUT_CHECK_SQL}, "
        "(SELECT COUNT(*) FROM spa_bookings WHERE date(starts_at) = :today "
        "  AND status IN ('booked', 'confirmed')) AS spa_bookings_today, "
        "(SELECT COUNT(*) FROM spa_water_checks WHERE date(checked_at) = :today "
        "  AND in_range = 0) AS spa_water_out_of_range_today, "
        "(SELECT COUNT(*) FROM vehicles WHERE status = 'in_service') "
        "  AS vehicles_in_service, "
        "(SELECT COUNT(*) FROM vehicles WHERE status = 'out_of_service') "
        "  AS vehicles_out_of_service, "
        f"{FLEET_WORK_OPEN_SQL}, "
        "(SELECT COUNT(*) FROM fleet_work_orders WHERE status = 'open' "
        "  AND priority = 'critical') AS fleet_work_orders_critical_open, "
        f"{FLEET_SERVICE_OVERDUE_SQL}, "
        "(SELECT COUNT(*) FROM fleet_inspections WHERE status = 'open') "
        "  AS fleet_inspections_open, "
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
        {"today": today, "moment": moment},
    ).fetchone()
    return dict(row)
