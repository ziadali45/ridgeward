"""Cross-area integration: kids, spa, and fleet plumbing.

The three round-11 areas land with their own suites; this file
pins how their registers surface through exports and imports,
with the earned-status gates refusing fabrication: no live
enrolments, bookings, or work orders travel with a register row.
Fleet vehicles already travel as ``vehicles``; the workshop
registers beside them are the service schedules and licences.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import fleet_support
import kids_support
import spa_support
import transfer_support
from conftest import Cli, seeded_cli
from ridgeward import export_fields as ef

_FIELDS = {
    "kidsrooms": ef.KIDS_ROOM_FIELDS,
    "kidsprogrammes": ef.KIDS_PROGRAMME_FIELDS,
    "sparooms": ef.SPA_ROOM_FIELDS,
    "spatreatments": ef.SPA_TREATMENT_FIELDS,
    "spatherapists": ef.SPA_THERAPIST_FIELDS,
    "fleetservices": ef.FLEET_SERVICE_FIELDS,
    "fleetlicences": ef.FLEET_LICENCE_FIELDS,
}

# One seeded register row per kind, values in export-field order.
_VALUES: dict[str, tuple[object, ...]] = {
    "kidsrooms": ("CUBS", "Cubs Room", "LODGE", "preschool", 16, "closed", ""),
    "kidsprogrammes": ("FULL", "Full Day", "full_day", 10000, 36, 71, 540, 1020, 500, "active", ""),
    "sparooms": ("RM-01", "Room RM-01", "quiet", "treatment", 2, "closed", ""),
    "spatreatments": (
        "MASS60",
        "Treatment MASS60",
        "massage",
        60,
        9999,
        "massage",
        "pregnancy,hypertension",
        "active",
        "",
    ),
    "spatherapists": ("TH-01", "M-01", "massage,facial", 15, "active", ""),
    "fleetservices": (
        "SVC-OIL",
        "CAT-01",
        "engine_oil",
        250,
        None,
        2000,
        12000,
        None,
        "active",
        "",
    ),
    "fleetlicences": (
        "LIC-01",
        "M-01",
        "snowcat",
        "CAT-2025-001",
        "2025-01-01",
        "2027-12-31",
        "active",
        "",
    ),
}

_EXPECTED: dict[str, dict[str, object]] = {
    kind: dict(zip(_FIELDS[kind], values, strict=True)) for kind, values in _VALUES.items()
}


def _seed_registers(cli: Cli) -> None:
    """One register row per round-11 kind, all in starting states."""
    kids_support.seed_kids_base(cli)
    spa_support.seed_room(cli)
    spa_support.seed_treatment(cli)
    spa_support.seed_therapist(cli)
    fleet_support.seed_vehicle(cli, name="Big Cat")
    fleet_support.seed_schedule(cli)
    fleet_support.seed_licence(cli)


@pytest.fixture()
def registers(cli: Cli) -> Cli:
    """The round-11 register-seeded CLI every export/import test starts from."""
    return seeded_cli(cli, _seed_registers)


def test_kids_spa_fleet_exports_carry_exact_fields(registers: Cli) -> None:
    transfer_support.assert_exact_exports(registers, _EXPECTED)


def test_kids_spa_fleet_exports_empty_on_fresh_database(cli: Cli) -> None:
    transfer_support.assert_empty_exports(cli, _EXPECTED)


def test_kids_spa_fleet_imports_round_trip(registers: Cli, tmp_path: Path) -> None:
    patches: dict[str, dict[str, object]] = {
        "kidsrooms": {"code": "BEARS", "name": "Bears Room"},
        "kidsprogrammes": {"code": "HALF", "name": "Half Day"},
        "sparooms": {"code": "RM-02", "name": "Room RM-02"},
        "spatreatments": {"code": "FACIAL", "name": "Treatment FACIAL"},
        # A second therapist needs a second member: M-02 stands by.
        "spatherapists": {"code": "TH-02", "member_code": "M-02"},
        # A second active schedule needs its own kind on the vehicle.
        "fleetservices": {"code": "SVC-HYD", "kind": "hydraulics"},
        # A second licence needs its own vehicle kind for the member.
        "fleetlicences": {"code": "LIC-02", "vehicle_kind": "snowmobile"},
    }
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED, patches)


_GATE_REFUSALS = (
    ("kidsrooms", "open", "kids_room_status_not_importable"),
    ("kidsrooms", "maintenance", "kids_room_status_not_importable"),
    ("kidsprogrammes", "retired", "kids_programme_status_not_importable"),
    ("sparooms", "open", "spa_room_status_not_importable"),
    ("sparooms", "maintenance", "spa_room_status_not_importable"),
    ("sparooms", "retired", "spa_room_status_not_importable"),
    ("spatreatments", "retired", "spa_treatment_status_not_importable"),
    ("spatherapists", "leave", "spa_therapist_status_not_importable"),
    ("spatherapists", "retired", "spa_therapist_status_not_importable"),
    ("fleetservices", "retired", "fleet_service_status_not_importable"),
    ("fleetlicences", "revoked", "fleet_licence_status_not_importable"),
)


def test_earned_statuses_refuse_import(registers: Cli, tmp_path: Path) -> None:
    transfer_support.assert_gate_refusals(registers, tmp_path, _EXPECTED, _GATE_REFUSALS)


def test_live_work_never_imports(registers: Cli, tmp_path: Path) -> None:
    """Enrolments, bookings, and assignments are earned, not copies."""
    live_fields = {
        "kidsrooms": "live_enrolments",
        "kidsprogrammes": "live_enrolments",
        "sparooms": "live_bookings",
        "spatreatments": "live_bookings",
        "spatherapists": "live_bookings",
        "fleetservices": "state",
        "fleetlicences": "assignments",
    }
    for kind, field in live_fields.items():
        record = {**_EXPECTED[kind], "code": "LIVE-01", field: 1}
        transfer_support.assert_import_refused(
            registers, tmp_path, kind, record, f"live-{kind}.json", "unknown_field"
        )
    for kind in _EXPECTED:
        assert len(registers.ok("export", kind)["records"]) == 1, kind


def test_import_defaults_land_from_create_functions(registers: Cli, tmp_path: Path) -> None:
    rows: dict[str, dict[str, object]] = {
        "kidsprogrammes": {
            "code": "SHORT",
            "name": "Short Day",
            "kind": "half_day",
            "price_cents": 5000,
            "min_age_months": 36,
            "max_age_months": 71,
            "start_minute": 540,
            "end_minute": 780,
        },
        "spatreatments": {
            "code": "SCRUB",
            "name": "Scrub",
            "kind": "body",
            "duration_minutes": 45,
            "price_cents": 7000,
            "qualification": "body_wrap",
        },
        "spatherapists": {"code": "TH-09", "member_code": "M-02"},
        "fleetservices": {
            "code": "SVC-KM",
            "vehicle_code": "CAT-01",
            "kind": "track_tension",
            "interval_km": 500,
        },
    }
    by_code = transfer_support.import_defaults(registers, tmp_path, rows)
    assert by_code["kidsprogrammes"]["SHORT"]["status"] == "active"
    assert by_code["kidsprogrammes"]["SHORT"]["late_fee_cents"] == 0
    assert by_code["spatreatments"]["SCRUB"]["contraindications"] == ""
    assert by_code["spatreatments"]["SCRUB"]["status"] == "active"
    assert by_code["spatherapists"]["TH-09"]["qualifications"] == ""
    assert by_code["spatherapists"]["TH-09"]["turnaround_minutes"] == 15
    schedule = by_code["fleetservices"]["SVC-KM"]
    assert schedule["status"] == "active"
    # Baselines default to the vehicle's own meters at import.
    assert schedule["last_hours"] == 2000
    assert schedule["last_km"] == 12000
    assert schedule["last_on"] is None


def test_import_unknown_fields_and_missing_parents(registers: Cli, tmp_path: Path) -> None:
    cases = (
        ("kidsrooms", {"zone_code": "NOPE"}, "zone_not_found"),
        ("spatherapists", {"member_code": "NOPE"}, "member_not_found"),
        ("fleetservices", {"vehicle_code": "NOPE"}, "vehicle_not_found"),
        ("fleetlicences", {"member_code": "NOPE"}, "member_not_found"),
    )
    for index, (kind, patch, error) in enumerate(cases):
        record = {**_EXPECTED[kind], "code": f"ORPHAN-{index}", **patch}
        transfer_support.assert_import_refused(
            registers, tmp_path, kind, record, f"orphan{index}.json", error
        )
    bad = {**_EXPECTED["sparooms"], "code": "RM-X", "altitude_m": 2400}
    transfer_support.assert_import_refused(
        registers, tmp_path, "sparooms", bad, "bad-room.json", "unknown_field"
    )


def test_csv_export_headers_for_every_round11_kind(registers: Cli) -> None:
    """CSV headers are the export field tuples, in order, per kind."""
    headers = {kind: ",".join(fields) for kind, fields in _FIELDS.items()}
    transfer_support.assert_csv_headers(registers, headers)


def test_imported_registers_earn_their_next_states(registers: Cli, tmp_path: Path) -> None:
    """The gates refuse fabrication, not work: imported rows proceed."""
    patches: dict[str, dict[str, object]] = {
        "kidsrooms": {"code": "BEARS", "name": "Bears Room"},
        "sparooms": {"code": "POOL-09", "name": "Pool POOL-09", "zone": "wet", "kind": "pool"},
        "fleetservices": {"code": "SVC-HYD", "kind": "hydraulics"},
    }
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED, patches)
    # The imported kids room opens only with a lead carer present.
    kids_support.assign_carer(registers, room="BEARS")
    opened = registers.ok("kids", "room-status", "BEARS", "open", "--on", kids_support.DAY)
    assert opened["status"] == "open"
    # The imported pool opens only on an in-range water check.
    spa_support.water_check(registers, room="POOL-09")
    pool = spa_support.spa_ok(
        registers, "room-update", "POOL-09", "--status", "open", "--at", f"{spa_support.DAY}T08:05"
    )
    assert pool["status"] == "open"
    # The imported schedule completes and its baseline advances.
    done = fleet_support.ok(
        registers, "service-complete", "SVC-HYD", cost_cents="1000", done_on=fleet_support.TODAY
    )
    assert done["last_hours"] == 2000
    assert done["state"] == "ok"


def test_round11_registries_are_exact() -> None:
    """Kind registries grow by the seven round-11 kinds, in order."""
    from ridgeward import exports, transfer

    assert exports.EXPORT_KINDS[-18:-11] == tuple(_FIELDS)
    assert transfer.IMPORT_KINDS[-18:-11] == tuple(_FIELDS)
    assert len(exports.EXPORT_KINDS) == 70
    assert len(transfer.IMPORT_KINDS) == 54
    # Fleet vehicles keep their established kind; no alias appears.
    assert "vehicles" in exports.EXPORT_KINDS
    assert "fleetvehicles" not in exports.EXPORT_KINDS
    assert "fleetvehicles" not in transfer.IMPORT_KINDS


def test_round11_export_field_tuples_are_exact() -> None:
    """Field tuples are the import contract; pin every name in order."""
    texts = {
        "KIDS_ROOM_FIELDS": "code name zone_code age_band capacity status notes",
        "KIDS_PROGRAMME_FIELDS": (
            "code name kind price_cents min_age_months max_age_months "
            "start_minute end_minute late_fee_cents status notes"
        ),
        "SPA_ROOM_FIELDS": "code name zone kind capacity status notes",
        "SPA_TREATMENT_FIELDS": (
            "code name kind duration_minutes price_cents qualification "
            "contraindications status notes"
        ),
        "SPA_THERAPIST_FIELDS": "code member_code qualifications turnaround_minutes status notes",
        "FLEET_SERVICE_FIELDS": (
            "code vehicle_code kind interval_hours interval_km last_hours "
            "last_km last_on status notes"
        ),
        "FLEET_LICENCE_FIELDS": (
            "code member_code vehicle_kind licence_number issued_on expires_on status notes"
        ),
    }
    for name, text in texts.items():
        assert tuple(text.split()) == getattr(ef, name), name
