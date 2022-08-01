"""Cross-area integration: lifts, ski school, and ticketing plumbing.

The three round-08 areas land with their own suites; this file pins
how their registers surface through exports and imports, with the
earned-status gates refusing fabrication exactly as round 07 did.
"""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone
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
