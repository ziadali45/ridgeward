"""Cross-area integration: exports, imports, dashboard, and metrics.

The terrain, debrief, and wellness areas land with their own suites;
this file pins how they surface through the shared operational
plumbing every other area already uses.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from conftest import Cli, flags, seed_member, seed_zone


def _write_json(tmp_path: Path, name: str, payload: object) -> Path:
    target = tmp_path / name
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


def _day(offset: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def _seed(cli: Cli) -> None:
    seed_zone(cli)
    cli.ok("zone", "add", "TP-01", *flags(name="Park", kind="terrain_park"))
    seed_member(cli, "M-01", role="lead")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    cli.ok(
        "terrain",
        "segment-add",
        "SEG-01",
        *flags(
            zone="T-01",
            name="North rope",
            kind="rope_line",
            length_m="400",
            check_interval_days="7",
            installed_on=_day(-30),
        ),
    )
    cli.ok(
        "terrain",
        "feature-add",
        "F-01",
        *flags(
            zone="TP-01",
            name="Big jump",
            kind="jump",
            size_m="12",
            built_on=_day(0),
        ),
    )
    cli.ok(
        "incident",
        "report",
        "INC-01",
        *flags(title="Skier down", severity="minor", zone="T-01", lead="M-01"),
    )
    for status in ("dispatched", "on_scene", "resolved"):
        cli.ok("incident", "advance", "INC-01", status)
    cli.ok(
        "debrief",
        "add",
        "DB-01",
        *flags(
            incident="INC-01",
            facilitator="M-02",
            scheduled_at=f"{_day(-2)}T09:00",
        ),
    )
    cli.ok("debrief", "hold", "DB-01", *flags(held_at=f"{_day(-1)}T09:00"))
    cli.ok(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Restock splints", owner="M-02", due_on=_day(-1)),
    )
    cli.ok(
        "wellness",
        "checkin",
        *flags(member="M-02", sleep_minutes="300", fatigue="5", soreness="3"),
    )
    cli.ok(
        "wellness",
        "standdown-add",
        "SD-01",
        *flags(
            member="M-02",
            ordered_by="M-01",
            starts_on=_day(0),
            ends_on=_day(2),
            reason="fatigue",
        ),
    )


def _export(cli: Cli, kind: str) -> list[dict[str, object]]:
    code, out, err = cli.run("export", kind)
    assert code == 0, err
    payload = json.loads(out)
    assert payload["kind"] == kind
    records = payload["records"]
    assert isinstance(records, list)
    return records


def test_new_area_exports_carry_the_record(cli: Cli) -> None:
    _seed(cli)
    segments = _export(cli, "segments")
    assert len(segments) == 1
    assert segments[0]["code"] == "SEG-01"
    assert segments[0]["zone_code"] == "T-01"
    assert segments[0]["length_m"] == 400
    assert segments[0]["status"] == "ok"
    features = _export(cli, "features")
    assert features[0]["code"] == "F-01"
    assert features[0]["kind"] == "jump"
    assert features[0]["status"] == "open"
    debriefs = _export(cli, "debriefs")
    assert debriefs[0]["incident_code"] == "INC-01"
    assert debriefs[0]["facilitator_code"] == "M-02"
    assert debriefs[0]["action_count"] == 1
    assert debriefs[0]["open_action_count"] == 1
    actions = _export(cli, "actions")
    assert actions[0]["owner_code"] == "M-02"
    assert actions[0]["status"] == "open"
    standdowns = _export(cli, "standdowns")
    assert standdowns[0]["member_code"] == "M-02"
    assert standdowns[0]["ordered_by_code"] == "M-01"
    assert standdowns[0]["status"] == "active"
    checkins = _export(cli, "checkins")
    assert checkins[0]["member_code"] == "M-02"
    assert checkins[0]["fatigue"] == 5
    assert checkins[0]["illness"] is False


def test_segment_and_feature_import_round_trip(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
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
                        "installed_on": _day(-1),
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
                        "installed_on": _day(-1),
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
        f"F-02,TP-01,Flat rail,rail,small,open,{_day(0)},6,\n",
        encoding="utf-8",
    )
    imported = cli.ok("import", "features", str(feature_file))
    assert isinstance(imported, dict)
    assert imported["imported"] == ["F-02"]
    assert imported["failed_count"] == 0


def test_dashboard_counts_new_areas(cli: Cli) -> None:
    _seed(cli)
    board = cli.ok("dashboard")
    assert isinstance(board, dict)
    assert board["segments_needs_repair"] == 0
    assert board["segment_checks_overdue"] == 1
    assert board["boundary_repairs_overdue"] == 0
    assert board["features_closed"] == 0
    assert board["features_maintenance"] == 0
    assert board["debriefs_overdue"] == 0
    assert board["debrief_actions_overdue"] == 1
    assert board["standdowns_active"] == 1
    assert board["wellness_flags_today"] == 1
    assert board["error_events_7d"] == 0


def test_metrics_gauges_cover_new_areas(cli: Cli) -> None:
    _seed(cli)
    payload = cli.ok("metrics")
    assert isinstance(payload, dict)
    gauges = payload["gauges"]
    assert isinstance(gauges, dict)
    assert gauges["segments_needs_repair"] == 0
    assert gauges["debrief_actions_open"] == 1
    assert gauges["standdowns_active"] == 1
    assert gauges["error_events_7d"] == 0
    counts = payload["table_counts"]
    assert isinstance(counts, dict)
    assert counts["boundary_segments"] == 1
    assert counts["debriefs"] == 1
    assert counts["wellness_checkins"] == 1


def test_morning_briefing_collects_attention(cli: Cli) -> None:
    _seed(cli)
    code, briefing, _ = cli.json("report", "briefing")
    assert code == 1  # not a quiet morning
    assert isinstance(briefing, dict)
    assert briefing["quiet"] is False
    attention = briefing["attention"]
    assert isinstance(attention, list)
    items = {(entry["area"], entry["item"]) for entry in attention}
    assert ("terrain", "SEG-01") in items
    assert ("debrief", "ACT-01") in items
    assert ("wellness", "M-02") in items
    assert ("wellness", "SD-01") in items
    assert briefing["attention_count"] == len(attention)
    header = briefing["header"]
    assert isinstance(header, dict)
    assert header["segment_checks_overdue"] == 1
    assert header["standdowns_active"] == 1
    counts = briefing["readiness_counts"]
    assert isinstance(counts, dict)
    assert counts["red"] >= 1
    assert briefing["error_events_7d"] == 0


def test_morning_briefing_quiet_on_empty_database(cli: Cli) -> None:
    code, briefing, _ = cli.json("report", "briefing")
    assert code == 0
    assert isinstance(briefing, dict)
    assert briefing["quiet"] is True
    assert briefing["attention"] == []
    assert briefing["attention_count"] == 0


def test_checkin_standdown_action_imports(cli: Cli, tmp_path: Path) -> None:
    _seed(cli)
    checkin_file = _write_json(
        tmp_path,
        "checkins.json",
        [
            {
                "member_code": "M-01",
                "on_date": _day(0),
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
    assert imported["imported"] == [f"M-01@{_day(0)}"]

    standdown_file = _write_json(
        tmp_path,
        "standdowns.json",
        [
            {
                "code": "SD-02",
                "member_code": "M-01",
                "ordered_by_code": "M-01",
                "starts_on": _day(3),
                "ends_on": _day(4),
                "reason": "personal",
                "status": "cleared",
                "cleared_by_code": "M-01",
                "cleared_on": _day(0),
                "notes": "",
            }
        ],
    )
    code, result, _ = cli.json("import", "standdowns", str(standdown_file))
    assert code == 1
    assert isinstance(result, dict)
    failures = result["failures"]
    assert isinstance(failures, list)
    assert failures[0]["error"] == "standdown_status_not_importable"

    action_file = _write_json(
        tmp_path,
        "actions.json",
        [
            {
                "code": "ACT-02",
                "debrief_code": "DB-01",
                "incident_code": "INC-01",
                "title": "Update rope log",
                "owner_code": "M-01",
                "due_on": _day(7),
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
                "due_on": _day(7),
                "priority": "normal",
                "status": "done",
                "completed_on": _day(0),
                "evidence": "filed",
            },
        ],
    )
    code, result, _ = cli.json("import", "actions", str(action_file))
    assert code == 1
    assert isinstance(result, dict)
    assert result["imported"] == ["ACT-02"]
    failures = result["failures"]
    assert isinstance(failures, list)
    assert failures[0]["error"] == "action_status_not_importable"
