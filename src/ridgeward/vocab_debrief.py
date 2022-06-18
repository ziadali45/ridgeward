"""Controlled vocabularies for incident debriefs and lessons learned.

A debrief is the structured review held after an incident resolves or
is cancelled. It is facilitated by someone other than the incident
lead, seats the people who were involved, records lessons while it is
held, and turns those lessons into owned, dated follow-up actions
whose progress is reviewed until they are done or dropped. These
tuples are the only values those records may carry; the domain
modules import them from here directly.
"""

from __future__ import annotations

# Debrief lifecycle. A debrief is scheduled, then held, then closed
# once its close gate passes; cancelling is only possible before it
# is held, because a held review is evidence and cannot be erased.
DEBRIEF_STATUSES = ("scheduled", "held", "closed", "cancelled")
DEBRIEF_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("held", "cancelled"),
    "held": ("closed",),
    "closed": (),
    "cancelled": (),
}
# Incident states terminal enough to review. An incident still being
# worked has no settled facts to debrief yet.
DEBRIEFABLE_INCIDENT_STATUSES = ("resolved", "cancelled")
# Closing needs a real conversation, not a facilitator alone with a
# form: at least this many attendees marked present, the facilitator
# among them.
DEBRIEF_QUORUM = 2

# Why each person is in the room. The facilitator is seated with one
# of these roles too; facilitation is tracked on the debrief itself.
ATTENDEE_ROLES = ("lead", "medic", "dispatcher", "observer", "agency_rep")

# Lesson taxonomy. Categories name the system that produced the
# lesson; severities name how much it should worry the next crew.
LESSON_CATEGORIES = (
    "communication",
    "equipment",
    "medical",
    "terrain",
    "staffing",
    "procedure",
    "other",
)
LESSON_SEVERITIES = ("info", "minor", "major", "critical")

# Follow-up actions. Every action has an owner and a due date from
# the moment it is created, so the close gate never has to chase
# unowned work. Done requires evidence; dropped requires a reason.
ACTION_PRIORITIES = ("low", "normal", "high", "critical")
ACTION_PRIORITY_RANK: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "normal": 2,
    "low": 3,
}
ACTION_STATUSES = ("open", "in_progress", "done", "dropped")
ACTION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "done", "dropped"),
    "in_progress": ("done", "dropped"),
    "done": (),
    "dropped": (),
}
# Statuses that still owe work and can therefore be overdue or stale.
ACTION_OPEN_STATUSES = ("open", "in_progress")

# Progress reviews by someone other than the owner. A blocked verdict
# is the latest word until a newer review replaces it.
REVIEW_VERDICTS = ("on_track", "at_risk", "blocked")
# An open action with no review for this long, due within the window
# below (or already overdue), is reported stale.
STALE_REVIEW_DAYS = 14
STALE_DUE_WITHIN_DAYS = 7
# Overdue aging buckets as (label, first day, last day or None).
AGING_BUCKETS: tuple[tuple[str, int, int | None], ...] = (
    ("0-7", 0, 7),
    ("8-30", 8, 30),
    ("31+", 31, None),
)
# Default look-back for the incident debrief coverage report.
COVERAGE_DEFAULT_DAYS = 90
