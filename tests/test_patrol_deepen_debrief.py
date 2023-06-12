"""Patrol-core deepening: debrief action ageing and lesson linkage."""

from conftest import Cli, flags
from debrief_support import add_action


def test_action_ageing_by_priority_and_on_time(held: Cli) -> None:
    add_action(held, "ACT-CRIT", due_on="2026-01-20", priority="critical")
    add_action(held, "ACT-HIGH", due_on="2026-02-10", priority="high")
    add_action(held, "ACT-NORM", due_on="2026-03-01", priority="normal")
    add_action(held, "ACT-DONE", due_on="2026-01-15", priority="normal")
    held.ok(
        "debrief",
        "action-advance",
        "ACT-DONE",
        "done",
        *flags(evidence="Repeater installed", completed_on="2026-01-14"),
    )
    add_action(held, "ACT-LATE", due_on="2026-01-15", priority="low")
    held.ok(
        "debrief",
        "action-advance",
        "ACT-LATE",
        "done",
        *flags(evidence="Signage replaced", completed_on="2026-01-19"),
    )
    code, payload, _ = held.json("debrief", "action-ageing", "--as-of", "2026-02-15")
    assert code == 1  # critical action is 26 days overdue
    assert payload["by_priority"]["critical"] == {
        "not_due": 0,
        "1_to_7": 0,
        "8_to_30": 1,
        "31_to_90": 0,
        "91_plus": 0,
    }
    assert payload["by_priority"]["high"]["1_to_7"] == 1
    assert payload["by_priority"]["normal"]["not_due"] == 1
    assert payload["by_priority"]["low"]["not_due"] == 0
    assert payload["open_actions"] == 3
    assert payload["overdue_actions"] == 2
    assert payload["urgent_overdue_count"] == 2
    assert payload["median_days_overdue"] == 5
    assert payload["oldest_overdue"] == {
        "action_code": "ACT-CRIT",
        "priority": "critical",
        "due_on": "2026-01-20",
        "days_overdue": 26,
    }
    assert payload["done"] == 2
    assert payload["done_on_time"] == 1
    assert payload["done_late"] == 1
    assert payload["on_time_pct_x100"] == 5000
    assert payload["avg_late_days_x100"] == 400


def test_lesson_linkage_flags_unlinked_serious(held: Cli) -> None:
    from debrief_support import add_lesson

    linked = add_lesson(held, category="communication", severity="major")
    add_lesson(
        held,
        category="equipment",
        severity="critical",
        text="Toboggan brake failed inspection",
    )
    add_lesson(held, category="communication", severity="info", text="Briefing ran long")
    add_action(held, "ACT-01", lesson_id=str(linked["id"]))
    code, payload, _ = held.json("debrief", "lesson-linkage")
    assert code == 1
    assert payload["lessons"] == 3
    assert payload["linked_lessons"] == 1
    assert payload["unlinked_lessons"] == 2
    assert payload["linked_pct_x100"] == 3333
    assert payload["by_category"]["communication"] == {
        "lessons": 2,
        "linked": 1,
        "actions": 1,
    }
    assert payload["by_category"]["equipment"]["linked"] == 0
    assert payload["by_severity"]["critical"] == {"lessons": 1, "linked": 0}
    assert payload["repeat_categories"] == []  # one debrief only
    assert payload["unlinked_serious_count"] == 1
    assert payload["unlinked_serious"][0]["category"] == "equipment"
    assert payload["unlinked_serious"][0]["incident_code"] == "INC-01"


def test_debrief_reports_empty(cli: Cli) -> None:
    ageing = cli.ok("debrief", "action-ageing", "--as-of", "2026-02-15")
    assert ageing["open_actions"] == 0
    assert ageing["overdue_actions"] == 0
    assert ageing["urgent_overdue_count"] == 0
    assert ageing["median_days_overdue"] is None
    assert ageing["oldest_overdue"] is None
    assert ageing["on_time_pct_x100"] == 0
    assert ageing["avg_late_days_x100"] is None
    linkage = cli.ok("debrief", "lesson-linkage")
    assert linkage["lessons"] == 0
    assert linkage["linked_pct_x100"] == 0
    assert linkage["repeat_categories"] == []
    assert linkage["unlinked_serious"] == []
    assert ageing["by_priority"]["critical"]["91_plus"] == 0
    assert ageing["done"] == 0
    assert ageing["dropped"] == 0
    assert linkage["linked_lessons"] == 0
    assert linkage["unlinked_serious_count"] == 0
    assert linkage["by_severity"]["critical"]["lessons"] == 0
