"""Events vocabularies: competitions, entries, results, protests.

Money is exact integer cents and finish times are exact integer
milliseconds; nothing in this area is ever a float. An event earns
``full`` when its confirmed entries reach capacity and earns it back
to ``open`` when a spot frees; staff never set ``full`` by hand.
``completed`` is earned only when every confirmed entry carries a
result (a DNS result counts) and no protest is still open, and
``cancelled`` refunds every live entry exactly what it paid.
"""

from __future__ import annotations

EVENT_KINDS = ("race", "freestyle", "enduro", "festival", "clinic")
# Youngest entrant age in whole years on the start date, per kind: an
# enduro course is no place for a child, a festival takes everyone.
KIND_MIN_AGE: dict[str, int] = {
    "race": 8,
    "freestyle": 8,
    "enduro": 14,
    "festival": 0,
    "clinic": 4,
}
MAX_ENTRANT_AGE = 99
MAX_ENTRY_FEE_CENTS = 10_000_000
MAX_CAPACITY = 10_000
MAX_COURSE_LENGTH_M = 200_000
MAX_COURSE_VERTICAL_M = 20_000
MAX_EVENT_DAYS = 7
DEFAULT_PROTEST_WINDOW_MINUTES = 30
MAX_PROTEST_WINDOW_MINUTES = 10_080

EVENT_STATUSES = ("draft", "open", "full", "running", "completed", "cancelled")
# Statuses staff may ask for; ``full`` is earned by capacity alone.
EVENT_MANUAL_STATUSES = ("open", "running", "completed", "cancelled")
EVENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("open", "cancelled"),
    "open": ("full", "running", "cancelled"),
    "full": ("open", "running", "cancelled"),
    "running": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}

OFFICIAL_ROLES = (
    "course_setter",
    "safety_lead",
    "chief_of_race",
    "starter",
    "timer",
    "jury",
)
# Both must be assigned, to different members, before entries open:
# the person who sets the course never signs off its safety alone.
REQUIRED_OFFICIAL_ROLES = ("course_setter", "safety_lead")

SEXES = ("female", "male")
# Age bands on the start date; a category is ``<band>_<sex>``.
AGE_BANDS: tuple[tuple[int, str], ...] = (
    (12, "u12"),
    (16, "u16"),
    (18, "u18"),
    (40, "senior"),
    (MAX_ENTRANT_AGE + 1, "masters"),
)

ENTRY_STATUSES = ("entered", "waitlisted", "checked_in", "withdrawn", "refunded")
# Statuses holding a capacity spot.
CONFIRMED_ENTRY_STATUSES = ("entered", "checked_in")
MAX_BIB_NUMBER = 9_999

RESULT_OUTCOMES = ("finished", "dnf", "dq", "dns")
MAX_FINISH_TIME_MS = 86_400_000

PROTEST_STATUSES = ("filed", "upheld", "rejected")
PROTEST_DECISIONS = ("upheld", "rejected")
REVENUE_GROUPINGS = ("event", "kind", "day")


def category_for(age: int, sex: str) -> str:
    """The competition category an age and sex race in."""
    for ceiling, band in AGE_BANDS:
        if age < ceiling:
            return f"{band}_{sex}"
    return f"masters_{sex}"
