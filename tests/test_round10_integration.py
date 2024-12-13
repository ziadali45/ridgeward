"""Cross-area integration: parking, retail, and tour plumbing.

The three round-10 areas land with their own suites; this file pins
how their registers surface through exports and imports, with the
earned-status gates refusing fabrication: no live occupancy, shelf
stock, sales, or bookings travel with a register row.
"""

from pathlib import Path

import pytest

import parking_support
import retail_support
import tour_support
import transfer_support
from conftest import Cli, flags, seed_zone, seeded_cli


def _seed_registers(cli: Cli) -> None:
    """One register row per round-10 kind on a single building zone.

    The retail product sits at zero stock on purpose: that is the
    only stock an import may carry, so its export round-trips.
    """
    seed_zone(cli, "BASE-01", kind="building")
    parking_support.seed_lot(cli)
    parking_support.seed_route(cli)
    retail_support.seed_shop(cli)
    retail_support.seed_product(cli, stock_units="0")
    tour_support.seed_product(cli)


@pytest.fixture()
def registers(cli: Cli) -> Cli:
    """The round-10 register-seeded CLI every export/import test starts from."""
    return seeded_cli(cli, _seed_registers)


_EXPECTED_EXPORTS: dict[str, dict[str, object]] = {
    "lots": {
        "code": "LOT-A",
        "name": "Lot LOT-A",
        "zone_code": "BASE-01",
        "capacity": 10,
        "ev_spaces": 2,
        "accessible_spaces": 1,
        "status": "open",
        "hourly_cents": 500,
        "overstay_cents_per_hour": 1000,
        "lost_ticket_fee_cents": 7500,
        "grace_minutes": 15,
        "max_stay_minutes": 480,
        "notes": "",
    },
    "routes": {
        "code": "RT-01",
        "name": "Route RT-01",
        "origin": "Base Lodge",
        "destination": "Lot A",
        "status": "active",
        "notes": "",
    },
    "shops": {
        "code": "SUMMIT-SHOP",
        "name": "Shop SUMMIT-SHOP",
        "kind": "ski_shop",
        "zone_code": "BASE-01",
        "status": "closed",
        "notes": "",
    },
    "retailproducts": {
        "code": "SKI-01",
        "shop_code": "SUMMIT-SHOP",
        "name": "Product SKI-01",
        "category": "skis",
        "price_cents": 50000,
        "cost_cents": 30000,
        "tax_bps": 875,
        "stock_units": 0,
        "reorder_point": 2,
        "status": "active",
        "notes": "",
    },
    "tourproducts": {
        "code": "POWDER",
        "name": "Tour POWDER",
        "kind": "guided_ski",
        "duration_minutes": 240,
        "capacity": 8,
        "price_cents": 25000,
        "min_age": 16,
        "ability_level": "intermediate",
        "status": "active",
        "notes": "",
    },
}


def test_parking_retail_tour_exports_carry_exact_fields(registers: Cli) -> None:
    transfer_support.assert_exact_exports(registers, _EXPECTED_EXPORTS)


def test_parking_retail_tour_exports_empty_on_fresh_database(cli: Cli) -> None:
    transfer_support.assert_empty_exports(cli, _EXPECTED_EXPORTS)


def test_parking_retail_tour_imports_round_trip(registers: Cli, tmp_path: Path) -> None:
    patches: dict[str, dict[str, object]] = {
        # A lot and a route have no earned status: maintenance and
        # suspended import exactly as recorded.
        "lots": {"code": "LOT-B", "status": "maintenance"},
        "routes": {"code": "RT-02", "status": "suspended"},
        # Seasonal imports exactly as recorded, like closed.
        "shops": {"code": "NORTH-SHOP", "status": "seasonal"},
        "retailproducts": {"code": "SKI-02"},
        "tourproducts": {"code": "POWDER-2"},
    }
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED_EXPORTS, patches)


_GATE_REFUSALS = (
    ("shops", "open", "shop_status_not_importable"),
    ("retailproducts", "discontinued", "retail_product_status_not_importable"),
    ("tourproducts", "retired", "tour_product_status_not_importable"),
)


def test_earned_statuses_refuse_import(registers: Cli, tmp_path: Path) -> None:
    transfer_support.assert_gate_refusals(registers, tmp_path, _EXPECTED_EXPORTS, _GATE_REFUSALS)


def test_live_work_never_imports(registers: Cli, tmp_path: Path) -> None:
    """Occupancy, stock, and bookings are earned, not row copies."""
    stocked = {**_EXPECTED_EXPORTS["retailproducts"], "code": "SKI-09", "stock_units": 5}
    transfer_support.assert_import_refused(
        registers,
        tmp_path,
        "retailproducts",
        stocked,
        "stocked.json",
        "retail_product_stock_not_importable",
    )
    occupied = {**_EXPECTED_EXPORTS["lots"], "code": "LOT-Z", "occupancy": 3}
    transfer_support.assert_import_refused(
        registers, tmp_path, "lots", occupied, "occupied.json", "unknown_field"
    )
    booked = {**_EXPECTED_EXPORTS["tourproducts"], "code": "POWDER-9", "live_guests": 4}
    transfer_support.assert_import_refused(
        registers, tmp_path, "tourproducts", booked, "booked.json", "unknown_field"
    )
    selling = {**_EXPECTED_EXPORTS["shops"], "code": "EAST-SHOP", "open_sales": 1}
    transfer_support.assert_import_refused(
        registers, tmp_path, "shops", selling, "selling.json", "unknown_field"
    )
    for kind in _EXPECTED_EXPORTS:
        assert len(registers.ok("export", kind)["records"]) == 1, kind


def test_import_defaults_land_from_create_functions(registers: Cli, tmp_path: Path) -> None:
    rows: dict[str, dict[str, object]] = {
        "lots": {
            "code": "LOT-C",
            "name": "Creek Lot",
            "zone_code": "BASE-01",
            "capacity": 40,
        },
        "routes": {
            "code": "RT-09",
            "name": "Village Loop",
            "origin": "Base Lodge",
            "destination": "Village",
        },
        "shops": {
            "code": "HUT-SHOP",
            "name": "Patrol Hut Shop",
            "kind": "souvenir",
            "zone_code": "BASE-01",
        },
        "retailproducts": {
            "code": "WAX-09",
            "shop_code": "SUMMIT-SHOP",
            "name": "Summit Wax",
            "category": "accessories",
            "price_cents": 1200,
        },
        "tourproducts": {
            "code": "NIGHT-09",
            "name": "Moonlight Snowshoe",
            "kind": "night",
            "duration_minutes": 90,
            "capacity": 12,
            "price_cents": 9000,
        },
    }
    by_code = transfer_support.import_defaults(registers, tmp_path, rows)
    creek = by_code["lots"]["LOT-C"]
    assert creek["status"] == "open"
    assert creek["ev_spaces"] == 0
    assert creek["accessible_spaces"] == 0
    assert creek["hourly_cents"] == 0
    assert creek["max_stay_minutes"] == 0
    assert by_code["routes"]["RT-09"]["status"] == "active"
    assert by_code["shops"]["HUT-SHOP"]["status"] == "closed"
    wax = by_code["retailproducts"]["WAX-09"]
    assert wax["status"] == "active"
    assert wax["cost_cents"] == 0
    assert wax["tax_bps"] == 875
    assert wax["stock_units"] == 0
    assert wax["reorder_point"] == 0
    night = by_code["tourproducts"]["NIGHT-09"]
    assert night["status"] == "active"
    assert night["min_age"] == 0
    assert night["ability_level"] == "first_time"


def test_import_unknown_fields_and_missing_parents(registers: Cli, tmp_path: Path) -> None:
    bad = {**_EXPECTED_EXPORTS["lots"], "code": "LOT-X", "altitude_m": 2400}
    refused = transfer_support.assert_import_refused(
        registers, tmp_path, "lots", bad, "bad-lot.json", "unknown_field"
    )
    assert refused["failed_count"] == 1
    orphan = {**_EXPECTED_EXPORTS["retailproducts"], "code": "SKI-10", "shop_code": "NOPE"}
    transfer_support.assert_import_refused(
        registers, tmp_path, "retailproducts", orphan, "orphan.json", "shop_not_found"
    )
    stray = {**_EXPECTED_EXPORTS["shops"], "code": "STRAY-SHOP", "zone_code": "NOPE"}
    transfer_support.assert_import_refused(
        registers, tmp_path, "shops", stray, "stray.json", "zone_not_found"
    )
    lost = {**_EXPECTED_EXPORTS["lots"], "code": "LOT-Y", "zone_code": "NOPE"}
    transfer_support.assert_import_refused(
        registers, tmp_path, "lots", lost, "lost.json", "zone_not_found"
    )


def test_lot_csv_round_trip(registers: Cli, tmp_path: Path) -> None:
    code, out, err = registers.run("export", "lots", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,name,zone_code,capacity,ev_spaces,accessible_spaces,status,"
        "hourly_cents,overstay_cents_per_hour,lost_ticket_fee_cents,"
        "grace_minutes,max_stay_minutes,notes"
    )
    csv_path = tmp_path / "lots.csv"
    csv_path.write_text(f"{header}\n{row.replace('LOT-A', 'LOT-CSV')}\n", encoding="utf-8")
    result = registers.ok("import", "lots", str(csv_path), "--format", "csv")
    assert result["imported"] == ["LOT-CSV"]
    records = registers.ok("export", "lots")["records"]
    expected = {**_EXPECTED_EXPORTS["lots"], "code": "LOT-CSV", "name": "Lot LOT-CSV"}
    assert expected in records


def test_imported_registers_earn_their_next_states(registers: Cli, tmp_path: Path) -> None:
    """The gates refuse fabrication, not work: imported rows proceed."""
    patches: dict[str, dict[str, object]] = {
        "lots": {"code": "LOT-B", "status": "closed"},
        "routes": {"code": "RT-02"},
        "shops": {"code": "NORTH-SHOP"},
        "retailproducts": {"code": "SKI-02", "shop_code": "NORTH-SHOP", "stock_units": 0},
        "tourproducts": {"code": "POWDER-2"},
    }
    # Shops land before the product that hangs off the imported shop:
    # import order follows the patches mapping, so seed it first by
    # hand and let the round-trip helper carry the rest.
    shop_record = {**_EXPECTED_EXPORTS["shops"], **patches.pop("shops")}
    transfer_support.assert_import_accepted(
        registers, tmp_path, "shops", shop_record, "north-shop.json"
    )
    transfer_support.assert_round_trips(registers, tmp_path, _EXPECTED_EXPORTS, patches)
    # The imported lot opens and takes a vehicle inside.
    registers.ok("parking", "lot-update", "LOT-B", "--status", "open")
    entry = parking_support.seed_entry(registers, "ENT-B1", lot="LOT-B", plate="ZZ100")
    assert entry["status"] == "inside"
    # The imported shop opens once its imported product is stocked
    # through a movement, never through the import itself.
    registers.ok(
        "retail",
        "stock-adjust",
        *flags(product="SKI-02", delta_units="3", kind="receive", reason="opening shelf"),
    )
    shop = registers.ok("retail", "shop-update", "NORTH-SHOP", "--status", "open")
    assert shop["status"] == "open"
    assert shop["stocked_products"] == 1
    # The imported tour product retires through its own command.
    retired = registers.ok("tour", "product-update", "POWDER-2", "--status", "retired")
    assert retired["status"] == "retired"


def test_csv_export_headers_for_every_round10_kind(registers: Cli) -> None:
    """CSV headers are the export field tuples, in order, per kind."""
    headers = {
        "routes": "code,name,origin,destination,status,notes",
        "shops": "code,name,kind,zone_code,status,notes",
        "retailproducts": (
            "code,shop_code,name,category,price_cents,cost_cents,tax_bps,"
            "stock_units,reorder_point,status,notes"
        ),
        "tourproducts": (
            "code,name,kind,duration_minutes,capacity,price_cents,min_age,"
            "ability_level,status,notes"
        ),
    }
    transfer_support.assert_csv_headers(registers, headers)


def test_lot_import_shape_refusals(registers: Cli, tmp_path: Path) -> None:
    """Space mix and rate bounds refuse exactly as hand entry."""
    cases = (
        ({"code": "LOT-20", "ev_spaces": 9, "accessible_spaces": 2}, "spaces_exceed_capacity"),
        ({"code": "LOT-21", "capacity": 0}, "out_of_range"),
        ({"code": "LOT-22", "hourly_cents": -5}, "out_of_range"),
        ({"code": "LOT-23", "max_stay_minutes": 30}, "out_of_range"),
        ({"code": "LOT-24", "status": "valet"}, "invalid_choice"),
    )
    for index, (patch, error) in enumerate(cases):
        record = {**_EXPECTED_EXPORTS["lots"], **patch}
        transfer_support.assert_import_refused(
            registers, tmp_path, "lots", record, f"shape{index}.json", error
        )
    assert len(registers.ok("export", "lots")["records"]) == 1


def test_imported_product_pricing_and_low_stock(registers: Cli, tmp_path: Path) -> None:
    """Margin and low-stock figures recompute on the imported row."""
    record = {
        **_EXPECTED_EXPORTS["retailproducts"],
        "code": "GLOVE-20",
        "name": "Summit Gloves",
        "category": "accessories",
        "price_cents": 3333,
        "cost_cents": 1500,
        "reorder_point": 5,
    }
    payload = transfer_support.assert_import_accepted(
        registers, tmp_path, "retailproducts", record, "glove20.json"
    )
    assert payload["imported"] == ["GLOVE-20"]
    code, shown, err = registers.json("retail", "product-list", "--low-only")
    assert code == 1, err  # low stock answers negative
    by_code = {row["code"]: row for row in shown}
    glove = by_code["GLOVE-20"]
    assert glove["unit_margin_cents"] == 1833
    assert glove["stock_units"] == 0
    assert glove["low_stock"] is True
    assert glove["shortfall_units"] == 6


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
        "lostitems groups lots routes shops retailproducts tourproducts "
        "kidsrooms kidsprogrammes sparooms spatreatments spatherapists "
        "fleetservices fleetlicences lodgeproperties lodgeroomtypes lodgerooms "
        "lodgeseasons banquetspaces banquetpackages banquetcoordinators "
        "loyaltytiers loyaltymembers loyaltyrewards loyaltycampaigns"
    )
    assert tuple(export_text.split()) == exports.EXPORT_KINDS
    import_text = (
        "members zones equipment teams courses stations vehicles volunteers "
        "requirements assets segments features checkins standdowns actions "
        "snowguns snowsources facilities contractors dogs gates instructors "
        "lessonproducts lifts rentalitems ticketproducts events groups "
        "lostitems menuitems venues lots routes shops retailproducts tourproducts "
        "kidsrooms kidsprogrammes sparooms spatreatments spatherapists "
        "fleetservices fleetlicences lodgeproperties lodgeroomtypes lodgerooms "
        "lodgeseasons banquetspaces banquetpackages banquetcoordinators "
        "loyaltytiers loyaltymembers loyaltyrewards loyaltycampaigns"
    )
    assert tuple(import_text.split()) == transfer.IMPORT_KINDS
    assert len(exports.EXPORT_KINDS) == 70
    assert len(transfer.IMPORT_KINDS) == 54
    for kind in ("lots", "routes", "shops", "retailproducts", "tourproducts"):
        assert kind in exports.EXPORT_KINDS, kind
        assert kind in transfer.IMPORT_KINDS, kind


def test_round10_export_field_tuples_are_exact() -> None:
    """Field tuples are the import contract; pin every name in order."""
    from ridgeward import export_fields, exports

    texts = {
        "LOT_FIELDS": (
            "code name zone_code capacity ev_spaces accessible_spaces status "
            "hourly_cents overstay_cents_per_hour lost_ticket_fee_cents "
            "grace_minutes max_stay_minutes notes"
        ),
        "ROUTE_FIELDS": "code name origin destination status notes",
        "SHOP_FIELDS": "code name kind zone_code status notes",
        "RETAIL_PRODUCT_FIELDS": (
            "code shop_code name category price_cents cost_cents tax_bps "
            "stock_units reorder_point status notes"
        ),
        "TOUR_PRODUCT_FIELDS": (
            "code name kind duration_minutes capacity price_cents min_age "
            "ability_level status notes"
        ),
    }
    for name, text in texts.items():
        assert getattr(export_fields, name) == tuple(text.split()), name
        assert getattr(exports, name) == tuple(text.split()), name
    assert len(exports.LOT_FIELDS) == 13
    assert len(exports.ROUTE_FIELDS) == 6
    assert len(exports.SHOP_FIELDS) == 6
    assert len(exports.RETAIL_PRODUCT_FIELDS) == 11
    assert len(exports.TOUR_PRODUCT_FIELDS) == 10
    assert exports.LOT_FIELDS[0] == "code"
    assert exports.LOT_FIELDS[-1] == "notes"
    assert "occupancy" not in exports.LOT_FIELDS
    assert "open_sales" not in exports.SHOP_FIELDS
    assert "live_guests" not in exports.TOUR_PRODUCT_FIELDS
    assert exports.RETAIL_PRODUCT_FIELDS[7] == "stock_units"
    assert exports.TOUR_PRODUCT_FIELDS[8] == "status"
