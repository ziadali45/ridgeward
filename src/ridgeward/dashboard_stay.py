"""Stay dashboard counts: lodge, banquet, and loyalty, as data.

Confirmed arrivals today, live housekeeping and milestones
overdue, live bookings today, and loyalty points posted and
unexpired net of completed redemptions. Every value still
arrives as a bound parameter.
"""

from __future__ import annotations

# Open-work counts the dashboard and the metrics gauges share, stated
# once so the two surfaces can never drift.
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

STAY_COUNTS: tuple[str, ...] = (
    ("(SELECT COUNT(*) FROM lodge_properties WHERE status = 'open')   AS lodge_properties_open"),
    "(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'ready') AS lodge_rooms_ready",
    ("(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'occupied')   AS lodge_rooms_occupied"),
    (
        "(SELECT COUNT(*) FROM lodge_reservations WHERE check_in_on = :today "
        "  AND status = 'confirmed') AS lodge_arrivals_today"
    ),
    f"{LODGE_HOUSEKEEPING_OVERDUE_SQL}",
    (
        "(SELECT COUNT(*) FROM lodge_rooms "
        "  WHERE status IN ('maintenance', 'out_of_service')) "
        "  AS lodge_rooms_out_of_service"
    ),
    ("(SELECT COUNT(*) FROM banquet_spaces WHERE status = 'open')   AS banquet_spaces_open"),
    (
        "(SELECT COUNT(*) FROM banquet_bookings WHERE date(starts_at) = :today "
        "  AND status IN ('enquiry', 'confirmed')) AS banquet_bookings_today"
    ),
    (
        "(SELECT COUNT(*) FROM banquet_bookings WHERE status = 'enquiry' "
        "  AND coordinator_id IS NULL) AS banquet_enquiries_without_coordinator"
    ),
    f"{BANQUET_MILESTONES_OVERDUE_SQL}",
    (
        "(SELECT COUNT(*) FROM banquet_spaces WHERE status = 'maintenance') "
        "  AS banquet_spaces_maintenance"
    ),
    ("(SELECT COUNT(*) FROM loyalty_members WHERE status = 'active')   AS loyalty_members_active"),
    (
        "(SELECT COUNT(*) FROM loyalty_campaigns WHERE status = 'active' "
        "  AND starts_on <= :today AND ends_on >= :today) AS loyalty_campaigns_live"
    ),
    (
        f"(SELECT COALESCE(SUM({_LOYALTY_REMAINING_SQL}), 0) FROM loyalty_earns e "
        "  WHERE e.status = 'posted' AND e.earned_on <= :today "
        "  AND e.expires_on >= :today) AS loyalty_points_outstanding"
    ),
    f"{LOYALTY_POINTS_EXPIRING_SOON_SQL}",
    f"{LOYALTY_SUSPENDED_BALANCE_SQL}",
)
