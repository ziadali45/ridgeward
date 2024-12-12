"""Dashboard, metrics, and briefing surface for the round-08 areas.

Register exports and imports live in test_round08_integration; this
file pins how lifts, the ski school, and ticketing appear in the
shared operational counts and the morning attention list.
"""

from conftest import Cli, briefing_payload, day_offset, flags, seed_member, seed_zone
from lift_support import defect, inspect, open_day, seed_lift
from school_support import seed_booking, seed_instructor, seed_item, seed_rental
from school_support import seed_product as seed_lesson_product
from ticketing_support import scan_pass, seed_gate, sell_pass
from ticketing_support import seed_product as seed_ticket_product

_NEW_COUNTS_TEXT = (
    "lifts_operating lifts_maintenance lifts_closed lift_defects_critical_open "
    "instructors_active bookings_today rentals_overdue passes_active "
    "scans_refused_today"
)
_NEW_COUNTS: tuple[str, ...] = tuple(_NEW_COUNTS_TEXT.split())


def _seed(cli: Cli) -> None:
    """A working hill with exactly one problem of each new kind.

    LIFT-01 operates today, LIFT-02 is held in maintenance by a
    critical defect, LIFT-03 is closed, LIFT-04's inspection is ten
    days overdue, and LIFT-05 failed its inspection and closed.
    One instructor is teachable, one lesson stands today, one rental
    is overdue, one pass is active, and two scans were refused.
    """
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    for code in ("LIFT-01", "LIFT-02", "LIFT-03", "LIFT-04", "LIFT-05"):
        seed_lift(cli, code)
    inspect(cli, on=day_offset(-1))
    # Start-of-day times: a fixed morning hour is in the future
    # when the suite runs before it (UTC).
    open_day(cli, day=day_offset(0), at="00:30", check_at="00:00")
    cli.ok("lift", "lift-status", "LIFT-02", "maintenance")
    defect(
        cli,
        lift="LIFT-02",
        severity="critical",
        at=f"{day_offset(-1)}T09:00",
        title="Cracked bullwheel liner",
    )
    cli.ok("lift", "lift-status", "LIFT-03", "closed")
    inspect(cli, lift="LIFT-04", on=day_offset(-40))
    inspect(cli, lift="LIFT-05", result="fail", on=day_offset(-2))
    seed_instructor(cli)
    seed_instructor(
        cli, "INS-02", member="M-02", cert_level="level1", languages="en", disciplines="ski"
    )
    # The member record going inactive stands the instructor down
    # with it, so only INS-01 counts as active.
    cli.ok("member", "update", "M-02", *flags(status="inactive"))
    seed_lesson_product(cli)
    seed_booking(cli, starts_at=f"{day_offset(0)}T09:00")
    seed_booking(cli, "BKG-02", starts_at=f"{day_offset(0)}T13:00", students_count="2")
    cli.ok("school", "booking-cancel", "BKG-02", *flags(at=f"{day_offset(-3)}T09:00"))
    seed_item(cli)
    seed_item(cli, "HEL-01", kind="helmet", size="M", daily_rate_cents="700")
    seed_rental(cli, out_at=f"{day_offset(-2)}T08:00", due_at=f"{day_offset(-1)}T08:00")
    seed_rental(
        cli,
        "RNT-02",
        item="HEL-01",
        out_at=f"{day_offset(0)}T00:00",
        due_at=f"{day_offset(1)}T08:00",
    )
    seed_ticket_product(cli)
    seed_gate(cli, zone="T-01")
    sell_pass(cli, sold_on=day_offset(0), valid_from=day_offset(0))
    sell_pass(cli, "PASS-02", sold_on=day_offset(-10), valid_from=day_offset(-10))
    sell_pass(cli, "PASS-03", sold_on=day_offset(0), valid_from=day_offset(0))
    cli.ok("ticket", "pass-status", "PASS-03", "suspended")
    scan_pass(cli, 1, pass_code="PASS-03", at=f"{day_offset(0)}T00:00")
    scan_pass(cli, 1, pass_code="PASS-02", at=f"{day_offset(0)}T00:05")


def test_dashboard_counts_new_areas(cli: Cli) -> None:
    _seed(cli)
    board = cli.ok("dashboard")
    expected = {
        "lifts_operating": 1,
        "lifts_maintenance": 1,
        "lifts_closed": 2,
        "lift_defects_critical_open": 1,
        "instructors_active": 1,
        "bookings_today": 1,
        "rentals_overdue": 1,
        "passes_active": 1,
        "scans_refused_today": 2,
    }
    assert {key: board[key] for key in expected} == expected


def test_metrics_gauges_and_table_counts(cli: Cli) -> None:
    _seed(cli)
    metrics = cli.ok("metrics")
    gauges = metrics["gauges"]
    assert gauges["lifts_operating"] == 1
    assert gauges["rentals_overdue"] == 1
    assert gauges["passes_active"] == 1
    counts = metrics["table_counts"]
    expected_tables = {
        "lifts": 5,
        "lift_defects": 1,
        "lift_inspections": 3,
        "school_instructors": 2,
        "lesson_products": 1,
        "lesson_bookings": 2,
        "rental_items": 2,
        "rentals": 2,
        "ticket_products": 1,
        "ticket_gates": 1,
        "ticket_passes": 3,
        "ticket_scans": 2,
    }
    assert {table: counts[table] for table in expected_tables} == expected_tables
    code, out, err = cli.run("metrics", "--format", "prometheus")
    assert code == 0, err
    assert "ridgeward_lifts_operating 1" in out
    assert "ridgeward_rentals_overdue 1" in out
    assert "ridgeward_passes_active 1" in out


def test_briefing_attention_exact(cli: Cli) -> None:
    _seed(cli)
    payload = briefing_payload(cli, 1)
    assert payload["quiet"] is False
    assert payload["attention"] == [
        {
            "area": "lifts",
            "item": "LIFT-02",
            "detail": "Lift LIFT-02 is maintenance in zone T-01",
        },
        {
            "area": "lifts",
            "item": "LIFT-03",
            "detail": "Lift LIFT-03 is closed in zone T-01",
        },
        {
            "area": "lifts",
            "item": "LIFT-05",
            "detail": "Lift LIFT-05 is closed in zone T-01",
        },
        {"area": "lifts", "item": "LIFT-02", "detail": "no lift inspection on record"},
        {"area": "lifts", "item": "LIFT-03", "detail": "no lift inspection on record"},
        {
            "area": "lifts",
            "item": "LIFT-04",
            "detail": f"lift inspection overdue by 10d (due {day_offset(-10)})",
        },
        {
            "area": "lifts",
            "item": "LIFT-05",
            "detail": f"latest lift inspection failed on {day_offset(-2)}",
        },
        {
            "area": "lifts",
            "item": "DEF-01",
            "detail": (
                f"critical defect on LIFT-02 open since {day_offset(-1)}T09:00:00: "
                "Cracked bullwheel liner"
            ),
        },
        {
            "area": "school",
            "item": "RNT-01",
            "detail": f"rental of SKI-01 to Walk In overdue since {day_offset(-1)}T08:00:00",
        },
        {
            "area": "ticketing",
            "item": "GATE-01",
            "detail": "2 refused scans today in zone T-01 (expired: 1, suspended: 1)",
        },
    ]
    assert payload["attention_count"] == 10
    header = payload["header"]
    for key in _NEW_COUNTS:
        assert key in header, key
    assert header["lifts_operating"] == 1
    assert header["rentals_overdue"] == 1
    assert header["passes_active"] == 1
    assert header["scans_refused_today"] == 2
    board = cli.ok("dashboard")
    assert all(board[key] == value for key, value in header.items())


def test_new_areas_quiet_on_empty_database(cli: Cli) -> None:
    board = cli.ok("dashboard")
    assert {key: board[key] for key in _NEW_COUNTS} == dict.fromkeys(_NEW_COUNTS, 0)
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["lifts_operating"] == 0
    assert gauges["rentals_overdue"] == 0
    assert gauges["passes_active"] == 0
    payload = briefing_payload(cli, 0)
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["header"]["lifts_operating"] == 0
    assert payload["header"]["scans_refused_today"] == 0
