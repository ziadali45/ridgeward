"""Cross-area integration: lifts, ski school, and ticketing plumbing.

The three round-08 areas land with their own suites; this file pins
how their registers surface through exports and imports, with the
earned-status gates refusing fabrication exactly as round 07 did.
"""

from __future__ import annotations

from pathlib import Path

from conftest import Cli, flags, seed_member, seed_zone, write_json
from lift_support import seed_lift
from school_support import seed_instructor, seed_item
from school_support import seed_product as seed_lesson_product
from ticketing_support import seed_gate
from ticketing_support import seed_product as seed_ticket_product


def _seed(cli: Cli) -> None:
    """One register row per round-08 kind, plus zone and two members.

    M-02 teaches nobody yet, so the instructor round-trip can land
    on a member who exists and is active, as import requires.
    """
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    seed_lift(cli)
    seed_instructor(cli)
    seed_lesson_product(cli)
    seed_item(cli)
    seed_ticket_product(cli)
    seed_gate(cli, zone="T-01")


_EXPECTED_EXPORTS: dict[str, dict[str, object]] = {
    "lifts": {
        "code": "LIFT-01",
        "zone_code": "T-01",
        "name": "Lift LIFT-01",
        "kind": "chairlift",
        "status": "standby",
        "capacity_per_hour": 2400,
        "length_m": 1800,
        "vertical_m": 450,
        "carriers": 90,
        "wind_limit_kmh": 55,
        "installed_on": "2015-06-01",
        "notes": "",
    },
    "instructors": {
        "code": "INS-01",
        "member_code": "M-01",
        "cert_level": "level3",
        "languages": "en,de",
        "disciplines": "ski,snowboard",
        "status": "active",
        "notes": "",
    },
    "lessonproducts": {
        "code": "GRP-01",
        "name": "Product GRP-01",
        "kind": "group",
        "discipline": "ski",
        "duration_minutes": 120,
        "max_students": 6,
        "price_cents": 4500,
        "cancel_fee_pct": 50,
        "status": "active",
        "notes": "",
    },
    "rentalitems": {
        "code": "SKI-01",
        "kind": "skis",
        "size": "170cm",
        "status": "available",
        "daily_rate_cents": 2500,
        "notes": "",
    },
    "ticketproducts": {
        "code": "DAY-ADULT",
        "name": "Product DAY-ADULT",
        "kind": "day",
        "validity_days": 1,
        "points": None,
        "price_cents": 8000,
        "age_band": "adult",
        "min_age": 18,
        "max_age": 64,
        "zone_code": None,
        "refund_cutoff_on": None,
        "status": "active",
        "notes": "",
    },
    "gates": {
        "code": "GATE-01",
        "zone_code": "T-01",
        "name": "Gate GATE-01",
        "points_cost": 2,
        "duplicate_window_minutes": 5,
        "status": "open",
        "notes": "",
    },
}


def test_register_exports_carry_exact_fields(cli: Cli) -> None:
    _seed(cli)
    for kind, record in _EXPECTED_EXPORTS.items():
        payload = cli.ok("export", kind)
        assert payload == {"kind": kind, "records": [record]}, kind


def test_register_exports_empty_on_fresh_database(cli: Cli) -> None:
    for kind in _EXPECTED_EXPORTS:
        assert cli.ok("export", kind) == {"kind": kind, "records": []}, kind


def _import(cli: Cli, tmp_path: Path, kind: str, record: dict[str, object], name: str) -> object:
    path = write_json(tmp_path, name, {"kind": kind, "records": [record]})
    return cli.json("import", kind, str(path))


def test_register_imports_round_trip(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    patches: dict[str, dict[str, object]] = {
        "lifts": {"code": "LIFT-02"},
        "instructors": {"code": "INS-02", "member_code": "M-02"},
        "lessonproducts": {"code": "GRP-02"},
        "rentalitems": {"code": "SKI-02"},
        "ticketproducts": {"code": "DAY-ADULT-2"},
        "gates": {"code": "GATE-02", "status": "closed"},
    }
    for kind, patch in patches.items():
        record = {**_EXPECTED_EXPORTS[kind], **patch}
        exit_code, payload, err = _import(cli, tmp_path, kind, record, f"{kind}.json")
        assert exit_code == 0, (kind, err)
        assert payload["imported"] == [patch["code"]], kind
        assert payload["failed_count"] == 0, kind
        # The imported register reads back exactly as exported,
        # closed gate included: no status was coerced on the way in.
        exported = cli.ok("export", kind)["records"]
        assert record in exported, kind


_GATE_REFUSALS = (
    ("lifts", "operating", "lift_status_not_importable"),
    ("lifts", "maintenance", "lift_status_not_importable"),
    ("lifts", "closed", "lift_status_not_importable"),
    ("lifts", "retired", "lift_status_not_importable"),
    ("instructors", "on_leave", "instructor_status_not_importable"),
    ("instructors", "inactive", "instructor_status_not_importable"),
    ("instructors", "retired", "instructor_status_not_importable"),
    ("lessonproducts", "retired", "lesson_product_status_not_importable"),
    ("rentalitems", "rented", "rental_item_status_not_importable"),
    ("rentalitems", "maintenance", "rental_item_status_not_importable"),
    ("rentalitems", "retired", "rental_item_status_not_importable"),
    ("ticketproducts", "retired", "ticket_product_status_not_importable"),
)


def test_earned_statuses_refuse_import(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    for index, (kind, status, code) in enumerate(_GATE_REFUSALS):
        record = {**_EXPECTED_EXPORTS[kind], "code": f"X-{index:02d}", "status": status}
        if kind == "instructors":
            record["member_code"] = "M-02"
        exit_code, payload, _ = _import(cli, tmp_path, kind, record, f"bad{index}.json")
        assert exit_code == 1, (kind, status)
        assert payload["imported_count"] == 0, (kind, status)
        assert payload["failures"][0]["error"] == code, (kind, status)
    # Nothing landed behind the refusals.
    for kind in _EXPECTED_EXPORTS:
        assert len(cli.ok("export", kind)["records"]) == 1, kind


def test_instructor_import_needs_existing_active_member(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    cli.ok("member", "add", "M-03", *flags(name="Member M-03", role="patroller", status="inactive"))
    cases = (("NOPE-01", "member_not_found"), ("M-03", "member_not_active"))
    for index, (member_code, code) in enumerate(cases):
        record = {**_EXPECTED_EXPORTS["instructors"], "code": f"INS-9{index}"}
        record["member_code"] = member_code
        exit_code, payload, _ = _import(cli, tmp_path, "instructors", record, f"m{index}.json")
        assert exit_code == 1, member_code
        assert payload["failures"][0]["error"] == code, member_code


def test_import_defaults_and_product_shapes(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    # Hand-written rows may omit status and defaulted numbers; the
    # create function's own defaults land, nothing is invented here.
    rows: dict[str, dict[str, object]] = {
        "lifts": {
            "code": "LIFT-09",
            "zone_code": "T-01",
            "name": "Summit T-Bar",
            "kind": "tbar",
            "capacity_per_hour": 900,
            "length_m": 700,
            "vertical_m": 180,
            "carriers": 40,
        },
        "lessonproducts": {
            "code": "PRV-09",
            "name": "Private Hour",
            "kind": "private",
            "discipline": "snowboard",
            "duration_minutes": 60,
            "max_students": 1,
            "price_cents": 12000,
        },
        "ticketproducts": {
            "code": "POINTS20",
            "name": "Twenty Points",
            "kind": "points",
            "validity_days": 90,
            "points": 20,
            "price_cents": 20000,
        },
        "gates": {"code": "GATE-09", "zone_code": "T-01", "name": "Summit Gate"},
    }
    for kind, record in rows.items():
        exit_code, payload, err = _import(cli, tmp_path, kind, record, f"d-{kind}.json")
        assert exit_code == 0, (kind, err)
        assert payload["imported"] == [record["code"]], kind
    by_code = {
        kind: {row["code"]: row for row in cli.ok("export", kind)["records"]} for kind in rows
    }
    assert by_code["lifts"]["LIFT-09"]["status"] == "standby"
    assert by_code["lifts"]["LIFT-09"]["wind_limit_kmh"] == 60
    assert by_code["lessonproducts"]["PRV-09"]["cancel_fee_pct"] == 50
    assert by_code["ticketproducts"]["POINTS20"]["points"] == 20
    assert by_code["ticketproducts"]["POINTS20"]["age_band"] == "adult"
    assert by_code["ticketproducts"]["POINTS20"]["min_age"] == 18
    assert by_code["ticketproducts"]["POINTS20"]["max_age"] == 64
    assert by_code["gates"]["GATE-09"]["points_cost"] == 1
    assert by_code["gates"]["GATE-09"]["duplicate_window_minutes"] == 5
    assert by_code["gates"]["GATE-09"]["status"] == "open"
    # A season product without its refund cutoff refuses in the
    # create function, and points on a day product refuse too.
    season = {
        "code": "SEASON-09",
        "name": "Season",
        "kind": "season",
        "validity_days": 120,
        "price_cents": 90000,
    }
    exit_code, payload, _ = _import(cli, tmp_path, "ticketproducts", season, "season.json")
    assert exit_code == 1
    assert payload["failures"][0]["error"] == "missing_field"
    day_points = {**_EXPECTED_EXPORTS["ticketproducts"], "code": "DAY-P", "points": 5}
    exit_code, payload, _ = _import(cli, tmp_path, "ticketproducts", day_points, "dayp.json")
    assert exit_code == 1
    assert payload["failures"][0]["error"] == "points_not_allowed"


def test_import_unknown_fields_and_csv_round_trip(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    bad = {**_EXPECTED_EXPORTS["gates"], "code": "GATE-10", "altitude_m": 2400}
    exit_code, payload, _ = _import(cli, tmp_path, "gates", bad, "bad-gate.json")
    assert exit_code == 1
    assert payload["failed_count"] == 1
    # The ticket-product CSV carries empty points/zone/cutoff cells;
    # importing it back must keep them empty, not coerce defaults.
    code, out, err = cli.run("export", "ticketproducts", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,name,kind,validity_days,points,price_cents,age_band,min_age,"
        "max_age,zone_code,refund_cutoff_on,status,notes"
    )
    csv_path = tmp_path / "ticketproducts.csv"
    csv_path.write_text(f"{header}\n{row.replace('DAY-ADULT', 'DAY-CSV')}\n", encoding="utf-8")
    result = cli.ok("import", "ticketproducts", str(csv_path), "--format", "csv")
    assert result["imported"] == ["DAY-CSV"]
    records = cli.ok("export", "ticketproducts")["records"]
    assert {
        **_EXPECTED_EXPORTS["ticketproducts"],
        "code": "DAY-CSV",
        "name": "Product DAY-CSV",
    } in records
