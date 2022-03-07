"""Avalanche control missions and the materials stock ledger."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_mission(cli: Cli) -> None:
    seed_zone(cli, "B-01", kind="bowl")
    seed_member(
        cli,
        "M-01",
        certs=("patrol", "first_aid", "avalanche_level_1", "avalanche_level_2"),
    )
    cli.ok(
        "avalanche",
        "path-add",
        "PATH-01",
        "--zone",
        "B-01",
        "--name",
        "North Bowl",
        "--aspect",
        "NE",
    )
    cli.ok(
        "avalanche",
        "mission-add",
        "MIS-01",
        "--path",
        "PATH-01",
        "--lead",
        "M-01",
        "--method",
        "remote_system",
        "--planned-at",
        "2026-12-23T05:30:00",
    )


def test_mission_lead_needs_avalanche_level_2(cli: Cli) -> None:
    seed_zone(cli, "B-01", kind="bowl")
    seed_member(cli, "M-02", role="patroller", certs=("patrol", "avalanche_level_1"))
    cli.ok("avalanche", "path-add", "PATH-01", "--zone", "B-01", "--name", "North Bowl")
    error = cli.error(
        "avalanche",
        "mission-add",
        "MIS-01",
        "--path",
        "PATH-01",
        "--lead",
        "M-02",
        "--method",
        "ski_cut",
        "--planned-at",
        "2026-12-23T05:30:00",
    )
    assert error == "certification_not_valid"


def test_mission_lifecycle_requires_result(cli: Cli) -> None:
    seed_mission(cli)
    assert cli.error("avalanche", "mission-advance", "MIS-01", "completed") == (
        "invalid_state_transition"
    )
    cli.ok(
        "avalanche",
        "mission-advance",
        "MIS-01",
        "in_progress",
        "--at",
        "2026-12-23T05:35:00",
    )
    assert (
        cli.error(
            "avalanche",
            "mission-advance",
            "MIS-01",
            "completed",
            "--at",
            "2026-12-23T06:00:00",
            exit_code=2,
        )
        == "missing_field"
    )
    done = cli.ok(
        "avalanche",
        "mission-advance",
        "MIS-01",
        "completed",
        "--at",
        "2026-12-23T06:00:00",
        "--result",
        "small_release",
        "--crown-depth-cm",
        "35",
        "--release-width-m",
        "40",
    )
    assert done["result"] == "small_release"
    assert done["crown_depth_cm"] == 35
    assert done["started_at"] == "2026-12-23T05:35:00"
    summary = cli.ok("avalanche", "summary")
    assert summary["missions_by_result"] == {"small_release": 1}
    assert summary["releases"] == 1


def test_materials_ledger_arithmetic(cli: Cli) -> None:
    seed_mission(cli)
    stock = cli.ok(
        "avalanche",
        "material-add",
        "MAT-01",
        "--kind",
        "control_charge",
        "--name",
        "Control charges",
        "--quantity",
        "20",
        "--storage-location",
        "Magazine A",
        "--low-threshold",
        "5",
    )
    assert stock["quantity_on_hand"] == 20
    assert stock["low_stock"] is False

    # Used movements must name their mission.
    assert (
        cli.error(
            "avalanche",
            "material-move",
            "MAT-01",
            "used",
            "--quantity",
            "3",
            exit_code=2,
        )
        == "missing_field"
    )
    used = cli.ok(
        "avalanche",
        "material-move",
        "MAT-01",
        "used",
        "--quantity",
        "3",
        "--mission",
        "MIS-01",
        "--moved-at",
        "2026-12-23T05:50:00",
    )
    assert used["balance_after"] == 17
    assert used["mission_code"] == "MIS-01"

    # Stock can never go negative.
    assert (
        cli.error("avalanche", "material-move", "MAT-01", "issued", "--quantity", "18")
        == "insufficient_stock"
    )
    returned = cli.ok("avalanche", "material-move", "MAT-01", "returned", "--quantity", "1")
    assert returned["balance_after"] == 18
    adjusted = cli.ok(
        "avalanche",
        "material-move",
        "MAT-01",
        "adjusted",
        "--quantity",
        "-13",
        "--note",
        "stocktake",
    )
    assert adjusted["balance_after"] == 5

    movements = cli.ok("avalanche", "material-movements", "MAT-01")
    assert [row["movement_kind"] for row in movements] == [
        "received",
        "used",
        "returned",
        "adjusted",
    ]
    assert [row["balance_after"] for row in movements] == [20, 17, 18, 5]

    # At the threshold the item is low stock and the report exits 1.
    code, rows, _ = cli.json("avalanche", "material-list", "--low-only")
    assert code == 1
    assert [row["code"] for row in rows] == ["MAT-01"]
    code, summary, _ = cli.json("avalanche", "summary")
    assert code == 1
    assert summary["low_stock"][0]["quantity_on_hand"] == 5
