"""Terrain, debrief, and wellness registers through exports and imports."""

import json
from pathlib import Path

from conftest import Cli, answer, day_offset, flags, write_json
from terrain_debrief_support import (
    export_records,
    seed_hill,
)


def test_new_area_exports_carry_the_record(cli: Cli) -> None:
    seed_hill(cli)
    segments = export_records(cli, "segments")
    assert len(segments) == 1
    assert segments[0]["code"] == "SEG-01"
    assert segments[0]["zone_code"] == "T-01"
    assert segments[0]["length_m"] == 400
    assert segments[0]["status"] == "ok"
    features = export_records(cli, "features")
    assert features[0]["code"] == "F-01"
    assert features[0]["kind"] == "jump"
    assert features[0]["status"] == "open"
    debriefs = export_records(cli, "debriefs")
    assert debriefs[0]["incident_code"] == "INC-01"
    assert debriefs[0]["facilitator_code"] == "M-02"
    assert debriefs[0]["action_count"] == 1
    assert debriefs[0]["open_action_count"] == 1
    actions = export_records(cli, "actions")
    assert actions[0]["owner_code"] == "M-02"
    assert actions[0]["status"] == "open"
    standdowns = export_records(cli, "standdowns")
    assert standdowns[0]["member_code"] == "M-02"
    assert standdowns[0]["ordered_by_code"] == "M-01"
    assert standdowns[0]["status"] == "active"
    checkins = export_records(cli, "checkins")
    assert checkins[0]["member_code"] == "M-02"
    assert checkins[0]["fatigue"] == 5
    assert checkins[0]["illness"] is False


def test_segment_and_feature_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    seed_hill(cli)
    segment_file = tmp_path / "segments.json"
    segment_file.write_text(
        json.dumps(
            {
                "kind": "segments",
                "records": [
                    {
                        "code": "SEG-02",
                        "zone_code": "T-01",
                        "name": "South rope",
                        "kind": "rope_line",
                        "length_m": 250,
                        "status": "ok",
                        "check_interval_days": 7,
                        "installed_on": day_offset(-1),
                        "notes": "",
                    },
                    {
                        "code": "SEG-03",
                        "zone_code": "T-01",
                        "name": "Broken fence",
                        "kind": "fence",
                        "length_m": 80,
                        "status": "needs_repair",
                        "check_interval_days": 7,
                        "installed_on": day_offset(-1),
                        "notes": "",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    code, result, _ = cli.json("import", "segments", str(segment_file))
    assert code == 1  # partial import is a negative answer
    assert isinstance(result, dict)
    assert result["imported"] == ["SEG-02"]
    assert result["failed_count"] == 1
    failures = result["failures"]
    assert isinstance(failures, list)
    assert failures[0]["error"] == "segment_status_not_importable"

    feature_file = tmp_path / "features.csv"
    feature_file.write_text(
        "code,zone_code,name,kind,difficulty,status,built_on,size_m,notes\n"
        f"F-02,TP-01,Flat rail,rail,small,open,{day_offset(0)},6,\n",
        encoding="utf-8",
    )
    imported = cli.ok("import", "features", str(feature_file))
    assert isinstance(imported, dict)
    assert imported["imported"] == ["F-02"]
    assert imported["failed_count"] == 0


def test_checkin_standdown_action_imports(cli: Cli, tmp_path: Path) -> None:
    seed_hill(cli)
    checkin_file = write_json(
        tmp_path,
        "checkins.json",
        [
            {
                "member_code": "M-01",
                "on_date": day_offset(0),
                "sleep_minutes": 450,
                "fatigue": 2,
                "soreness": 1,
                "illness": False,
                "notes": "",
            }
        ],
    )
    imported = cli.ok("import", "checkins", str(checkin_file))
    assert isinstance(imported, dict)
    assert imported["imported"] == [f"M-01@{day_offset(0)}"]

    standdown_file = write_json(
        tmp_path,
        "standdowns.json",
        [
            {
                "code": "SD-02",
                "member_code": "M-01",
                "ordered_by_code": "M-01",
                "starts_on": day_offset(3),
                "ends_on": day_offset(4),
                "reason": "personal",
                "status": "cleared",
                "cleared_by_code": "M-01",
                "cleared_on": day_offset(0),
                "notes": "",
            }
        ],
    )
    result = answer(cli, 1, "import", "standdowns", str(standdown_file))
    assert isinstance(result, dict)
    failures = result["failures"]
    assert isinstance(failures, list)
    assert failures[0]["error"] == "standdown_status_not_importable"

    action_file = write_json(
        tmp_path,
        "actions.json",
        [
            {
                "code": "ACT-02",
                "debrief_code": "DB-01",
                "incident_code": "INC-01",
                "title": "Update rope log",
                "owner_code": "M-01",
                "due_on": day_offset(7),
                "priority": "high",
                "status": "open",
                "completed_on": None,
                "evidence": "",
            },
            {
                "code": "ACT-03",
                "debrief_code": "DB-01",
                "incident_code": "INC-01",
                "title": "Already done",
                "owner_code": "M-01",
                "due_on": day_offset(7),
                "priority": "normal",
                "status": "done",
                "completed_on": day_offset(0),
                "evidence": "filed",
            },
        ],
    )
    result = answer(cli, 1, "import", "actions", str(action_file))
    assert isinstance(result, dict)
    assert result["imported"] == ["ACT-02"]
    failures = result["failures"]
    assert isinstance(failures, list)
    assert failures[0]["error"] == "action_status_not_importable"


def test_repair_and_lesson_exports(cli: Cli) -> None:
    seed_hill(cli)
    cli.ok(
        "terrain",
        "repair-add",
        "REP-01",
        *flags(segment="SEG-01", title="Re-tension rope", priority="critical"),
    )
    repairs = export_records(cli, "repairs")
    assert len(repairs) == 1
    assert repairs[0]["segment_code"] == "SEG-01"
    assert repairs[0]["priority"] == "critical"
    assert repairs[0]["status"] == "open"
    lessons = export_records(cli, "lessons")
    assert lessons == []


def test_segment_export_csv_headers(cli: Cli) -> None:
    seed_hill(cli)
    code, out, err = cli.run("export", "segments", "--format", "csv")
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[0] == (
        "code,zone_code,name,kind,length_m,status,check_interval_days,installed_on,notes"
    )
    assert lines[1].startswith("SEG-01,T-01,North rope,rope_line,400,ok,7,")
