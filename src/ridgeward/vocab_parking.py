"""Parking and shuttle vocabularies: lots, permits, entries, runs.

Money is exact integer cents and every measure -- spaces, minutes,
passengers, headway -- is an exact integer. Nothing here is a float;
the one rounding rule is the permit refund, pro-rata over whole
validity days and rounded half up to whole cents.

Two states are earned, never stored. A lot is ``full`` only while
its live occupancy (vehicles scanned in and not yet out) reaches
capacity, so an exit un-fills it the moment it lands. A permit is
active only inside its validity window: a season permit sold in
November does nothing in October, however it was paid for, and a
refunded permit does nothing at all.
"""

from __future__ import annotations

LOT_STATUSES = ("open", "closed", "maintenance")
MAX_CAPACITY = 10_000
MAX_HOURLY_CENTS = 100_000
MAX_OVERSTAY_CENTS_PER_HOUR = 100_000
MAX_LOST_TICKET_FEE_CENTS = 1_000_000
MAX_GRACE_MINUTES = 120
# Zero max stay means no limit; a real limit is at least an hour and
# at most a week, so a typo cannot make every car an overstay.
MIN_MAX_STAY_MINUTES = 60
MAX_MAX_STAY_MINUTES = 10_080

PERMIT_KINDS = ("season", "day", "employee")
PERMIT_STATUSES = ("active", "refunded")
MAX_PERMIT_PRICE_CENTS = 10_000_000
MAX_PERMIT_DAYS = 366

SPACE_KINDS = ("standard", "ev", "accessible")
ENTRY_STATUSES = ("inside", "exited", "towed")

ROUTE_STATUSES = ("active", "suspended")
MAX_STOP_SEQUENCE = 200
MAX_STOP_OFFSET_MINUTES = 240
DAY_KINDS = ("daily", "weekday", "weekend")
# Schedule windows are minutes after midnight, exact integers, so a
# 07:30 first departure is stored as 450 and midnight as 1440.
MAX_MINUTE_OF_DAY = 1_440
MIN_HEADWAY_MINUTES = 5
MAX_HEADWAY_MINUTES = 240

RUN_STATUSES = ("scheduled", "completed", "cancelled")
MAX_RUN_SEATS = 200
MAX_RUN_HOURS = 16
MAX_BOARDED = 2_000
# A run departing more than this many minutes late is a problem the
# shuttle report answers negative for; five or fewer is on time.
LATE_RUN_MINUTES = 15
ON_TIME_RUN_MINUTES = 5

INCIDENT_KINDS = ("abandoned", "blocked", "break_in", "collision", "spill", "violation")
INCIDENT_SEVERITIES = ("minor", "major", "critical")
INCIDENT_STATUSES = ("open", "resolved", "towed")
INCIDENT_OUTCOMES = ("resolved", "towed")
MAX_TOW_FEE_CENTS = 1_000_000

REVENUE_GROUPINGS = ("lot", "day")
