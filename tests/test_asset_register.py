"""Asset register: equipment links, retirement, disposal, and search."""

from conftest import Cli, flag_values, flags


def seed_asset(cli: Cli, code: str = "A-01", **overrides: str | None) -> object:
    values = flag_values(
        overrides,
        name=f"Asset {code}",
        kind="aed",
        manufacturer="CardioPeak",
        model="CP-9",
        serial_number=f"SN-{code}",
        acquired_on="2025-01-15",
        purchase_cost_cents="120000",
        salvage_cents="20000",
        useful_life_months="10",
        warranty_months="24",
    )
    return cli.ok("asset", "add", code, *flags(**values))


def _add_values(**overrides: str | None) -> dict[str, str | bool | None]:
    return flag_values(
        overrides,
        name="Spare AED",
        kind="aed",
        manufacturer="CardioPeak",
        serial_number="SN-X",
        acquired_on="2025-01-15",
        purchase_cost_cents="120000",
        salvage_cents="20000",
        useful_life_months="10",
    )


def seed_recall_fleet(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    seed_asset(cli, "A-02", serial_number="CP-101")
    seed_asset(cli, "A-03", serial_number="CP-200", model="CP-8")
    seed_asset(cli, "A-04", serial_number="ZZ-100", manufacturer="OtherMaker")


def test_register_linked_to_equipment_and_zone(zone_cli: Cli) -> None:
    zone_cli.ok(
        "equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01"
    )
    asset = seed_asset(zone_cli, kind=None, equipment="EQ-01", zone="T-01")
    assert asset["kind"] == "aed"  # inherited from the linked equipment
    assert asset["equipment_code"] == "EQ-01"
    assert asset["zone_code"] == "T-01"
    assert asset["status"] == "in_service"
    assert asset["warranty_expires_on"] == "2027-01-15"
    shown = zone_cli.ok("asset", "show", "A-01", "--as-of", "2025-01-15")
    assert shown["book_value_cents"] == 120000
    assert shown["accumulated_depreciation_cents"] == 0
    assert shown["months_elapsed"] == 0
    assert shown["open_recalls"] == []
    assert shown["warranty_claims"] == []


def test_register_refusals(cli: Cli) -> None:
    seed_asset(cli)
    assert cli.error("asset", "add", "A-01", *flags(**_add_values())) == ("duplicate_asset_code")
    clash = _add_values(serial_number="sn-a-01")
    assert cli.error("asset", "add", "A-02", *flags(**clash)) == "duplicate_serial_number"
    salvage = _add_values(serial_number="SN-2", salvage_cents="120000")
    assert cli.validation_error("asset", "add", "A-02", *flags(**salvage)) == (
        "salvage_not_below_cost"
    )
    free = _add_values(serial_number="SN-3", purchase_cost_cents="0", salvage_cents="0")
    assert cli.validation_error("asset", "add", "A-03", *flags(**free)) == "out_of_range"
    long_life = _add_values(serial_number="SN-4", useful_life_months="241")
    assert cli.validation_error("asset", "add", "A-04", *flags(**long_life)) == "out_of_range"
    future = _add_values(serial_number="SN-5", acquired_on="2999-01-01")
    assert cli.validation_error("asset", "add", "A-05", *flags(**future)) == "date_in_future"
    no_kind = _add_values(serial_number="SN-6", kind=None)
    assert cli.validation_error("asset", "add", "A-06", *flags(**no_kind)) == "missing_field"
    ghost = _add_values(serial_number="SN-7", equipment="EQ-99")
    assert cli.error("asset", "add", "A-07", *flags(**ghost)) == "equipment_not_found"
    bad_zone = _add_values(serial_number="SN-8", zone="T-99")
    assert cli.error("asset", "add", "A-08", *flags(**bad_zone)) == "zone_not_found"
    assert cli.error("asset", "show", "A-99") == "asset_not_found"


def test_kind_mismatch_with_linked_equipment(cli: Cli) -> None:
    cli.ok("equipment", "add", "EQ-02", "--name", "Patrol radio", "--kind", "radio")
    mismatch = _add_values(serial_number="SN-R1", equipment="EQ-02")
    assert cli.validation_error("asset", "add", "A-10", *flags(**mismatch)) == (
        "asset_kind_mismatch"
    )


def test_retire_and_dispose_gain(cli: Cli) -> None:
    seed_asset(cli)
    retired = cli.ok(
        "asset", "retire", "A-01", "--reason", "Replaced by CP-10", "--retired-on", "2025-04-15"
    )
    assert retired["status"] == "retired"
    assert retired["retirement_reason"] == "Replaced by CP-10"
    assert retired["book_value_cents"] == 90000
    # Book value stays frozen at retirement however late the question.
    later = cli.ok("asset", "show", "A-01", "--as-of", "2026-01-01")
    assert later["book_value_cents"] == 90000
    disposed = cli.ok(
        "asset", "dispose", "A-01", "--proceeds-cents", "95000", "--disposed-on", "2025-05-01"
    )
    assert disposed["status"] == "disposed"
    assert disposed["disposal_proceeds_cents"] == 95000
    assert disposed["gain_loss_cents"] == 5000


def test_dispose_at_a_loss_and_refusals(cli: Cli) -> None:
    seed_asset(cli)
    early = cli.error(
        "asset", "dispose", "A-01", "--proceeds-cents", "1000", "--disposed-on", "2025-02-01"
    )
    assert early == "asset_not_retired"
    before = cli.validation_error(
        "asset", "retire", "A-01", "--reason", "Too soon", "--retired-on", "2025-01-01"
    )
    assert before == "date_before_acquisition"
    cli.ok("asset", "retire", "A-01", "--reason", "Cracked case", "--retired-on", "2025-04-15")
    again = cli.error("asset", "retire", "A-01", "--reason", "Again", "--retired-on", "2025-04-16")
    assert again == "asset_not_active"
    backwards = cli.validation_error(
        "asset", "dispose", "A-01", "--proceeds-cents", "1000", "--disposed-on", "2025-04-01"
    )
    assert backwards == "date_before_retirement"
    negative = cli.validation_error(
        "asset", "dispose", "A-01", "--proceeds-cents=-5", "--disposed-on", "2025-05-01"
    )
    assert negative == "out_of_range"
    disposed = cli.ok(
        "asset", "dispose", "A-01", "--proceeds-cents", "40000", "--disposed-on", "2025-05-01"
    )
    assert disposed["gain_loss_cents"] == -50000


def test_return_requires_quarantine(cli: Cli) -> None:
    seed_asset(cli)
    assert cli.error("asset", "return", "A-01") == "asset_not_quarantined"


def test_asset_text_output(cli: Cli) -> None:
    seed_asset(cli)
    code, out, _ = cli.run("asset", "list", "--as-of", "2025-04-15")
    assert code == 0
    assert "A-01" in out
    assert "90000" in out
    code, out, _ = cli.run("asset", "portfolio", "--as-of", "2025-04-15")
    assert code == 0
    assert "in_service_book_value_cents" in out


def test_asset_search_matches_register_fields(cli: Cli) -> None:
    seed_recall_fleet(cli)
    by_serial = cli.ok("asset", "list", "--search", "CP-101")
    assert [row["code"] for row in by_serial] == ["A-02"]
    by_maker = cli.ok("asset", "list", "--search", "othermaker")
    assert [row["code"] for row in by_maker] == ["A-04"]
    by_model = cli.ok("asset", "list", "--search", "CP-8")
    assert [row["code"] for row in by_model] == ["A-03"]
    # LIKE wildcards in the search text match literally, not as patterns.
    assert cli.ok("asset", "list", "--search", "CP%") == []
    assert cli.ok("asset", "list", "--search", "no such asset") == []
