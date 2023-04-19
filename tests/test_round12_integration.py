"""Lodge, banquet, and loyalty registers on export/import surfaces."""

from __future__ import annotations

from pathlib import Path

import pytest

import banquet_support
import lodge_support
import loyalty_support
import transfer_support
from conftest import Cli, seed_member, seeded_cli
from ridgeward import export_fields as ef

_FIELDS = {
    "lodgeproperties": ef.LODGE_PROPERTY_FIELDS,
    "lodgeroomtypes": ef.LODGE_ROOM_TYPE_FIELDS,
    "lodgerooms": ef.LODGE_ROOM_FIELDS,
    "lodgeseasons": ef.LODGE_SEASON_FIELDS,
    "banquetspaces": ef.BANQUET_SPACE_FIELDS,
    "banquetpackages": ef.BANQUET_PACKAGE_FIELDS,
    "banquetcoordinators": ef.BANQUET_COORDINATOR_FIELDS,
    "loyaltytiers": ef.LOYALTY_TIER_FIELDS,
    "loyaltymembers": ef.LOYALTY_MEMBER_FIELDS,
    "loyaltyrewards": ef.LOYALTY_REWARD_FIELDS,
    "loyaltycampaigns": ef.LOYALTY_CAMPAIGN_FIELDS,
}
_VALUES: dict[str, tuple[object, ...]] = {
    "lodgeproperties": ("PROP-01", "Alpine Lodge PROP-01", "lodge", "open", ""),
    "lodgeroomtypes": ("DBL", "PROP-01", "Queen Double DBL", 2, 9999, "queen", "active", ""),
    "lodgerooms": ("RM-101", "PROP-01", "DBL", 1, "ensuite,mountain_view", "dirty", ""),
    "lodgeseasons": ("PEAK", "DBL", "Peak PEAK", "2026-01-11", "2026-01-11", 15000, ""),
    "banquetspaces": (
        "HALL-01",
        "Space HALL-01",
        "ballroom",
        200,
        300,
        250,
        160,
        250000,
        "closed",
        "",
    ),
    "banquetpackages": (
        "PKG-01",
        "Package PKG-01",
        "wedding",
        12345,
        50,
        "ceremony,catering,bar,cake",
        "active",
        "",
    ),
    "banquetcoordinators": ("CO-01", "M-01", "weddings,vendors,timeline", "active", ""),
    "loyaltytiers": ("BASE", "Tier BASE", 0, 10000, "", "active", ""),
    "loyaltymembers": ("ANA", "Ana Rey", "ana@example.com", None, "2026-01-01", "active", ""),
    "loyaltyrewards": ("DAY-PASS", "Reward DAY-PASS", "lift_ticket", 300, 8000, None, "active", ""),
    "loyaltycampaigns": (
        "DOUBLE-JAN",
        "Campaign DOUBLE-JAN",
        None,
        20000,
        "2026-01-01",
        "2026-01-31",
        "active",
        "",
    ),
}
_EXPECTED = {
    kind: dict(zip(_FIELDS[kind], values, strict=True)) for kind, values in _VALUES.items()
}


def _seed_registers(cli: Cli) -> None:
    lodge_support.seed_property(cli)
    lodge_support.seed_room_type(cli)
    lodge_support.seed_room(cli)
    lodge_support.seed_season(cli)
    seed_member(cli, certs=())
    seed_member(cli, "M-02", certs=())
    banquet_support.seed_coordinator(cli)
    banquet_support.seed_space(cli)
    banquet_support.seed_package(cli)
    loyalty_support.seed_tier(cli)
    loyalty_support.seed_member_account(cli)
    loyalty_support.seed_reward(cli)
    loyalty_support.seed_campaign(cli)


@pytest.fixture()
def registers(cli: Cli) -> Cli:
    return seeded_cli(cli, _seed_registers)


def test_exports_exact(registers: Cli) -> None:
    transfer_support.assert_exact_exports(registers, _EXPECTED)
    headers = {kind: ",".join(fields) for kind, fields in _FIELDS.items()}
    transfer_support.assert_csv_headers(registers, headers)


def test_exports_empty_on_fresh_database(cli: Cli) -> None:
    transfer_support.assert_empty_exports(cli, _EXPECTED)


def test_imports_round_trip(registers: Cli, tmp_path: Path) -> None:
    patches: dict[str, dict[str, object]] = {
        "lodgeproperties": {"code": "PROP-02"},
        "lodgeroomtypes": {"code": "TWN"},
        "lodgerooms": {"code": "RM-103"},
        "lodgeseasons": {"code": "LOW", "starts_on": "2026-02-01", "ends_on": "2026-02-02"},
        "banquetspaces": {"code": "HALL-02"},
        "banquetpackages": {"code": "PKG-02"},
        "banquetcoordinators": {"code": "CO-02", "member_code": "M-02"},
        "loyaltytiers": {"code": "SILVER", "threshold_points": 500},
        "loyaltymembers": {"code": "BEN", "email": "ben@example.com"},
        "loyaltyrewards": {"code": "RENTAL", "kind": "rental", "min_tier_code": "BASE"},
        "loyaltycampaigns": {
            "code": "DOUBLE-FEB",
            "starts_on": "2026-02-01",
            "ends_on": "2026-02-28",
        },
    }
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED, patches)


_GATES = tuple(
    (kind, status, f"{prefix}_status_not_importable")
    for kind, prefix, statuses in (
        ("lodgeproperties", "lodge_property", ("closed", "maintenance", "retired")),
        ("lodgeroomtypes", "lodge_room_type", ("retired",)),
        (
            "lodgerooms",
            "lodge_room",
            ("ready", "occupied", "maintenance", "out_of_service", "retired"),
        ),
        ("banquetspaces", "banquet_space", ("open", "maintenance", "retired")),
        ("banquetpackages", "banquet_package", ("retired",)),
        ("banquetcoordinators", "banquet_coordinator", ("leave", "retired")),
        ("loyaltytiers", "loyalty_tier", ("retired",)),
        ("loyaltymembers", "loyalty_member", ("suspended", "closed")),
        ("loyaltyrewards", "loyalty_reward", ("retired",)),
        ("loyaltycampaigns", "loyalty_campaign", ("cancelled",)),
    )
    for status in statuses
)


def test_earned_statuses_refuse_import(registers: Cli, tmp_path: Path) -> None:
    transfer_support.assert_gate_refusals(registers, tmp_path, _EXPECTED, _GATES)


def test_live_work_never_imports(registers: Cli, tmp_path: Path) -> None:
    live = {
        "lodgeproperties": "live_reservations",
        "lodgeroomtypes": "live_reservations",
        "lodgerooms": "current_reservation",
        "lodgeseasons": "days",
        "banquetspaces": "live_bookings",
        "banquetpackages": "live_bookings",
        "banquetcoordinators": "live_bookings",
        "loyaltytiers": "gated_rewards",
        "loyaltymembers": "balance_points",
        "loyaltyrewards": "redemptions_count",
        "loyaltycampaigns": "earns_count",
    }
    for kind, field in live.items():
        record = {**_EXPECTED[kind], "code": "LIVE-01", field: 1}
        transfer_support.assert_import_refused(
            registers, tmp_path, kind, record, f"live-{kind}.json", "unknown_field"
        )


def test_import_defaults_and_missing_parents(registers: Cli, tmp_path: Path) -> None:
    rows: dict[str, dict[str, object]] = {
        "lodgeproperties": {"code": "PROP-09", "name": "Annex", "kind": "hotel"},
        "banquetpackages": {
            "code": "PKG-09",
            "name": "Gala",
            "kind": "gala",
            "per_head_cents": 9000,
            "minimum_guests": 20,
        },
        "loyaltytiers": {
            "code": "GOLD",
            "name": "Gold",
            "threshold_points": 2000,
            "earn_multiplier_bps": 15000,
        },
        "loyaltymembers": {"code": "CY", "name": "Cy Doe", "email": "cy@example.com"},
    }
    by_code = transfer_support.import_defaults(registers, tmp_path, rows)
    assert by_code["lodgeproperties"]["PROP-09"]["status"] == "open"
    assert by_code["banquetpackages"]["PKG-09"]["inclusions"] == ""
    assert by_code["loyaltytiers"]["GOLD"]["benefits"] == ""
    assert by_code["loyaltymembers"]["CY"]["pass_code"] is None
    assert by_code["loyaltymembers"]["CY"]["status"] == "active"
    cases = (
        ("lodgeroomtypes", {"property_code": "NOPE"}, "property_not_found"),
        ("lodgeseasons", {"room_type_code": "NOPE"}, "room_type_not_found"),
        ("lodgerooms", {"property_code": "NOPE"}, None),
        ("banquetcoordinators", {"member_code": "NOPE"}, None),
        ("loyaltyrewards", {"min_tier_code": "NOPE"}, None),
    )
    for index, (kind, patch, error) in enumerate(cases):
        record = {**_EXPECTED[kind], "code": f"ORPHAN-{index}", **patch}
        transfer_support.assert_import_refused(
            registers, tmp_path, kind, record, f"orphan{index}.json", error
        )


def test_registries_and_field_tuples_are_exact() -> None:
    from ridgeward import exports, transfer

    assert exports.EXPORT_KINDS[-11:] == tuple(_FIELDS)
    assert transfer.IMPORT_KINDS[-11:] == tuple(_FIELDS)
    assert len(exports.EXPORT_KINDS) == 70
    assert len(transfer.IMPORT_KINDS) == 54
    texts = {
        "LODGE_PROPERTY_FIELDS": "code name kind status notes",
        "LODGE_ROOM_TYPE_FIELDS": (
            "code property_code name capacity base_rate_cents bed_kind status notes"
        ),
        "LODGE_ROOM_FIELDS": "code property_code room_type_code floor features status notes",
        "LODGE_SEASON_FIELDS": "code room_type_code name starts_on ends_on multiplier_bps notes",
        "BANQUET_SPACE_FIELDS": (
            "code name kind seated_capacity standing_capacity theatre_capacity "
            "cabaret_capacity rental_cents status notes"
        ),
        "BANQUET_PACKAGE_FIELDS": (
            "code name kind per_head_cents minimum_guests inclusions status notes"
        ),
        "BANQUET_COORDINATOR_FIELDS": "code member_code specialties status notes",
        "LOYALTY_TIER_FIELDS": (
            "code name threshold_points earn_multiplier_bps benefits status notes"
        ),
        "LOYALTY_MEMBER_FIELDS": "code name email pass_code enrolled_on status notes",
        "LOYALTY_REWARD_FIELDS": (
            "code name kind points_cost value_cents min_tier_code status notes"
        ),
        "LOYALTY_CAMPAIGN_FIELDS": (
            "code name source_kind multiplier_bps starts_on ends_on status notes"
        ),
    }
    for name, text in texts.items():
        assert tuple(text.split()) == getattr(ef, name), name
