"""Cross-area integration: events, guest services, and dining plumbing.

The three round-09 areas land with their own suites; this file pins
how their registers surface through exports and imports (with the
earned-status gates refusing fabrication), the dashboard and metrics
counts, and the morning briefing attention list.
"""

from __future__ import annotations

from pathlib import Path

from conftest import Cli, day_offset, flags, seed_member, seed_zone, write_json
from dining_support import seed_item, seed_menu, seed_reservation, seed_tab, seed_venue
from event_support import add_event, assign_required, enter, open_event, start_event
from guest_support import seed_access, seed_feedback, seed_group, seed_lost


def _seed_registers(cli: Cli) -> None:
    """One register row per round-09 kind on a single trail zone."""
    seed_zone(cli)
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    add_event(cli)
    seed_venue(cli, zone="T-01")
    seed_menu(cli)
    seed_item(cli, allergens="dairy", dietary="vegetarian", prep_minutes="10")
    seed_lost(cli, zone="T-01")
    seed_group(cli)


_EXPECTED_EXPORTS: dict[str, dict[str, object]] = {
    "events": {
        "code": "RACE-01",
        "name": "Event RACE-01",
        "kind": "race",
        "zone_code": "T-01",
        "starts_at": "2026-02-14T09:00:00",
        "ends_at": "2026-02-14T12:00:00",
        "entry_fee_cents": 2500,
        "capacity": 3,
        "status": "draft",
        "course_name": "North Face GS",
        "course_length_m": 1200,
        "course_vertical_m": 320,
        "protest_window_minutes": 30,
        "notes": "",
    },
    "venues": {
        "code": "SUMMIT",
        "name": "Venue SUMMIT",
        "kind": "restaurant",
        "zone_code": "T-01",
        "seats": 40,
        "status": "closed",
        "notes": "",
    },
    "menuitems": {
        "code": "SOUP",
        "menu_code": "SUMMIT-DINNER",
        "name": "Item SOUP",
        "category": "starter",
        "price_cents": 1200,
        "allergens": "dairy",
        "dietary": "vegetarian",
        "available": True,
        "prep_minutes": 10,
        "notes": "",
    },
    "lostitems": {
        "code": "LF-01",
        "kind": "phone",
        "description": "Black phone in a cracked case",
        "distinguishing_detail": "Lock screen shows a red gondola",
        "zone_code": "T-01",
        "found_at": "2026-01-01T10:00:00",
        "finder_name": "",
        "storage_location": "Front desk safe",
        "estimated_value_cents": None,
        "retention_days": 90,
        "status": "stored",
        "notes": "",
    },
    "groups": {
        "code": "GRP-01",
        "kind": "school",
        "name": "Ridgeview Primary",
        "contact_name": "Ms Hart",
        "visit_on": "2027-01-15",
        "duration_hours": 4,
        "headcount": 21,
        "chaperone_count": 2,
        "lunch_per_person_cents": 1200,
        "equipment_per_person_cents": 800,
        "status": "booked",
        "notes": "",
    },
}


def _import(cli: Cli, tmp_path: Path, kind: str, record: dict[str, object], name: str) -> object:
    path = write_json(tmp_path, name, {"kind": kind, "records": [record]})
    return cli.json("import", kind, str(path))


def test_register_exports_carry_exact_fields(cli: Cli) -> None:
    _seed_registers(cli)
    for kind, record in _EXPECTED_EXPORTS.items():
        assert cli.ok("export", kind) == {"kind": kind, "records": [record]}, kind


def test_register_exports_empty_on_fresh_database(cli: Cli) -> None:
    for kind in _EXPECTED_EXPORTS:
        assert cli.ok("export", kind) == {"kind": kind, "records": []}, kind


def test_register_imports_round_trip(cli: Cli, tmp_path: Path) -> None:
    _seed_registers(cli)
    patches: dict[str, dict[str, object]] = {
        "events": {"code": "RACE-02"},
        # Seasonal imports exactly as recorded, like closed.
        "venues": {"code": "NORTH", "status": "seasonal"},
        # An 86'd item imports 86'd; availability is not earned.
        "menuitems": {"code": "SOUP-2", "available": False},
        "lostitems": {"code": "LF-02"},
        "groups": {"code": "GRP-02"},
    }
    for kind, patch in patches.items():
        record = {**_EXPECTED_EXPORTS[kind], **patch}
        exit_code, payload, err = _import(cli, tmp_path, kind, record, f"{kind}.json")
        assert exit_code == 0, (kind, err)
        assert payload["imported"] == [patch["code"]], kind
        assert payload["failed_count"] == 0, kind
        assert record in cli.ok("export", kind)["records"], kind


_GATE_REFUSALS = (
    ("events", "open", "event_status_not_importable"),
    ("events", "full", "event_status_not_importable"),
    ("events", "running", "event_status_not_importable"),
    ("events", "completed", "event_status_not_importable"),
    ("events", "cancelled", "event_status_not_importable"),
    ("venues", "open", "venue_status_not_importable"),
    ("lostitems", "claimed", "lost_item_status_not_importable"),
    ("lostitems", "returned", "lost_item_status_not_importable"),
    ("lostitems", "disposed", "lost_item_status_not_importable"),
    ("groups", "confirmed", "group_status_not_importable"),
    ("groups", "completed", "group_status_not_importable"),
    ("groups", "cancelled", "group_status_not_importable"),
)


def test_earned_statuses_refuse_import(cli: Cli, tmp_path: Path) -> None:
    _seed_registers(cli)
    for index, (kind, status, code) in enumerate(_GATE_REFUSALS):
        record = {**_EXPECTED_EXPORTS[kind], "code": f"X-{index:02d}", "status": status}
        exit_code, payload, _ = _import(cli, tmp_path, kind, record, f"bad{index}.json")
        assert exit_code == 1, (kind, status)
        assert payload["imported_count"] == 0, (kind, status)
        assert payload["failures"][0]["error"] == code, (kind, status)
    for kind in _EXPECTED_EXPORTS:
        assert len(cli.ok("export", kind)["records"]) == 1, kind


def test_import_defaults_land_from_create_functions(cli: Cli, tmp_path: Path) -> None:
    _seed_registers(cli)
    rows: dict[str, dict[str, object]] = {
        "events": {
            "code": "FEST-09",
            "name": "Spring Festival",
            "kind": "festival",
            "zone_code": "T-01",
            "starts_at": "2027-03-01T10:00",
            "ends_at": "2027-03-01T16:00",
            "entry_fee_cents": 0,
            "capacity": 500,
        },
        "venues": {
            "code": "HUT",
            "name": "Patrol Hut Cafe",
            "kind": "cafe",
            "zone_code": "T-01",
            "seats": 12,
        },
        "menuitems": {
            "code": "TEA",
            "menu_code": "SUMMIT-DINNER",
            "name": "Herbal Tea",
            "category": "drink",
            "price_cents": 450,
        },
        "lostitems": {
            "code": "LF-09",
            "kind": "glove",
            "description": "Single red glove",
            "distinguishing_detail": "Torn thumb seam",
            "zone_code": "T-01",
            "storage_location": "Lost property bin 3",
        },
        "groups": {
            "code": "GRP-09",
            "kind": "club",
            "name": "Nordic Club",
            "contact_name": "Jo Lind",
            "visit_on": "2027-02-01",
            "headcount": 18,
        },
    }
    for kind, record in rows.items():
        exit_code, payload, err = _import(cli, tmp_path, kind, record, f"d-{kind}.json")
        assert exit_code == 0, (kind, err)
        assert payload["imported"] == [record["code"]], kind
    by_code = {
        kind: {row["code"]: row for row in cli.ok("export", kind)["records"]} for kind in rows
    }
    fest = by_code["events"]["FEST-09"]
    assert fest["status"] == "draft"
    assert fest["course_name"] == ""
    assert fest["course_length_m"] is None
    assert fest["protest_window_minutes"] == 30
    assert by_code["venues"]["HUT"]["status"] == "closed"
    tea = by_code["menuitems"]["TEA"]
    assert tea["available"] is True
    assert tea["allergens"] == ""
    assert tea["prep_minutes"] == 0
    glove = by_code["lostitems"]["LF-09"]
    assert glove["status"] == "stored"
    assert glove["retention_days"] == 30
    club = by_code["groups"]["GRP-09"]
    assert club["status"] == "booked"
    assert club["duration_hours"] == 4
    assert club["chaperone_count"] == 0
    assert club["lunch_per_person_cents"] == 0


def test_import_unknown_fields_and_missing_parents(cli: Cli, tmp_path: Path) -> None:
    _seed_registers(cli)
    bad = {**_EXPECTED_EXPORTS["venues"], "code": "HUT-10", "altitude_m": 2400}
    exit_code, payload, _ = _import(cli, tmp_path, "venues", bad, "bad-venue.json")
    assert exit_code == 1
    assert payload["failed_count"] == 1
    orphan = {**_EXPECTED_EXPORTS["menuitems"], "code": "TEA-10", "menu_code": "NOPE"}
    exit_code, payload, _ = _import(cli, tmp_path, "menuitems", orphan, "orphan.json")
    assert exit_code == 1
    assert payload["failures"][0]["error"] == "menu_not_found"
    stray = {**_EXPECTED_EXPORTS["events"], "code": "RACE-10", "zone_code": "NOPE"}
    exit_code, payload, _ = _import(cli, tmp_path, "events", stray, "stray.json")
    assert exit_code == 1
    assert payload["failures"][0]["error"] == "zone_not_found"


def test_menu_item_csv_round_trip(cli: Cli, tmp_path: Path) -> None:
    _seed_registers(cli)
    code, out, err = cli.run("export", "menuitems", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,menu_code,name,category,price_cents,allergens,dietary,available,prep_minutes,notes"
    )
    csv_path = tmp_path / "menuitems.csv"
    csv_path.write_text(f"{header}\n{row.replace('SOUP', 'SOUP-CSV')}\n", encoding="utf-8")
    result = cli.ok("import", "menuitems", str(csv_path), "--format", "csv")
    assert result["imported"] == ["SOUP-CSV"]
    records = cli.ok("export", "menuitems")["records"]
    expected = {**_EXPECTED_EXPORTS["menuitems"], "code": "SOUP-CSV", "name": "Item SOUP-CSV"}
    assert expected in records


_NEW_COUNTS_TEXT = (
    "events_open events_running venues_open tabs_open lost_items_unclaimed "
    "complaints_open sla_overdue"
)
_NEW_COUNTS: tuple[str, ...] = tuple(_NEW_COUNTS_TEXT.split())


def _seed_operational(cli: Cli) -> None:
    """A working hill with exactly one problem of each new kind.

    RACE-01 is open today, RACE-02 is running today with one checked
    in; Summit House is open with one tab standing, while the North
    venue closed with tomorrow's reservation still live against it.
    One glove sits seventy days past retention, one critical
    complaint is past both SLA deadlines (a low praise report is
    not), and tomorrow's adaptive lesson has no guide yet.
    """
    seed_zone(cli)
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    today = day_offset(0)
    open_event(cli, starts_at=f"{today}T09:00", ends_at=f"{today}T12:00")
    add_event(cli, "RACE-02", starts_at=f"{today}T10:00", ends_at=f"{today}T13:00")
    assign_required(cli, "RACE-02")
    cli.ok("event", "status", "RACE-02", "open")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female", event="RACE-02")
    cli.ok("event", "check-in", "ENT-01", *flags(bib="11", at=f"{today}T08:15"))
    start_event(cli, "RACE-02")
    seed_venue(cli, zone="T-01", name="Summit House")
    seed_menu(cli)
    seed_item(cli)
    cli.ok("dining", "venue-update", "SUMMIT", "--status", "open")
    seed_tab(cli, opened_at=f"{today}T12:05")
    seed_venue(cli, "NORTH", zone="T-01", name="North Lodge", status="seasonal")
    seed_reservation(cli, venue="NORTH", starts_at=f"{day_offset(1)}T19:00")
    cli.ok("dining", "venue-update", "NORTH", "--status", "closed")
    seed_lost(
        cli,
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        zone="T-01",
        storage="Lost property bin 3",
        found_at=f"{day_offset(-100)}T10:00",
    )
    seed_feedback(cli, received_at=f"{day_offset(-2)}T09:00")
    seed_feedback(
        cli,
        "FB-02",
        kind="praise",
        severity="low",
        summary="Patrol helped our daughter",
        received_at=f"{day_offset(-2)}T09:00",
    )
    seed_access(cli, starts_at=f"{day_offset(1)}T09:00", ends_at=f"{day_offset(1)}T11:00")


def test_dashboard_counts_new_areas(cli: Cli) -> None:
    _seed_operational(cli)
    board = cli.ok("dashboard")
    expected = {
        "events_open": 1,
        "events_running": 1,
        "venues_open": 1,
        "tabs_open": 1,
        "lost_items_unclaimed": 1,
        "complaints_open": 1,
        "sla_overdue": 1,
    }
    assert {key: board[key] for key in expected} == expected


def test_metrics_gauges_new_areas(cli: Cli) -> None:
    _seed_operational(cli)
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["events_running"] == 1
    assert gauges["venues_open"] == 1
    assert gauges["complaints_open"] == 1
    code, out, err = cli.run("metrics", "--format", "prometheus")
    assert code == 0, err
    assert "ridgeward_events_running 1" in out
    assert "ridgeward_venues_open 1" in out
    assert "ridgeward_complaints_open 1" in out


def test_briefing_attention_exact(cli: Cli) -> None:
    _seed_operational(cli)
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 1
    assert payload["quiet"] is False
    assert payload["attention"] == [
        {
            "area": "events",
            "item": "RACE-02",
            "detail": "Event RACE-02 running in zone T-01 (1 confirmed, 1 checked in)",
        },
        {
            "area": "guest",
            "item": "FB-01",
            "detail": (
                f"complaint critical past its both SLA "
                f"(response due {day_offset(-2)}T11:00:00, "
                f"resolution due {day_offset(-1)}T09:00:00)"
            ),
        },
        {
            "area": "guest",
            "item": "LF-01",
            "detail": (
                f"glove in Lost property bin 3 at retention since {day_offset(-70)} (70d past)"
            ),
        },
        {
            "area": "guest",
            "item": "AC-01",
            "detail": (
                f"adaptive_lesson for Ben Osei starts {day_offset(1)}T09:00:00 "
                "with no guide assigned"
            ),
        },
        {
            "area": "dining",
            "item": "NORTH",
            "detail": "North Lodge is closed with 1 live reservations and 0 open tabs",
        },
    ]
    assert payload["attention_count"] == 5
    header = payload["header"]
    for key in _NEW_COUNTS:
        assert key in header, key
    assert header["events_running"] == 1
    assert header["venues_open"] == 1
    assert header["complaints_open"] == 1
    assert header["sla_overdue"] == 1
    board = cli.ok("dashboard")
    assert all(board[key] == value for key, value in header.items())


def test_new_areas_quiet_on_empty_database(cli: Cli) -> None:
    board = cli.ok("dashboard")
    assert {key: board[key] for key in _NEW_COUNTS} == dict.fromkeys(_NEW_COUNTS, 0)
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["events_running"] == 0
    assert gauges["venues_open"] == 0
    assert gauges["complaints_open"] == 0
    exit_code, payload, _ = cli.json("report", "briefing")
    assert exit_code == 0
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["header"]["events_running"] == 0
    assert payload["header"]["sla_overdue"] == 0
