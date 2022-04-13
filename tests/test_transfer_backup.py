"""Import/export and backup/restore behaviour."""

from __future__ import annotations

import json
import stat
from pathlib import Path

from conftest import Cli, flags, seed_member, seed_zone
from ridgeward.migrations import SCHEMA_VERSION


def test_export_import_json_round_trip(cli: Cli, tmp_path: Path) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", role="medic", certs=())
    code, out, _ = cli.run("export", "members")
    assert code == 0
    payload = json.loads(out)
    assert payload["kind"] == "members"
    assert [row["code"] for row in payload["records"]] == ["M-01", "M-02"]

    export_file = tmp_path / "members.json"
    export_file.write_text(out, encoding="utf-8")

    other = Cli(tmp_path / "other.db", cli._capsys)
    assert other.run("init")[0] == 0
    code, result, _ = other.json("import", "members", str(export_file))
    assert code == 0
    assert result["imported"] == ["M-01", "M-02"]
    assert result["failed_count"] == 0
    assert [row["code"] for row in other.ok("member", "list")] == ["M-01", "M-02"]


def test_import_partial_failure_reports_rows(cli: Cli, tmp_path: Path) -> None:
    seed_zone(cli)
    records = [
        {"code": "T-02", "name": "Glacier Bowl", "kind": "bowl"},
        {"code": "T-01", "name": "Duplicate", "kind": "trail"},
        {"code": "T-03", "name": "Bad Kind", "kind": "volcano"},
        {"code": "T-04", "name": "Unknown Field", "kind": "trail", "colour": "red"},
        {"code": "T-05", "name": "Pine Run", "kind": "trail", "elevation_m": "2100"},
    ]
    import_file = tmp_path / "zones.json"
    import_file.write_text(json.dumps(records), encoding="utf-8")
    code, result, _ = cli.json("import", "zones", str(import_file))
    assert code == 1  # partial import
    assert result["imported"] == ["T-02", "T-05"]
    failures = {row["row"]: row["error"] for row in result["failures"]}
    assert failures == {2: "duplicate_zone_code", 3: "invalid_choice", 4: "unknown_field"}
    zones = cli.ok("zone", "list")
    assert [row["code"] for row in zones] == ["T-01", "T-02", "T-05"]
    assert zones[-1]["elevation_m"] == 2100


def test_import_csv_and_kind_mismatch(cli: Cli, tmp_path: Path) -> None:
    csv_file = tmp_path / "members.csv"
    csv_file.write_text(
        "code,name,role,joined_on\nM-01,Ana Ruiz,lead,2024-11-01\nM-02,Ben Cole,medic,2024-11-02\n",
        encoding="utf-8",
    )
    code, result, _ = cli.json("import", "members", str(csv_file))
    assert code == 0
    assert result["imported_count"] == 2

    mismatch = tmp_path / "mismatch.json"
    mismatch.write_text(json.dumps({"kind": "zones", "records": []}), encoding="utf-8")
    assert cli.error("import", "members", str(mismatch), exit_code=2) == "kind_mismatch"

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert cli.error("import", "members", str(broken), exit_code=2) == "invalid_json"


def test_export_csv(cli: Cli) -> None:
    seed_zone(cli)
    code, out, _ = cli.run("export", "zones", "--format", "csv")
    assert code == 0
    lines = out.strip().splitlines()
    assert lines[0] == "code,name,kind,difficulty,status,elevation_m,notes"
    assert lines[1].startswith("T-01,Zone T-01,trail")

    assert cli.error("export", "equipment", "--format", "csv", exit_code=2) == "empty_export"


def test_backup_and_restore(cli: Cli, tmp_path: Path) -> None:
    seed_member(cli, certs=())
    backup_path = tmp_path / "backup.db"
    result = cli.ok("backup", str(backup_path))
    assert result["schema_version"] == SCHEMA_VERSION
    assert result["bytes"] > 0
    mode = stat.S_IMODE(backup_path.stat().st_mode)
    assert mode == 0o600

    assert cli.error("backup", str(backup_path)) == "destination_exists"

    # Mutate, then restore over the live database with --force.
    seed_member(cli, "M-02", role="medic", certs=())
    assert len(cli.ok("member", "list")) == 2
    assert cli.error("restore", str(backup_path)) == "destination_exists"

    restored = cli.ok("restore", str(backup_path), "--force")
    assert restored["schema_version"] == SCHEMA_VERSION
    assert [row["code"] for row in cli.ok("member", "list")] == ["M-01"]


def test_restore_rejects_garbage(cli: Cli, tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_text("this is not sqlite", encoding="utf-8")
    code, _, err = cli.json("restore", str(garbage), "--force")
    assert code == 2
    assert json.loads(err)["error"] in ("backup_invalid", "backup_corrupt")

    assert (
        cli.error("restore", str(tmp_path / "missing.db"), "--force", exit_code=2)
        == "backup_not_found"
    )


def test_export_import_teams_and_courses(cli: Cli, tmp_path: Path) -> None:
    seed_zone(cli)
    cli.ok("team", "add", "TEAM-01", *flags(name="Summit Rescue", kind="rescue", zone="T-01"))
    cli.ok(
        "training",
        "course-add",
        "CRS-01",
        *flags(title="Rope Rescue", certification_kind="rope_rescue", duration_minutes="480"),
    )
    for kind in ("teams", "courses"):
        code, out, _ = cli.run("export", kind)
        assert code == 0
        export_file = tmp_path / f"{kind}.json"
        export_file.write_text(out, encoding="utf-8")
        other = Cli(tmp_path / f"{kind}.db", cli._capsys)
        assert other.run("init")[0] == 0
        if kind == "teams":
            other.ok("zone", "add", "T-01", "--name", "Zone T-01", "--kind", "trail")
        code, result, _ = other.json("import", kind, str(export_file))
        assert code == 0, result
        assert result["imported_count"] == 1
        assert result["failed_count"] == 0
    dashboard = cli.ok("dashboard")
    assert dashboard["open_dispatches"] == 0
    assert dashboard["patients_under_care"] == 0
    assert dashboard["active_searches"] == 0


def test_field_operations_export_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    seed_zone(cli)
    cli.ok("weather", "station-add", "WS-01", "--name", "Summit", "--zone", "T-01")
    cli.ok(
        "fleet", "vehicle-add", "CAT-01", *flags(name="Cat 1", kind="snowcat", odometer_km="12000")
    )
    cli.ok("volunteer", "add", "V-01", "--name", "Jamie Helper")
    other = Cli(tmp_path / "other.db", cli._capsys)
    assert other.run("init")[0] == 0
    other.ok("zone", "add", "T-01", "--name", "Zone T-01", "--kind", "trail")
    for kind, code in (("stations", "WS-01"), ("vehicles", "CAT-01"), ("volunteers", "V-01")):
        exit_code, out, _ = cli.run("export", kind)
        assert exit_code == 0
        export_file = tmp_path / f"{kind}.json"
        export_file.write_text(out, encoding="utf-8")
        result = other.ok("import", kind, str(export_file))
        assert isinstance(result, dict)
        assert result["imported"] == [code]
        assert result["failed_count"] == 0
    dashboard = other.ok("dashboard")
    assert isinstance(dashboard, dict)
    assert dashboard["active_volunteers"] == 0  # imported as applicant
    assert dashboard["open_weather_alerts"] == 0


def test_export_file_is_owner_only(cli: Cli, tmp_path: Path) -> None:
    seed_zone(cli)
    target = tmp_path / "zones.json"
    result = cli.ok("export", "zones", *flags(output=str(target)))
    assert result["written"] == str(target)
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    # A pre-existing loose file is tightened, not just truncated.
    target.chmod(0o644)
    cli.ok("export", "zones", *flags(output=str(target)))
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
