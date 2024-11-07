"""Seed hill for terrain/debrief/wellness integration suites.

One seeded hill -- segment, feature, resolved incident, held
debrief with an overdue action, a flagged check-in, and an
active stand-down -- shared by the export/import suite and
the dashboard/metrics/briefing suite.
"""

import json

from conftest import Cli, day_offset, flags, seed_member, seed_zone


def resolve_incident(cli: Cli, code: str, title: str, severity: str) -> None:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(title=title, severity=severity, zone="T-01", lead="M-01"),
    )
    for status in ("dispatched", "on_scene", "resolved"):
        cli.ok("incident", "advance", code, status)


def seed_hill(cli: Cli) -> None:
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
    resolve_incident(cli, "INC-01", "Skier down", "minor")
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


def morning_briefing(cli: Cli) -> dict[str, object]:
    code, briefing, err = cli.json("report", "briefing")
    assert code == 1, err  # not a quiet morning
    assert isinstance(briefing, dict)
    return briefing


def export_records(cli: Cli, kind: str) -> list[dict[str, object]]:
    code, out, err = cli.run("export", kind)
    assert code == 0, err
    payload = json.loads(out)
    assert payload["kind"] == kind
    records = payload["records"]
    assert isinstance(records, list)
    return records
