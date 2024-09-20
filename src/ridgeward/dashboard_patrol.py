"""Patrol-core dashboard counts, stated as data.

Each entry is one aliased count subquery; ``dashboard.dashboard``
executes the groups in order and merges them, so the morning
snapshot reads area by area instead of as one giant statement.
Every value still arrives as a bound parameter (``:today`` /
``:moment``); the fragments themselves are literals.
"""

from __future__ import annotations

PATROL_COUNTS: tuple[str, ...] = (
    "(SELECT COUNT(*) FROM members WHERE status = 'active') AS active_members",
    "(SELECT COUNT(*) FROM zones WHERE status = 'open') AS open_zones",
    "(SELECT COUNT(*) FROM zones WHERE status = 'closed') AS closed_zones",
    (
        "(SELECT COUNT(*) FROM incidents WHERE status IN "
        "  ('reported','dispatched','on_scene','transporting')) AS open_incidents"
    ),
    (
        "(SELECT COUNT(*) FROM equipment WHERE status = 'out_of_service') "
        "  AS equipment_out_of_service"
    ),
    (
        "(SELECT COUNT(*) FROM equipment WHERE status != 'retired' "
        "  AND next_due_on < :today) AS equipment_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM certifications c JOIN members m ON m.id = c.member_id "
        "  WHERE m.status = 'active' AND c.expires_on < :today) AS expired_certifications"
    ),
    (
        "(SELECT COUNT(*) FROM dispatch_assignments WHERE status IN "
        "  ('assigned','en_route','on_scene','returning')) AS open_dispatches"
    ),
    ("(SELECT COUNT(*) FROM patients WHERE status = 'under_care')   AS patients_under_care"),
    (
        "(SELECT COUNT(*) FROM material_stock "
        "  WHERE quantity_on_hand <= low_threshold) AS low_stock_items"
    ),
    (
        "(SELECT COUNT(*) FROM evacuation_events WHERE status = 'in_progress') "
        "  AS evacuations_in_progress"
    ),
    ("(SELECT COUNT(*) FROM search_operations WHERE status = 'active')   AS active_searches"),
    ("(SELECT COUNT(*) FROM weather_alerts WHERE status != 'resolved')   AS open_weather_alerts"),
    ("(SELECT COUNT(*) FROM grooming_runs WHERE status = 'in_progress')   AS grooming_in_progress"),
    (
        "(SELECT COUNT(*) FROM maintenance_records WHERE status = 'scheduled' "
        "  AND due_on IS NOT NULL AND due_on < :today) AS maintenance_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM signs WHERE status != 'removed' "
        "  AND next_due_on IS NOT NULL AND next_due_on < :today) AS signs_overdue_inspection"
    ),
    "(SELECT COUNT(*) FROM volunteers WHERE status = 'active') AS active_volunteers",
    (
        "(SELECT COUNT(*) FROM invoices WHERE status IN ('issued', 'partially_paid') "
        "  AND due_on IS NOT NULL AND due_on < :today) AS invoices_overdue"
    ),
    ("(SELECT COUNT(*) FROM command_posts WHERE status = 'active')   AS active_command_posts"),
    (
        "(SELECT COUNT(*) FROM resource_orders "
        "  WHERE status IN ('requested', 'approved', 'ordered')) AS open_resource_orders"
    ),
    (
        "(SELECT COUNT(*) FROM flight_requests "
        "  WHERE status IN ('requested', 'approved', 'launched')) AS open_flight_requests"
    ),
    (
        "(SELECT COUNT(*) FROM backcountry_permits "
        "  WHERE status IN ('active', 'overdue') "
        "  AND expected_return_at < datetime('now')) AS overdue_parties"
    ),
)
