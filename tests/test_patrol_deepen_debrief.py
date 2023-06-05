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
