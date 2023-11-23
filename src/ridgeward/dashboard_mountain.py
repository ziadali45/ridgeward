"""Mountain-operations dashboard counts, stated as data.

Forecast counts cover active regions only: current means a live
published bulletin, danger means that bulletin rates at least one
band considerable (level 3) or worse, and stale means no live
bulletin. Schedule counts read the most recently created draft
plan, so an old discarded draft never masks the plan being built.
Instructors count only while both the instructor and their member
record are active (the teachable rule), bookings today exclude
cancelled lessons, and passes count only inside their validity
window, so a stale active pass never inflates the morning count.
Shared fragments keep the three forecast counts and the two
latest-draft counts reading from one definition each; every value
still arrives as a bound parameter.
"""

from __future__ import annotations

_LIVE_BULLETIN = (
    "EXISTS (SELECT 1 FROM forecast_bulletins b WHERE b.region_id = r.id "
    "AND b.status = 'published' AND b.valid_from <= :moment AND b.valid_until > :moment)"
)
_DANGER_BULLETIN = (
    "EXISTS (SELECT 1 FROM forecast_bulletins b "
    "JOIN forecast_ratings fr ON fr.bulletin_id = b.id "
    "WHERE b.region_id = r.id AND b.status = 'published' "
    "AND b.valid_from <= :moment AND b.valid_until > :moment AND fr.level >= 3)"
)
_ACTIVE_REGIONS = "(SELECT COUNT(*) FROM forecast_regions r WHERE r.status = 'active' AND "
_LATEST_DRAFT = (
    "(SELECT id FROM schedule_plans WHERE status = 'draft' "
    "ORDER BY created_at DESC, id DESC LIMIT 1)"
)
_DRAFT_SEATS = "(SELECT COUNT(*) FROM plan_assignments a WHERE a.status = 'unfilled' "

MOUNTAIN_COUNTS: tuple[str, ...] = (
    f"{_ACTIVE_REGIONS}{_LIVE_BULLETIN}) AS forecast_current_regions",
    f"{_ACTIVE_REGIONS}{_DANGER_BULLETIN}) AS forecast_danger_regions",
    f"{_ACTIVE_REGIONS}NOT {_LIVE_BULLETIN}) AS forecast_stale_regions",
    (f"{_DRAFT_SEATS}AND a.plan_id = {_LATEST_DRAFT})   AS schedule_latest_draft_unfilled_seats"),
    (
        f"{_DRAFT_SEATS}AND a.priority IN ('high', 'critical') "
        f"AND a.plan_id = {_LATEST_DRAFT}) AS schedule_latest_draft_blocking_unfilled"
    ),
    "(SELECT COUNT(*) FROM assets WHERE status = 'quarantined') AS assets_quarantined",
    "(SELECT COUNT(*) FROM recall_notices WHERE status = 'open') AS recalls_open",
    (
        "(SELECT COUNT(*) FROM purchase_orders "
        "  WHERE status IN ('sent', 'partially_received') "
        "  AND expected_on IS NOT NULL AND expected_on < :today) AS purchase_orders_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM boundary_segments WHERE status = 'needs_repair') "
        "  AS segments_needs_repair"
    ),
    (
        "(SELECT COUNT(*) FROM boundary_segments "
        "  WHERE status != 'closed' AND next_due_on < :today) AS segment_checks_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM boundary_repairs "
        "  WHERE status IN ('open', 'in_progress') AND due_on < :today) "
        "  AS boundary_repairs_overdue"
    ),
    ("(SELECT COUNT(*) FROM terrain_features WHERE status = 'closed')   AS features_closed"),
    (
        "(SELECT COUNT(*) FROM terrain_features WHERE status = 'maintenance') "
        "  AS features_maintenance"
    ),
    (
        "(SELECT COUNT(*) FROM debriefs WHERE status = 'scheduled' "
        "  AND scheduled_at < :moment) AS debriefs_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM debrief_actions "
        "  WHERE status IN ('open', 'in_progress') AND due_on < :today) "
        "  AS debrief_actions_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM stand_downs WHERE status = 'active' "
        "  AND starts_on <= :today AND ends_on >= :today) AS standdowns_active"
    ),
    (
        "(SELECT COUNT(*) FROM wellness_checkins c WHERE c.on_date = :today "
        "  AND (c.fatigue >= 4 OR c.sleep_minutes < 360 OR c.illness = 1)) "
        "  AS wellness_flags_today"
    ),
    (
        "(SELECT COUNT(*) FROM error_events WHERE at >= date(:today, '-7 days')) "
        "  AS error_events_7d"
    ),
    "(SELECT COUNT(*) FROM snow_guns WHERE status = 'running') AS snow_guns_running",
    ("(SELECT COUNT(*) FROM snow_guns WHERE status = 'maintenance')   AS snow_guns_maintenance"),
    (
        "(SELECT COUNT(*) FROM snow_sources "
        "  WHERE level_litres * 100 <= capacity_litres * low_level_pct) "
        "  AS snow_sources_low"
    ),
    (
        "(SELECT COUNT(*) FROM snow_service_tasks "
        "  WHERE status IN ('open', 'in_progress') AND due_on < :today) "
        "  AS snow_service_overdue"
    ),
    ("(SELECT COUNT(*) FROM facilities WHERE status = 'restricted')   AS facilities_restricted"),
    "(SELECT COUNT(*) FROM facilities WHERE status = 'closed') AS facilities_closed",
    (
        "(SELECT COUNT(*) FROM work_orders "
        "  WHERE status IN ('open', 'in_progress', 'blocked') AND due_on < :today) "
        "  AS work_orders_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM contractors WHERE status = 'active' "
        "  AND insurance_expires_on < :today) AS contractors_insurance_expired"
    ),
    "(SELECT COUNT(*) FROM k9_dogs WHERE status = 'operational') AS dogs_operational",
    ("(SELECT COUNT(*) FROM k9_deployments WHERE returned_at IS NULL)   AS k9_deployments_open"),
    "(SELECT COUNT(*) FROM lifts WHERE status = 'operating') AS lifts_operating",
    ("(SELECT COUNT(*) FROM lifts WHERE status = 'maintenance')   AS lifts_maintenance"),
    "(SELECT COUNT(*) FROM lifts WHERE status = 'closed') AS lifts_closed",
    (
        "(SELECT COUNT(*) FROM lift_defects WHERE severity = 'critical' "
        "  AND status IN ('open', 'in_progress')) AS lift_defects_critical_open"
    ),
    (
        "(SELECT COUNT(*) FROM school_instructors i JOIN members m ON m.id = i.member_id "
        "  WHERE i.status = 'active' AND m.status = 'active') AS instructors_active"
    ),
    (
        "(SELECT COUNT(*) FROM lesson_bookings WHERE date(starts_at) = :today "
        "  AND status != 'cancelled') AS bookings_today"
    ),
    (
        "(SELECT COUNT(*) FROM rentals WHERE status = 'out' AND due_at < :moment) "
        "  AS rentals_overdue"
    ),
    (
        "(SELECT COUNT(*) FROM ticket_passes WHERE status = 'active' "
        "  AND valid_from <= :today AND valid_until >= :today) AS passes_active"
    ),
    (
        "(SELECT COUNT(*) FROM ticket_scans WHERE result = 'refused' "
        "  AND date(scanned_at) = :today) AS scans_refused_today"
    ),
)
