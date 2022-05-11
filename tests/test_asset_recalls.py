"""Asset recalls: quarantine, clearing, and mutation audit."""

from __future__ import annotations

from conftest import Cli, flags
from test_asset_register import _add_values, seed_asset, seed_recall_fleet


def recall_args(code: str = "RC-01", **values: str | None) -> tuple[str, ...]:
    merged: dict[str, str | bool | None] = {
        "manufacturer": "CardioPeak",
        "severity": "high",
        "issued_on": "2025-06-01",
    }
    merged.update(values)
    return ("asset", "recall-add", code, *flags(**merged))


def test_recall_prefix_quarantines_matches(cli: Cli) -> None:
    seed_recall_fleet(cli)
    code, notice, _ = cli.json(
        *recall_args(
            "RC-01",
            manufacturer="cardiopeak",
            model="CP-9",
            serial_prefix="CP-10",
            severity="critical",
            description="Battery connector overheats",
        ),
    )
    assert code == 1  # quarantined assets are a negative answer
    assert notice["affected_assets"] == ["A-01", "A-02"]
    assert notice["affected_count"] == 2
    assert notice["quarantined_count"] == 2
    assert cli.ok("asset", "show", "A-01")["status"] == "quarantined"
    assert cli.ok("asset", "show", "A-03")["status"] == "in_service"  # other model
    assert cli.ok("asset", "show", "A-04")["status"] == "in_service"  # other maker
    shown = cli.ok("asset", "show", "A-02")
    assert shown["open_recalls"] == ["RC-01"]
    code, affected, _ = cli.json("asset", "recall-affected", "RC-01")
    assert code == 1
    assert [row["asset_code"] for row in affected] == ["A-01", "A-02"]
    assert affected[0]["serial_number"] == "CP-100"
    code, summary, _ = cli.json("asset", "portfolio", "--as-of", "2025-06-01")
    assert code == 1
    assert summary["quarantined"] == ["A-01", "A-02"]
    listed = cli.ok("asset", "recall-list", "--status", "open")
    assert listed[0]["affected_count"] == 2
    assert listed[0]["uncleared_count"] == 2


def test_recall_range_matching_skips_retired(cli: Cli) -> None:
    seed_recall_fleet(cli)
    cli.ok("asset", "retire", "A-02", "--reason", "Dropped", "--retired-on", "2025-03-01")
    code, notice, _ = cli.json(*recall_args("RC-02", serial_from="CP-100", serial_to="CP-199"))
    assert code == 1
    # A-02 is retired and A-03's serial sits above the range.
    assert notice["affected_assets"] == ["A-01"]
    assert notice["quarantined_assets"] == ["A-01"]


def test_recall_scope_refusals(cli: Cli) -> None:
    seed_asset(cli)
    no_scope = cli.error(*recall_args(severity="low"), exit_code=2)
    assert no_scope == "serial_scope_required"
    half_range = cli.error(
        *recall_args(
            "RC-01",
            serial_from="CP-100",
            severity="low",
        ),
        exit_code=2,
    )
    assert half_range == "serial_range_incomplete"
    reversed_range = cli.error(
        *recall_args(
            "RC-01",
            serial_from="CP-200",
            serial_to="CP-100",
            severity="low",
        ),
        exit_code=2,
    )
    assert reversed_range == "serial_range_reversed"
    nobody = cli.ok(
        *recall_args(
            "RC-01",
            serial_prefix="NOPE",
            severity="low",
        ),
    )
    assert nobody["affected_count"] == 0
    cleared = cli.ok("asset", "recall-clear", "RC-01", "--note", "No units held")
    assert cleared["status"] == "cleared"
    assert cleared["cleared_count"] == 0
    assert cli.error("asset", "recall-clear", "RC-01", "--note", "Again", exit_code=2) == (
        "no_changes"
    )
    assert cli.error("asset", "recall-affected", "RC-99") == "recall_not_found"


def test_quarantine_blocks_retire_and_return_until_cleared(cli: Cli) -> None:
    seed_recall_fleet(cli)
    cli.json(
        *recall_args(
            "RC-01",
            serial_prefix="CP-10",
            severity="critical",
        ),
    )
    retire = cli.error(
        "asset", "retire", "A-01", "--reason", "Scrap it", "--retired-on", "2025-06-02"
    )
    assert retire == "asset_under_open_recall"
    assert cli.error("asset", "return", "A-01") == "asset_under_open_recall"
    wrong_asset = cli.error(
        "asset", "recall-clear", "RC-01", "--note", "Inspected", "--asset", "A-03"
    )
    assert wrong_asset == "asset_not_under_recall"
    one = cli.ok(
        "asset",
        "recall-clear",
        "RC-01",
        *flags(note="Connector replaced", asset="A-01", cleared_on="2025-06-10"),
    )
    assert one["status"] == "open"  # A-02 still uncleared
    assert one["cleared_assets"] == ["A-01"]
    assert cli.ok("asset", "show", "A-01")["status"] == "quarantined"
    back = cli.ok("asset", "return", "A-01")
    assert back["status"] == "in_service"
    assert cli.error("asset", "return", "A-02") == "asset_under_open_recall"
    bulk = cli.ok(
        "asset", "recall-clear", "RC-01", "--note", "Batch inspected", "--cleared-on", "2025-06-11"
    )
    assert bulk["status"] == "cleared"
    assert bulk["cleared_assets"] == ["A-02"]
    assert bulk["cleared_on"] == "2025-06-11"
    code, affected, _ = cli.json("asset", "recall-affected")
    assert code == 1  # A-02 cleared but not yet returned to service
    cli.ok("asset", "return", "A-02")
    code, affected, _ = cli.json("asset", "recall-affected")
    assert code == 0
    assert [row["inspection_note"] for row in affected] == [
        "Connector replaced",
        "Batch inspected",
    ]


def test_second_recall_on_quarantined_asset(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    first = cli.json(
        *recall_args(
            "RC-01",
            serial_prefix="CP-",
        ),
    )[1]
    assert first["quarantined_count"] == 1
    second = cli.ok(
        *recall_args(
            "RC-02",
            serial_prefix="CP-1",
            severity="medium",
            issued_on="2025-06-05",
        ),
    )
    # Already quarantined: affected again, but not newly quarantined.
    assert second["affected_assets"] == ["A-01"]
    assert second["quarantined_count"] == 0
    cli.ok("asset", "recall-clear", "RC-01", "--note", "First fix applied")
    assert cli.error("asset", "return", "A-01") == "asset_under_open_recall"
    cli.ok("asset", "recall-clear", "RC-02", "--note", "Second fix applied")
    assert cli.ok("asset", "return", "A-01")["status"] == "in_service"


def test_asset_mutations_require_actor_and_audit(cli: Cli) -> None:
    refused = cli.error("asset", "add", "A-01", *flags(**_add_values()), actor=None, exit_code=2)
    assert refused == "actor_required"
    seed_asset(cli)
    cli.json(
        *recall_args(
            "RC-01",
            serial_prefix="SN-",
        ),
    )
    entries = cli.ok("audit", "list", "--entity", "asset")
    assert [(entry["action"], entry["actor"]) for entry in entries] == [("create", "dispatch")]
    recall_entries = cli.ok("audit", "list", "--entity", "recall_notice")
    assert [entry["action"] for entry in recall_entries] == ["recall_issue", "create"]
    assert recall_entries[0]["detail"]["quarantined"] == ["A-01"]


def test_cleared_quarantined_asset_can_retire(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    cli.json(*recall_args(serial_prefix="CP-"))
    cli.ok("asset", "recall-clear", "RC-01", "--note", "Inspected; connector worn out")
    retired = cli.ok(
        "asset", "retire", "A-01", "--reason", "Not worth repair", "--retired-on", "2025-06-15"
    )
    assert retired["status"] == "retired"
