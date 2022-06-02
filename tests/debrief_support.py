"""Shared seed builders for the debrief test suites.

Every debrief scenario needs the same cast -- an incident lead, an
independent facilitator, a medic, a dispatcher, and an action owner
-- plus an incident driven through its advance chain to resolved.
Those builders live here once so the suites state only what differs.
All dates sit in January 2026, safely in the past, and reports are
pinned with explicit ``--as-of`` values.
"""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone


def seed_people(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-LEAD", role="lead", certs=())
    seed_member(cli, "M-FAC", role="patroller", certs=())
    seed_member(cli, "M-MED", role="medic", certs=())
    seed_member(cli, "M-DISP", role="dispatcher", certs=())
    seed_member(cli, "M-OWN", role="patroller", certs=())


def seed_resolved_incident(
    cli: Cli,
    code: str = "INC-01",
    *,
    severity: str = "serious",
    lead: str | None = "M-LEAD",
    day: str = "10",
) -> object:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(
            title=f"Incident {code}",
            severity=severity,
            zone="T-01",
            lead=lead,
            reported_at=f"2026-01-{day}T09:00",
        ),
    )
    cli.ok("incident", "advance", code, "dispatched", "--at", f"2026-01-{day}T09:10")
    cli.ok("incident", "advance", code, "on_scene", "--at", f"2026-01-{day}T09:30")
    return cli.ok("incident", "advance", code, "resolved", "--at", f"2026-01-{day}T11:00")


def seed_cancelled_incident(cli: Cli, code: str = "INC-09") -> object:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(
            title="False alarm",
            severity="minor",
            zone="T-01",
            lead="M-LEAD",
            reported_at="2026-01-09T08:00",
        ),
    )
    return cli.ok("incident", "advance", code, "cancelled", "--at", "2026-01-09T08:20")


def seed_debrief(
    cli: Cli,
    code: str = "DB-01",
    *,
    incident: str = "INC-01",
    facilitator: str = "M-FAC",
    scheduled_at: str = "2026-01-12T10:00",
) -> object:
    return cli.ok(
        "debrief",
        "add",
        code,
        *flags(incident=incident, facilitator=facilitator, scheduled_at=scheduled_at),
    )


def seat(
    cli: Cli,
    member: str,
    role: str,
    *,
    debrief: str = "DB-01",
    attended: bool = False,
) -> object:
    return cli.ok(
        "debrief",
        "attendee-add",
        *flags(debrief=debrief, member=member, role=role, attended=attended),
    )


def seed_held_debrief(
    cli: Cli,
    code: str = "DB-01",
    *,
    incident: str = "INC-01",
    facilitator: str = "M-FAC",
    summary: str = "Reviewed the response end to end",
) -> object:
    seed_debrief(cli, code, incident=incident, facilitator=facilitator)
    seat(cli, facilitator, "observer", debrief=code)
    seat(cli, "M-LEAD", "lead", debrief=code)
    cli.ok(
        "debrief",
        "hold",
        code,
        *flags(held_at="2026-01-12T10:05", summary=summary),
    )
    cli.ok("debrief", "attendee-mark", "--debrief", code, "--member", facilitator, "--attended")
    cli.ok("debrief", "attendee-mark", "--debrief", code, "--member", "M-LEAD", "--attended")
    return cli.ok("debrief", "show", code)


def add_lesson(
    cli: Cli,
    *,
    debrief: str = "DB-01",
    category: str = "communication",
    severity: str = "major",
    text: str = "Radio channel was congested",
    recorded_by: str = "M-FAC",
) -> object:
    return cli.ok(
        "debrief",
        "lesson-add",
        *flags(
            debrief=debrief,
            category=category,
            severity=severity,
            text=text,
            recorded_by=recorded_by,
        ),
    )


def add_action(
    cli: Cli,
    code: str = "ACT-01",
    *,
    debrief: str = "DB-01",
    title: str = "Add a repeater channel",
    owner: str = "M-OWN",
    due_on: str = "2026-02-01",
    priority: str = "normal",
    lesson_id: str | None = None,
) -> object:
    return cli.ok(
        "debrief",
        "action-add",
        code,
        *flags(
            debrief=debrief,
            title=title,
            owner=owner,
            due_on=due_on,
            priority=priority,
            lesson_id=lesson_id,
        ),
    )
