"""Reporting aggregations with exact expected values."""

from conftest import Cli, flags, seed_member, seed_zone


def _roster(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    cli.ok(
        "shift",
        "add",
        "S-01",
        *flags(
            zone="T-01", starts_at="2026-12-25T08:00", ends_at="2026-12-25T16:00", min_staff="2"
        ),
    )
    cli.ok(
        "shift",
        "add",
        "S-02",
        *flags(
            zone="T-01", starts_at="2026-12-26T08:00", ends_at="2026-12-26T12:00", min_staff="1"
        ),
    )
    cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")
    cli.ok("shift", "assign", "S-02", "M-01", "--role", "lead")
    cli.ok("shift", "assign", "S-02", "M-02", "--role", "patroller")


def test_coverage_gaps_report(cli: Cli) -> None:
    _roster(cli)
    code, gaps, _ = cli.json(
        "report", "coverage", "--from", "2026-12-25T00:00", "--to", "2026-12-27T00:00"
    )
    assert code == 1  # gaps found is a negative answer
    assert gaps == [
        {
            "shift_code": "S-01",
            "zone_code": "T-01",
            "starts_at": "2026-12-25T08:00:00",
            "ends_at": "2026-12-25T16:00:00",
            "min_staff": 2,
            "assigned_count": 1,
            "shortfall": 1,
        }
    ]
    cli.ok("shift", "assign", "S-01", "M-02", "--role", "patroller")
    code, gaps, _ = cli.json(
        "report", "coverage", "--from", "2026-12-25T00:00", "--to", "2026-12-27T00:00"
    )
    assert code == 0
    assert gaps == []


def test_workload_report(cli: Cli) -> None:
    _roster(cli)
    rows = cli.ok("report", "workload", "--from", "2026-12-25T00:00", "--to", "2026-12-27T00:00")
    assert rows == [
        {"member_code": "M-01", "member_name": "Member M-01", "shifts": 2, "hours": 12.0},
        {"member_code": "M-02", "member_name": "Member M-02", "shifts": 1, "hours": 4.0},
    ]


def test_certification_reports(cli: Cli) -> None:
    seed_member(cli, "M-01", expires_on="2026-02-01")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",), expires_on="2025-12-01")

    code, rows, _ = cli.json("report", "certs", "--within-days", "30", "--as-of", "2026-01-15")
    assert code == 1
    assert [(row["member_code"], row["kind"], row["days_left"]) for row in rows] == [
        ("M-01", "first_aid", 17),
        ("M-01", "patrol", 17),
    ]

    code, rows, _ = cli.json("report", "expired-certs", "--as-of", "2026-01-15")
    assert code == 1
    assert [(row["member_code"], row["kind"]) for row in rows] == [("M-02", "patrol")]

    # A renewal removes the member from the expired list.
    cli.ok(
        "cert",
        "add",
        *flags(member="M-02", kind="patrol", issued_on="2026-01-16", expires_on="2028-01-16"),
    )
    code, rows, _ = cli.json("report", "expired-certs", "--as-of", "2026-01-20")
    assert code == 0
    assert rows == []


def test_incident_summary_report(zone_member_cli: Cli) -> None:
    zone_member_cli.ok(
        "incident",
        "report",
        "INC-01",
        *flags(
            title="Fall",
            severity="serious",
            reported_at="2026-01-10T10:00",
            zone="T-01",
            patient_count="2",
            lead="M-01",
        ),
    )
    zone_member_cli.ok("incident", "advance", "INC-01", "dispatched", "--at", "2026-01-10T10:05")
    zone_member_cli.ok("incident", "advance", "INC-01", "on_scene", "--at", "2026-01-10T10:20")
    zone_member_cli.ok("incident", "advance", "INC-01", "resolved", "--at", "2026-01-10T11:00")
    zone_member_cli.ok(
        "incident",
        "report",
        "INC-02",
        *flags(
            title="Lost skier",
            severity="moderate",
            reported_at="2026-01-11T09:00",
            patient_count="1",
        ),
    )
    summary = zone_member_cli.ok("report", "incidents")
    assert summary["incidents"] == 2
    assert summary["patients"] == 3
    assert summary["open_incidents"] == 1
    assert summary["by_severity"] == {"moderate": 1, "serious": 1}
    assert summary["by_status"] == {"reported": 1, "resolved": 1}
    assert summary["by_zone"] == {"(no zone)": 1, "T-01": 1}
    assert summary["resolved_count"] == 1
    assert summary["avg_resolution_minutes"] == 60.0


def test_equipment_due_report(cli: Cli) -> None:
    cli.ok(
        "equipment",
        "add",
        "EQ-01",
        *flags(name="AED summit", kind="aed", last_checked_on="2026-01-01"),
    )
    cli.ok(
        "equipment",
        "add",
        "EQ-02",
        *flags(name="Radio base", kind="radio", last_checked_on="2026-01-01"),
    )
    code, rows, _ = cli.json("report", "equipment", "--within-days", "14", "--as-of", "2026-01-25")
    assert code == 0  # due soon but nothing overdue yet
    assert [(row["code"], row["days_left"]) for row in rows] == [("EQ-01", 6)]

    code, rows, _ = cli.json("report", "equipment", "--within-days", "14", "--as-of", "2026-02-05")
    assert code == 1  # EQ-01 is now overdue
    assert rows[0]["code"] == "EQ-01"
    assert rows[0]["days_left"] == -5


def test_dashboard_counts(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "L-01", kind="lift")
    zone_cli.ok("zone", "status", "L-01", "closed")
    seed_member(zone_cli)
    zone_cli.ok("equipment", "add", "EQ-01", "--name", "AED", "--kind", "aed")
    assert zone_cli.json("equipment", "check", "EQ-01", "fail")[0] == 1
    dashboard = zone_cli.ok("dashboard")
    assert dashboard["active_members"] == 1
    assert dashboard["open_zones"] == 1
    assert dashboard["closed_zones"] == 1
    assert dashboard["open_incidents"] == 0
    assert dashboard["equipment_out_of_service"] == 1


def test_dashboard_shape_and_empty_state(cli: Cli) -> None:
    """Pin the full dashboard shape so count-group refactors cannot drift.

    JSON rendering sorts keys, so the shape is pinned sorted; every
    count on a fresh database is zero.
    """
    dashboard = cli.ok("dashboard")
    assert list(dashboard) == sorted(
        [
            "active_members",
            "open_zones",
            "closed_zones",
            "open_incidents",
            "equipment_out_of_service",
            "equipment_overdue",
            "expired_certifications",
            "open_dispatches",
            "patients_under_care",
            "low_stock_items",
            "evacuations_in_progress",
            "active_searches",
            "open_weather_alerts",
            "grooming_in_progress",
            "maintenance_overdue",
            "signs_overdue_inspection",
            "active_volunteers",
            "invoices_overdue",
            "active_command_posts",
            "open_resource_orders",
            "open_flight_requests",
            "overdue_parties",
            "forecast_current_regions",
            "forecast_danger_regions",
            "forecast_stale_regions",
            "schedule_latest_draft_unfilled_seats",
            "schedule_latest_draft_blocking_unfilled",
            "assets_quarantined",
            "recalls_open",
            "purchase_orders_overdue",
            "segments_needs_repair",
            "segment_checks_overdue",
            "boundary_repairs_overdue",
            "features_closed",
            "features_maintenance",
            "debriefs_overdue",
            "debrief_actions_overdue",
            "standdowns_active",
            "wellness_flags_today",
            "error_events_7d",
            "snow_guns_running",
            "snow_guns_maintenance",
            "snow_sources_low",
            "snow_service_overdue",
            "facilities_restricted",
            "facilities_closed",
            "work_orders_overdue",
            "contractors_insurance_expired",
            "dogs_operational",
            "k9_deployments_open",
            "lifts_operating",
            "lifts_maintenance",
            "lifts_closed",
            "lift_defects_critical_open",
            "instructors_active",
            "bookings_today",
            "rentals_overdue",
            "passes_active",
            "scans_refused_today",
            "events_open",
            "events_running",
            "venues_open",
            "tabs_open",
            "lost_items_unclaimed",
            "complaints_open",
            "sla_overdue",
            "lots_open",
            "lots_full",
            "vehicles_inside",
            "parking_incidents_open",
            "shops_open",
            "low_stock_products",
            "retail_sales_open",
            "retail_orders_overdue",
            "tour_departures_today",
            "tour_weather_holds_today",
            "tour_unsigned_bookings_today",
            "kids_rooms_open",
            "kids_enrolled_today",
            "kids_present_today",
            "kids_open_rooms_without_lead",
            "kids_unnotified_incidents_today",
            "spa_rooms_open",
            "spa_pools_open",
            "spa_pools_open_without_check",
            "spa_bookings_today",
            "spa_water_out_of_range_today",
            "vehicles_in_service",
            "vehicles_out_of_service",
            "fleet_work_orders_open",
            "fleet_work_orders_critical_open",
            "fleet_service_overdue",
            "fleet_inspections_open",
            "lodge_properties_open",
            "lodge_rooms_ready",
            "lodge_rooms_occupied",
            "lodge_arrivals_today",
            "lodge_housekeeping_overdue",
            "lodge_rooms_out_of_service",
            "banquet_spaces_open",
            "banquet_bookings_today",
            "banquet_enquiries_without_coordinator",
            "banquet_milestones_overdue",
            "banquet_spaces_maintenance",
            "loyalty_members_active",
            "loyalty_campaigns_live",
            "loyalty_points_outstanding",
            "loyalty_points_expiring_soon",
            "loyalty_suspended_balance_points",
        ]
    )
    assert set(dashboard.values()) == {0}
