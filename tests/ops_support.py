"""Seed builders for the operations-analytics suites.

Analytics are read-only reports over registers other suites already
exercise through the CLI, so these seeds insert register rows
directly with exact values and let each test assert the derived
numbers to the unit. ``put`` fills the audit stamps every register
carries; everything else is stated by the test.
"""

import sqlite3

from conftest import Cli, answer

STAMP = "2026-01-01T00:00:00"


def put(cli: Cli, table: str, **columns: object) -> int:
    """Insert one register row; returns its id."""
    conn = sqlite3.connect(cli.db_path)
    try:
        present = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for stamp_column in ("created_at", "updated_at"):
            if stamp_column in present:
                columns.setdefault(stamp_column, STAMP)
        names = ", ".join(columns)
        marks = ", ".join("?" for _ in columns)
        cursor = conn.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(columns.values())
        )
        conn.commit()
        return int(cursor.lastrowid or 0)
    finally:
        conn.close()


def put_all(cli: Cli, table: str, columns: str, rows: list[tuple[object, ...]]) -> list[int]:
    """Insert register rows stated as value tuples in column order."""
    names = columns.split()
    return [put(cli, table, **dict(zip(names, row, strict=True))) for row in rows]


def zone(cli: Cli, code: str = "T-01", kind: str = "trail") -> int:
    return put(cli, "zones", code=code, name=f"Zone {code}", kind=kind)


def member(cli: Cli, code: str = "M-01", role: str = "lead", status: str = "active") -> int:
    columns = "code name role status joined_on"
    return put_all(cli, "members", columns, [(code, f"Member {code}", role, status, "2024-01-01")])[
        0
    ]


def base(cli: Cli) -> tuple[int, int]:
    """The usual starting hill: zone T-01 and lead member M-01."""
    return zone(cli), member(cli)


def report(cli: Cli, expected: int, *args: str, attention: int | None = None) -> dict[str, object]:
    """Run an ops report leaf and return its payload as a dict."""
    payload = answer(cli, expected, *args)
    assert isinstance(payload, dict), payload
    if attention is not None:
        assert payload["attention"] == attention, payload
    return payload


def values(payload: dict[str, object], key: str) -> list[list[object]]:
    """Report rows as value lists, fields in alphabetical order.

    The CLI renders JSON with sorted keys, so row values arrive
    alphabetically by field name; expectations state that order.
    """
    entries = payload[key]
    assert isinstance(entries, list), entries
    return [[entry[name] for name in sorted(entry)] for entry in entries]


# Register row builders: one per seeded shape. Values are
# stated in the column order each shape names.
_SHAPES: dict[str, tuple[str, str]] = {
    "facility": ("facilities", "code name kind status capacity opened_on"),
    "facility_inspection": (
        "facility_inspections",
        "code facility_id inspector_id on_date kind result findings_count next_due_on",
    ),
    "asset": (
        "assets",
        "code name kind manufacturer model serial_number "
        "acquired_on purchase_cost_cents salvage_cents useful_life_months "
        "depreciation_method warranty_months status",
    ),
    "purchase_order": ("purchase_orders", "code vendor ordered_on expected_on status sent_on"),
    "purchase_order_line": (
        "purchase_order_lines",
        "order_id description kind quantity unit_cost_cents received_quantity",
    ),
    "vehicle": ("vehicles", "code name kind status odometer_km engine_hours acquired_on"),
    "fuel_log": (
        "fuel_logs",
        "vehicle_id logged_at litres_tenths odometer_km cost_cents engine_hours",
    ),
    "fleet_work_closed": (
        "fleet_work_orders",
        "code vehicle_id fault priority status opened_on closed_on resolution",
    ),
    "fleet_work_part": ("fleet_work_parts", "work_id name quantity unit_cents total_cents"),
    "fleet_work_labour": (
        "fleet_work_labour",
        "work_id member_id mechanic minutes rate_cents_per_hour total_cents worked_on",
    ),
    "maintenance_record": ("maintenance_records", "vehicle_id kind status due_on due_odometer_km"),
    "fleet_work_open": ("fleet_work_orders", "code vehicle_id fault priority status opened_on"),
    "lift": (
        "lifts",
        "code zone_id name kind capacity_per_hour length_m vertical_m carriers installed_on",
    ),
    "lift_operation": ("lift_operations", "lift_id operator_id opened_at closed_at status"),
    "lift_hold": ("lift_holds", "operation_id lift_id started_at ended_at wind_kmh reason"),
    "lift_inspection": (
        "lift_inspections",
        "lift_id inspector_id kind inspected_on result next_due_on",
    ),
    "lift_defect": (
        "lift_defects",
        "code lift_id title severity status reported_by_id reported_at",
    ),
    "lift_check": (
        "lift_checks",
        "lift_id checker_id checked_at result critical_failures failed_items",
    ),
    "certification": ("certifications", "member_id kind issued_on expires_on"),
    "shift": ("shifts", "code zone_id starts_at ends_at min_staff status"),
    "assignment": ("assignments", "shift_id member_id assignment_role status"),
    "course": ("courses", "code title certification_kind duration_minutes provider"),
    "course_session": (
        "course_sessions",
        "code course_id starts_at ends_at location instructor_member_id capacity",
    ),
    "schedule_plan": ("schedule_plans", "code starts_on ends_on status force_approved"),
    "attendance": ("attendance", "session_id member_id status score_percent"),
    "plan_assignment": (
        "plan_assignments",
        "plan_id requirement_id member_id zone_id role "
        "priority on_date seat starts_at ends_at status",
    ),
    "k9_dog": ("k9_dogs", "code name breed born_on sex status handler_id"),
    "radio_channel": ("radio_channels", "code name frequency purpose status"),
    "radio_log": ("radio_log", "channel_id logged_at from_call to_call kind message"),
    "volunteer": ("volunteers", "code name status joined_on orientation_on waiver_on"),
    "volunteer_hour": ("volunteer_hours", "volunteer_id zone_id worked_on minutes activity"),
    "incident": ("incidents", "code title severity status reported_at"),
    "evacuation_plan": ("evacuation_plans", "code zone_id name chair_count seats_per_chair status"),
    "evacuation_done": (
        "evacuation_events",
        "code plan_id lead_member_id status "
        "started_at completed_at chairs_cleared evacuees_lowered",
    ),
    "evacuation_open": (
        "evacuation_events",
        "code plan_id lead_member_id status started_at chairs_cleared evacuees_lowered",
    ),
    "k9_training_session": (
        "k9_training_sessions",
        "dog_id handler_id on_date kind duration_minutes result",
    ),
    "radio_check": ("radio_checks", "channel_id member_id checked_at result location"),
    "mutual_aid_request": (
        "mutual_aid_requests",
        "code incident_id agency kind requested_count status requested_at needed_by",
    ),
    "evacuation_batch": (
        "evacuation_batches",
        "event_id chair_number evacuees lowered_at recorded_by",
    ),
    "snow_gun": ("snow_guns", "code zone_id name kind status rated_flow_lpm installed_on"),
    "snow_source": (
        "snow_sources",
        "code name capacity_litres level_litres refill_lpm low_level_pct",
    ),
}


def _one(cli: Cli, shape: str, row: tuple[object, ...]) -> int:
    table, columns = _SHAPES[shape]
    return put_all(cli, table, columns, [row])[0]


def facility(cli: Cli, *row: object) -> int:
    return _one(cli, "facility", row)


def facility_inspection(cli: Cli, *row: object) -> int:
    return _one(cli, "facility_inspection", row)


def asset(cli: Cli, *row: object) -> int:
    return _one(cli, "asset", row)


def purchase_order(cli: Cli, *row: object) -> int:
    return _one(cli, "purchase_order", row)


def purchase_order_line(cli: Cli, *row: object) -> int:
    return _one(cli, "purchase_order_line", row)


def vehicle(cli: Cli, *row: object) -> int:
    return _one(cli, "vehicle", row)


def fuel_log(cli: Cli, *row: object) -> int:
    return _one(cli, "fuel_log", row)


def fleet_work_closed(cli: Cli, *row: object) -> int:
    return _one(cli, "fleet_work_closed", row)


def fleet_work_part(cli: Cli, *row: object) -> int:
    return _one(cli, "fleet_work_part", row)


def fleet_work_labour(cli: Cli, *row: object) -> int:
    return _one(cli, "fleet_work_labour", row)


def maintenance_record(cli: Cli, *row: object) -> int:
    return _one(cli, "maintenance_record", row)


def fleet_work_open(cli: Cli, *row: object) -> int:
    return _one(cli, "fleet_work_open", row)


def lift(cli: Cli, *row: object) -> int:
    return _one(cli, "lift", row)


def lift_operation(cli: Cli, *row: object) -> int:
    return _one(cli, "lift_operation", row)


def lift_hold(cli: Cli, *row: object) -> int:
    return _one(cli, "lift_hold", row)


def lift_inspection(cli: Cli, *row: object) -> int:
    return _one(cli, "lift_inspection", row)


def lift_defect(cli: Cli, *row: object) -> int:
    return _one(cli, "lift_defect", row)


def lift_check(cli: Cli, *row: object) -> int:
    return _one(cli, "lift_check", row)


def certification(cli: Cli, *row: object) -> int:
    return _one(cli, "certification", row)


def shift(cli: Cli, *row: object) -> int:
    return _one(cli, "shift", row)


def assignment(cli: Cli, *row: object) -> int:
    return _one(cli, "assignment", row)


def course(cli: Cli, *row: object) -> int:
    return _one(cli, "course", row)


def course_session(cli: Cli, *row: object) -> int:
    return _one(cli, "course_session", row)


def schedule_plan(cli: Cli, *row: object) -> int:
    return _one(cli, "schedule_plan", row)


def attendance(cli: Cli, *row: object) -> int:
    return _one(cli, "attendance", row)


def plan_assignment(cli: Cli, *row: object) -> int:
    return _one(cli, "plan_assignment", row)


def k9_dog(cli: Cli, *row: object) -> int:
    return _one(cli, "k9_dog", row)


def radio_channel(cli: Cli, *row: object) -> int:
    return _one(cli, "radio_channel", row)


def radio_log(cli: Cli, *row: object) -> int:
    return _one(cli, "radio_log", row)


def volunteer(cli: Cli, *row: object) -> int:
    return _one(cli, "volunteer", row)


def volunteer_hour(cli: Cli, *row: object) -> int:
    return _one(cli, "volunteer_hour", row)


def incident(cli: Cli, *row: object) -> int:
    return _one(cli, "incident", row)


def evacuation_plan(cli: Cli, *row: object) -> int:
    return _one(cli, "evacuation_plan", row)


def evacuation_done(cli: Cli, *row: object) -> int:
    return _one(cli, "evacuation_done", row)


def evacuation_open(cli: Cli, *row: object) -> int:
    return _one(cli, "evacuation_open", row)


def k9_training_session(cli: Cli, *row: object) -> int:
    return _one(cli, "k9_training_session", row)


def radio_check(cli: Cli, *row: object) -> int:
    return _one(cli, "radio_check", row)


def mutual_aid_request(cli: Cli, *row: object) -> int:
    return _one(cli, "mutual_aid_request", row)


def evacuation_batch(cli: Cli, *row: object) -> int:
    return _one(cli, "evacuation_batch", row)


def snow_gun(cli: Cli, *row: object) -> int:
    return _one(cli, "snow_gun", row)


def snow_source(cli: Cli, *row: object) -> int:
    return _one(cli, "snow_source", row)
