"""Visitor-services dashboard counts, stated as data.

An open event is taking entries (a full one is not), unclaimed
lost property is still stored with no claim standing, an open
complaint is unclosed, and an overdue SLA is any unclosed
feedback past its response or resolution deadline, as the guest
SLA report reads. A full lot holds as many vehicles inside as
its capacity (the occupancy report's rule, whatever the lot
status), low stock is an active product at or below its reorder
point, an overdue order is unreceived past its expected date,
and tour counts read departures starting today with their live
unsigned bookings, as the tour summary does. Enrolled and
present children are today's sessions as the kids summary counts
them, an open kids room without a lead has no present lead carer
today, spa bookings today are the live (booked or confirmed)
bookings starting today, an open pool without a check lacks an
in-range latest water check today, and fleet service overdue is
an active schedule at or past its meter interval, as service-due
reads it. Every value still arrives as a bound parameter.
"""

from __future__ import annotations

# Open-work counts the dashboard and the metrics gauges share, stated
# once so the two surfaces can never drift: kids incidents today the
# parents have not been told about, open pools whose latest water
# check today is missing or out of range (the spa summary rule),
# open fleet work orders, and active service schedules at or past
# their meter interval (the service-due overdue rule).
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

VISITOR_COUNTS: tuple[str, ...] = (
    "(SELECT COUNT(*) FROM events WHERE status = 'open') AS events_open",
    "(SELECT COUNT(*) FROM events WHERE status = 'running') AS events_running",
    "(SELECT COUNT(*) FROM dining_venues WHERE status = 'open') AS venues_open",
    "(SELECT COUNT(*) FROM dining_tabs WHERE status = 'open') AS tabs_open",
    ("(SELECT COUNT(*) FROM guest_lost_items WHERE status = 'stored')   AS lost_items_unclaimed"),
    (
        "(SELECT COUNT(*) FROM guest_feedback WHERE kind = 'complaint' "
        "  AND status != 'closed') AS complaints_open"
    ),
    (
        "(SELECT COUNT(*) FROM guest_feedback WHERE status != 'closed' "
        "  AND ((responded_at IS NULL AND response_due_at < :moment) "
        "  OR resolution_due_at < :moment)) AS sla_overdue"
    ),
    "(SELECT COUNT(*) FROM parking_lots WHERE status = 'open') AS lots_open",
    (
        "(SELECT COUNT(*) FROM parking_lots l WHERE (SELECT COUNT(*) "
        "  FROM parking_entries e WHERE e.lot_id = l.id AND e.status = 'inside') "
        "  >= l.capacity) AS lots_full"
    ),
    ("(SELECT COUNT(*) FROM parking_entries WHERE status = 'inside')   AS vehicles_inside"),
    ("(SELECT COUNT(*) FROM parking_incidents WHERE status = 'open')   AS parking_incidents_open"),
    "(SELECT COUNT(*) FROM retail_shops WHERE status = 'open') AS shops_open",
    (
        "(SELECT COUNT(*) FROM retail_products WHERE status = 'active' "
        "  AND stock_units <= reorder_point) AS low_stock_products"
    ),
    ("(SELECT COUNT(*) FROM retail_sales WHERE status = 'open')   AS retail_sales_open"),
    (
        "(SELECT COUNT(*) FROM retail_purchase_orders WHERE status != 'received' "
        "  AND expected_on IS NOT NULL AND expected_on < :today) "
        "  AS retail_orders_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM tour_departures WHERE date(starts_at) = :today) "
        "  AS tour_departures_today"
    ),
    (
        "(SELECT COUNT(*) FROM tour_departures WHERE date(starts_at) = :today "
        "  AND status = 'weather_hold') AS tour_weather_holds_today"
    ),
    (
        "(SELECT COUNT(*) FROM tour_bookings b JOIN tour_departures d "
        "  ON d.id = b.departure_id WHERE date(d.starts_at) = :today "
        "  AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0) "
        "  AS tour_unsigned_bookings_today"
    ),
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'open') AS kids_rooms_open",
    (
        "(SELECT COUNT(*) FROM kids_enrolments WHERE session_date = :today "
        "  AND status = 'enrolled') AS kids_enrolled_today"
    ),
    (
        "(SELECT COUNT(*) FROM kids_attendance a JOIN kids_enrolments e "
        "  ON e.id = a.enrolment_id WHERE e.session_date = :today "
        "  AND a.status = 'present') AS kids_present_today"
    ),
    (
        "(SELECT COUNT(*) FROM kids_rooms r WHERE r.status = 'open' AND NOT EXISTS "
        "  (SELECT 1 FROM kids_carers c WHERE c.room_id = r.id "
        "  AND c.duty_date = :today AND c.status = 'present' AND c.role = 'lead')) "
        "  AS kids_open_rooms_without_lead"
    ),
    f"{KIDS_UNNOTIFIED_TODAY_SQL}",
    "(SELECT COUNT(*) FROM spa_rooms WHERE status = 'open') AS spa_rooms_open",
    (
        "(SELECT COUNT(*) FROM spa_rooms WHERE kind = 'pool' "
        "  AND status = 'open') AS spa_pools_open"
    ),
    f"{SPA_POOLS_WITHOUT_CHECK_SQL}",
    (
        "(SELECT COUNT(*) FROM spa_bookings WHERE date(starts_at) = :today "
        "  AND status IN ('booked', 'confirmed')) AS spa_bookings_today"
    ),
    (
        "(SELECT COUNT(*) FROM spa_water_checks WHERE date(checked_at) = :today "
        "  AND in_range = 0) AS spa_water_out_of_range_today"
    ),
    ("(SELECT COUNT(*) FROM vehicles WHERE status = 'in_service')   AS vehicles_in_service"),
    (
        "(SELECT COUNT(*) FROM vehicles WHERE status = 'out_of_service') "
        "  AS vehicles_out_of_service"
    ),
    f"{FLEET_WORK_OPEN_SQL}",
    (
        "(SELECT COUNT(*) FROM fleet_work_orders WHERE status = 'open' "
        "  AND priority = 'critical') AS fleet_work_orders_critical_open"
    ),
    f"{FLEET_SERVICE_OVERDUE_SQL}",
    ("(SELECT COUNT(*) FROM fleet_inspections WHERE status = 'open')   AS fleet_inspections_open"),
)
