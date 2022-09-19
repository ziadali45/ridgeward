"""Cross-area integration: events, guest services, and dining plumbing.

The three round-09 areas land with their own suites; this file pins
how their registers surface through exports and imports (with the
earned-status gates refusing fabrication), the dashboard and metrics
counts, and the morning briefing attention list.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import transfer_support
from conftest import Cli, flags, seed_member, seed_zone
from dining_support import seed_item, seed_menu, seed_venue
from event_support import add_event, assign_required
from guest_support import seed_group, seed_lost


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


@pytest.fixture()
def registers(cli: Cli) -> Cli:
    """The register-seeded CLI every export/import test starts from."""
    _seed_registers(cli)
    return cli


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


def test_register_exports_carry_exact_fields(registers: Cli) -> None:
    transfer_support.assert_exact_exports(registers, _EXPECTED_EXPORTS)


def test_register_exports_empty_on_fresh_database(cli: Cli) -> None:
    transfer_support.assert_empty_exports(cli, _EXPECTED_EXPORTS)


def test_register_imports_round_trip(registers: Cli, tmp_path: Path) -> None:
    patches: dict[str, dict[str, object]] = {
        "events": {"code": "RACE-02"},
        # Seasonal imports exactly as recorded, like closed.
        "venues": {"code": "NORTH", "status": "seasonal"},
        # An 86'd item imports 86'd; availability is not earned.
        "menuitems": {"code": "SOUP-2", "available": False},
        "lostitems": {"code": "LF-02"},
        "groups": {"code": "GRP-02"},
    }
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED_EXPORTS, patches)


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


def test_earned_statuses_refuse_import(registers: Cli, tmp_path: Path) -> None:
    transfer_support.assert_gate_refusals(registers, tmp_path, _EXPECTED_EXPORTS, _GATE_REFUSALS)


def test_import_defaults_land_from_create_functions(registers: Cli, tmp_path: Path) -> None:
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
    by_code = transfer_support.import_defaults(registers, tmp_path, rows)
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


def test_import_unknown_fields_and_missing_parents(registers: Cli, tmp_path: Path) -> None:
    bad = {**_EXPECTED_EXPORTS["venues"], "code": "HUT-10", "altitude_m": 2400}
    refused = transfer_support.assert_import_refused(
        registers, tmp_path, "venues", bad, "bad-venue.json"
    )
    assert refused["failed_count"] == 1
    orphan = {**_EXPECTED_EXPORTS["menuitems"], "code": "TEA-10", "menu_code": "NOPE"}
    transfer_support.assert_import_refused(
        registers, tmp_path, "menuitems", orphan, "orphan.json", "menu_not_found"
    )
    stray = {**_EXPECTED_EXPORTS["events"], "code": "RACE-10", "zone_code": "NOPE"}
    transfer_support.assert_import_refused(
        registers, tmp_path, "events", stray, "stray.json", "zone_not_found"
    )


def test_menu_item_csv_round_trip(registers: Cli, tmp_path: Path) -> None:
    code, out, err = registers.run("export", "menuitems", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,menu_code,name,category,price_cents,allergens,dietary,available,prep_minutes,notes"
    )
    csv_path = tmp_path / "menuitems.csv"
    csv_path.write_text(f"{header}\n{row.replace('SOUP', 'SOUP-CSV')}\n", encoding="utf-8")
    result = registers.ok("import", "menuitems", str(csv_path), "--format", "csv")
    assert result["imported"] == ["SOUP-CSV"]
    records = registers.ok("export", "menuitems")["records"]
    expected = {**_EXPECTED_EXPORTS["menuitems"], "code": "SOUP-CSV", "name": "Item SOUP-CSV"}
    assert expected in records


def test_imported_registers_earn_their_next_states(registers: Cli, tmp_path: Path) -> None:
    """The gates refuse fabrication, not work: imported rows proceed."""
    patches: dict[str, dict[str, object]] = {
        "events": {"code": "RACE-02"},
        "venues": {"code": "NORTH", "status": "seasonal"},
        "menuitems": {"code": "SOUP-2"},
        "lostitems": {"code": "LF-02"},
        "groups": {"code": "GRP-02", "chaperone_count": 3},
    }
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED_EXPORTS, patches)
    # The imported event opens once its required officials stand.
    assign_required(registers, "RACE-02")
    opened = registers.ok("event", "status", "RACE-02", "open")
    assert opened["status"] == "open"
    # The imported venue opens on the available item already served
    # at its sibling menu's venue once its own menu carries one.
    seed_menu(registers, "NORTH-LUNCH", venue="NORTH", service="lunch")
    seed_item(registers, "PIE", menu="NORTH-LUNCH", category="main", price_cents="1800")
    venue = registers.ok("dining", "venue-update", "NORTH", "--status", "open")
    assert venue["status"] == "open"
    # The imported lost phone claims against its exported detail.
    claimed = registers.ok(
        "guest",
        "lost-claim",
        "LF-02",
        *flags(claimant="Ana Rey", proof="Lock screen shows a red gondola", at="2026-01-03T09:00"),
    )
    assert claimed["status"] == "claimed"
    # The imported group confirms with its chaperone ratio met.
    confirmed = registers.ok("guest", "group-advance", "GRP-02", "confirmed")
    assert confirmed["status"] == "confirmed"


def test_csv_export_headers_for_every_round09_kind(registers: Cli) -> None:
    """CSV headers are the export field tuples, in order, per kind."""
    headers = {
        "events": (
            "code,name,kind,zone_code,starts_at,ends_at,entry_fee_cents,capacity,"
            "status,course_name,course_length_m,course_vertical_m,"
            "protest_window_minutes,notes"
        ),
        "venues": "code,name,kind,zone_code,seats,status,notes",
        "lostitems": (
            "code,kind,description,distinguishing_detail,zone_code,found_at,"
            "finder_name,storage_location,estimated_value_cents,retention_days,"
            "status,notes"
        ),
        "groups": (
            "code,kind,name,contact_name,visit_on,duration_hours,headcount,"
            "chaperone_count,lunch_per_person_cents,equipment_per_person_cents,"
            "status,notes"
        ),
    }
    for kind, header in headers.items():
        code, out, err = registers.run("export", kind, "--format", "csv")
        assert code == 0, (kind, err)
        lines = out.strip().splitlines()
        assert lines[0] == header, kind
        assert len(lines) == 2, kind


def test_menu_item_sets_import_as_json_lists(registers: Cli, tmp_path: Path) -> None:
    """Allergen and dietary sets accept JSON lists as well as commas."""
    record = {
        **_EXPECTED_EXPORTS["menuitems"],
        "code": "SALAD-2",
        "name": "Summit Salad",
        "category": "starter",
        "allergens": ["sesame", "soy"],
        "dietary": ["vegan", "gluten_free"],
        "available": "false",
    }
    payload = transfer_support.assert_import_accepted(
        registers, tmp_path, "menuitems", record, "salad.json"
    )
    assert payload["imported"] == ["SALAD-2"]
    exported = {row["code"]: row for row in registers.ok("export", "menuitems")["records"]}
    assert exported["SALAD-2"]["allergens"] == "soy,sesame"
    assert exported["SALAD-2"]["dietary"] == "vegan,gluten_free"
    assert exported["SALAD-2"]["available"] is False
    # A set member outside the vocabulary refuses in the create call.
    bad = {**record, "code": "SALAD-3", "allergens": ["peanut", "moon_dust"]}
    transfer_support.assert_import_refused(
        registers, tmp_path, "menuitems", bad, "bad-salad.json", "invalid_choice"
    )


def test_event_import_shape_refusals(registers: Cli, tmp_path: Path) -> None:
    """Course shape and window order refuse exactly as hand entry."""
    cases = (
        ({"code": "RACE-20", "course_length_m": None}, "course_incomplete"),
        ({"code": "RACE-21", "course_name": "", "course_vertical_m": 320}, "course_incomplete"),
        ({"code": "RACE-22", "ends_at": "2026-02-14T08:00:00"}, "event_ends_before_start"),
        ({"code": "RACE-23", "capacity": 0}, "out_of_range"),
        ({"code": "RACE-24", "entry_fee_cents": -5}, "out_of_range"),
    )
    for index, (patch, error) in enumerate(cases):
        record = {**_EXPECTED_EXPORTS["events"], **patch}
        transfer_support.assert_import_refused(
            registers, tmp_path, "events", record, f"shape{index}.json", error
        )
    assert len(registers.ok("export", "events")["records"]) == 1


def test_imported_group_pricing_and_ratio_gate(registers: Cli, tmp_path: Path) -> None:
    """Bundle pricing recomputes on import; confirmation stays earned."""
    record = {
        **_EXPECTED_EXPORTS["groups"],
        "code": "GRP-20",
        "headcount": 50,
        "chaperone_count": 4,
    }
    payload = transfer_support.assert_import_accepted(
        registers, tmp_path, "groups", record, "group20.json"
    )
    assert payload["imported"] == ["GRP-20"]
    shown = registers.ok("guest", "group-show", "GRP-20")
    assert shown["required_chaperones"] == 5
    assert shown["chaperone_shortfall"] == 1
    assert shown["subtotal_cents"] == 100000
    assert shown["discount_pct"] == 10
    assert shown["discount_cents"] == 10000
    assert shown["total_cents"] == 90000
    assert (
        registers.error("guest", "group-advance", "GRP-20", "confirmed")
        == "chaperone_ratio_not_met"
    )
    registers.ok("guest", "group-update", "GRP-20", *flags(chaperone_count="5"))
    assert registers.ok("guest", "group-advance", "GRP-20", "confirmed")["status"] == "confirmed"


def test_imported_lost_item_value_and_retention(registers: Cli, tmp_path: Path) -> None:
    """Estimated value makes a glove valuable; retention dates exact."""
    record = {
        **_EXPECTED_EXPORTS["lostitems"],
        "code": "LF-20",
        "kind": "glove",
        "description": "Heated glove, left hand",
        "distinguishing_detail": "Battery light taped over",
        "estimated_value_cents": 15000,
        "retention_days": 45,
    }
    payload = transfer_support.assert_import_accepted(
        registers, tmp_path, "lostitems", record, "glove20.json"
    )
    assert payload["imported"] == ["LF-20"]
    shown = registers.ok("guest", "lost-show", "LF-20", "--as-of", "2026-02-15")
    assert shown["valuable"] is True
    assert shown["retention_until"] == "2026-02-15"
    assert shown["dispose_eligible"] is True
    assert shown["days_past_retention"] == 0


def test_export_and_import_kind_registries_are_exact() -> None:
    """The shared kind lists carry every area exactly once, in order."""
    from ridgeward import exports, transfer

    export_text = (
        "members zones equipment certifications teams patients courses materials "
        "stations vehicles volunteers signs invoices alerts permits bulletins "
        "requirements assets segments features debriefs actions standdowns "
        "checkins repairs lessons exposure errors snowguns snowsources snowruns "
        "facilities workorders contractors dogs deployments lifts instructors "
        "lessonproducts rentalitems ticketproducts gates events venues menuitems "
        "lostitems groups"
    )
    assert tuple(export_text.split()) == exports.EXPORT_KINDS
    import_text = (
        "members zones equipment teams courses stations vehicles volunteers "
        "requirements assets segments features checkins standdowns actions "
        "snowguns snowsources facilities contractors dogs gates instructors "
        "lessonproducts lifts rentalitems ticketproducts events groups "
        "lostitems menuitems venues"
    )
    assert tuple(import_text.split()) == transfer.IMPORT_KINDS
    # Workflow outcomes export for the record but never import back:
    # bulletins, debriefs, repairs, lessons, exposure, errors, snow
    # runs, work orders, and deployments stay out of the import list.
    for kind in (
        "bulletins",
        "debriefs",
        "repairs",
        "lessons",
        "exposure",
        "errors",
        "snowruns",
        "workorders",
        "deployments",
    ):
        assert kind in exports.EXPORT_KINDS, kind
        assert kind not in transfer.IMPORT_KINDS, kind
    # Every round-09 register kind is on both sides of the contract.
    for kind in ("events", "venues", "menuitems", "lostitems", "groups"):
        assert kind in exports.EXPORT_KINDS, kind
        assert kind in transfer.IMPORT_KINDS, kind


def test_round09_export_field_tuples_are_exact() -> None:
    """Field tuples are the import contract; pin every name in order."""
    from ridgeward import exports

    texts = {
        "EVENT_FIELDS": (
            "code name kind zone_code starts_at ends_at entry_fee_cents capacity "
            "status course_name course_length_m course_vertical_m "
            "protest_window_minutes notes"
        ),
        "VENUE_FIELDS": "code name kind zone_code seats status notes",
        "MENU_ITEM_FIELDS": (
            "code menu_code name category price_cents allergens dietary available "
            "prep_minutes notes"
        ),
        "LOST_ITEM_FIELDS": (
            "code kind description distinguishing_detail zone_code found_at "
            "finder_name storage_location estimated_value_cents retention_days "
            "status notes"
        ),
        "GROUP_FIELDS": (
            "code kind name contact_name visit_on duration_hours headcount "
            "chaperone_count lunch_per_person_cents equipment_per_person_cents "
            "status notes"
        ),
    }
    for name, text in texts.items():
        assert getattr(exports, name) == tuple(text.split()), name
    assert len(exports.EXPORT_KINDS) == 47
    assert len(exports.EVENT_FIELDS) == 14
    assert len(exports.VENUE_FIELDS) == 7
    assert len(exports.MENU_ITEM_FIELDS) == 10
    assert len(exports.LOST_ITEM_FIELDS) == 12
    assert len(exports.GROUP_FIELDS) == 12
    assert exports.EVENT_FIELDS[0] == "code"
    assert exports.GROUP_FIELDS[-1] == "notes"
    assert exports.MENU_ITEM_FIELDS[7] == "available"
    assert exports.LOST_ITEM_FIELDS[3] == "distinguishing_detail"
    assert exports.VENUE_FIELDS[5] == "status"
    assert exports.EVENT_FIELDS[8] == "status"
    assert exports.EVENT_FIELDS[12] == "protest_window_minutes"
    assert exports.MENU_ITEM_FIELDS[1] == "menu_code"
    assert exports.MENU_ITEM_FIELDS[5] == "allergens"
    assert exports.MENU_ITEM_FIELDS[6] == "dietary"
    assert exports.LOST_ITEM_FIELDS[10] == "status"
    assert exports.LOST_ITEM_FIELDS[9] == "retention_days"
    assert exports.GROUP_FIELDS[10] == "status"
    assert exports.GROUP_FIELDS[5] == "duration_hours"
    assert exports.VENUE_FIELDS[4] == "seats"
    assert exports.VENUE_FIELDS[3] == "zone_code"
    assert "distinguishing_detail" not in exports.GROUP_FIELDS
    assert "available" not in exports.EVENT_FIELDS
    assert "seats" not in exports.MENU_ITEM_FIELDS
    assert "capacity" not in exports.VENUE_FIELDS
