"""Cross-area integration: exports, imports, dashboard, and metrics.

The terrain, debrief, and wellness areas land with their own suites;
this file pins how they surface through the shared operational
plumbing every other area already uses.
"""

from __future__ import annotations

import json
from pathlib import Path

from conftest import Cli, day_offset, flags, seed_member, seed_zone, write_json


def _resolve_incident(cli: Cli, code: str, title: str, severity: str) -> None:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(title=title, severity=severity, zone="T-01", lead="M-01"),
    )
    for status in ("dispatched", "on_scene", "resolved"):
        cli.ok("incident", "advance", code, status)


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
            installed_on=day_offset(-30),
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
            built_on=day_offset(0),
        ),
    )
    _resolve_incident(cli, "INC-01", "Skier down", "minor")
    cli.ok(
        "debrief",
        "add",
        "DB-01",
        *flags(
            incident="INC-01",
            facilitator="M-02",
            scheduled_at=f"{day_offset(-2)}T09:00",
        ),
    )
    cli.ok("debrief", "hold", "DB-01", *flags(held_at=f"{day_offset(-1)}T09:00"))
    cli.ok(
        "debrief",
        "action-add",
        "ACT-01",
        *flags(debrief="DB-01", title="Restock splints", owner="M-02", due_on=day_offset(-1)),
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
            starts_on=day_offset(0),
            ends_on=day_offset(2),
            reason="fatigue",
        ),
    )


def _briefing(cli: Cli) -> dict[str, object]:
    code, briefing, err = cli.json("report", "briefing")
    assert code == 1, err  # not a quiet morning
    assert isinstance(briefing, dict)
    return briefing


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
    briefing = _briefing(cli)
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
    code, result, _ = cli.json("import", "standdowns", str(standdown_file))
    assert code == 1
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
    code, result, _ = cli.json("import", "actions", str(action_file))
    assert code == 1
    assert isinstance(result, dict)
    assert result["imported"] == ["ACT-02"]
    failures = result["failures"]
    assert isinstance(failures, list)
    assert failures[0]["error"] == "action_status_not_importable"


def test_repair_and_lesson_exports(cli: Cli) -> None:
    _seed(cli)
    cli.ok(
        "terrain",
        "repair-add",
        "REP-01",
        *flags(segment="SEG-01", title="Re-tension rope", priority="critical"),
    )
    repairs = _export(cli, "repairs")
    assert len(repairs) == 1
    assert repairs[0]["segment_code"] == "SEG-01"
    assert repairs[0]["priority"] == "critical"
    assert repairs[0]["status"] == "open"
    lessons = _export(cli, "lessons")
    assert lessons == []


def test_exposure_export_and_overdue_debrief_attention(cli: Cli) -> None:
    _seed(cli)
    cli.ok(
        "wellness",
        "exposure-add",
        *flags(
            member="M-01",
            zone="T-01",
            kind="patrol",
            started_at=f"{day_offset(0)}T08:00",
            ended_at=f"{day_offset(0)}T12:30",
            altitude_m="2800",
            temperature_c_x10="-85",
        ),
    )
    rows = _export(cli, "exposure")
    assert len(rows) == 1
    assert rows[0]["member_code"] == "M-01"
    assert rows[0]["minutes"] == 270
    assert rows[0]["temperature_c_x10"] == -85


def test_error_export_and_overdue_debrief_in_briefing(cli: Cli) -> None:
    _seed(cli)
    assert cli.error("member", "show", "M-99") == "member_not_found"
    rows = _export(cli, "errors")
    assert len(rows) == 1
    assert rows[0]["code"] == "member_not_found"
    assert rows[0]["command"] == "member"
    assert rows[0]["exit_code"] == 1

    _resolve_incident(cli, "INC-02", "Lost skier", "moderate")
    cli.ok(
        "debrief",
        "add",
        "DB-02",
        *flags(
            incident="INC-02",
            facilitator="M-02",
            scheduled_at=f"{day_offset(-3)}T09:00",
        ),
    )
    briefing = _briefing(cli)
    attention = briefing["attention"]
    assert isinstance(attention, list)
    items = {(entry["area"], entry["item"]) for entry in attention}
    assert ("debrief", "DB-02") in items
    assert briefing["error_events_7d"] == 1


def test_briefing_flags_rostered_member_without_checkin(cli: Cli) -> None:
    _seed(cli)
    cli.ok(
        "shift",
        "add",
        "S-01",
        *flags(
            zone="T-01",
            starts_at=f"{day_offset(0)}T08:00",
            ends_at=f"{day_offset(0)}T16:00",
            min_staff="1",
        ),
    )
    cli.ok("shift", "assign", "S-01", "M-01", *flags(role="lead"))
    briefing = _briefing(cli)
    attention = briefing["attention"]
    assert isinstance(attention, list)
    missing = [
        entry for entry in attention if entry["area"] == "wellness" and entry["item"] == "M-01"
    ]
    assert len(missing) == 1
    assert "S-01" in str(missing[0]["detail"])
    assert "no check-in" in str(missing[0]["detail"])


def test_segment_export_csv_headers(cli: Cli) -> None:
    _seed(cli)
    code, out, err = cli.run("export", "segments", "--format", "csv")
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[0] == (
        "code,zone_code,name,kind,length_m,status,check_interval_days,installed_on,notes"
    )
    assert lines[1].startswith("SEG-01,T-01,North rope,rope_line,400,ok,7,")


def test_briefing_header_shape_and_explicit_date(cli: Cli) -> None:
    _seed(cli)
    code, briefing, err = cli.json("report", "briefing", "--on-date", day_offset(0))
    assert code == 1, err
    assert isinstance(briefing, dict)
    assert briefing["on_date"] == day_offset(0)
    header = briefing["header"]
    assert isinstance(header, dict)
    assert set(header) == {
        "active_members",
        "open_zones",
        "closed_zones",
        "open_incidents",
        "equipment_overdue",
        "expired_certifications",
        "forecast_stale_regions",
        "segments_needs_repair",
        "segment_checks_overdue",
        "debrief_actions_overdue",
        "standdowns_active",
        "wellness_flags_today",
        "snow_guns_running",
        "snow_sources_low",
        "facilities_closed",
        "work_orders_overdue",
        "dogs_operational",
        "k9_deployments_open",
        "lifts_operating",
        "lifts_maintenance",
        "lifts_closed",
        "lift_defects_critical_open",
        "instructors_active",
        "bookings_today",
        "rentals_overdue",
        "passes_active",
        "scans_refused_today",
    }
    assert header["active_members"] == 2
    assert header["open_incidents"] == 0
    assert header["wellness_flags_today"] == 1
