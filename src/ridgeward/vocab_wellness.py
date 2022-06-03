"""Wellness vocabularies: check-ins, exposure, stand-downs, readiness.

Kept apart from ``vocab`` so the wellness area owns its controlled
values in one place; wellness modules import this module directly.
Thresholds are minutes, never float hours, so every comparison the
reports make is exact integer arithmetic.
"""

from __future__ import annotations

# Field exposure kinds. ``patrol`` and ``rescue`` are operational duty,
# ``training`` and ``avalanche_control`` are planned field work, and
# ``lift_ops`` covers lift evacuation and loading support.
EXPOSURE_KINDS = ("patrol", "rescue", "training", "avalanche_control", "lift_ops")
# One exposure log may span at most a long duty day; longer spans are
# two logs, which keeps overlap checks and totals honest.
MAX_EXPOSURE_MINUTES = 16 * 60
# Plausible field envelope: Everest summit altitude and a generous
# temperature band in exact tenths of a degree Celsius.
MAX_ALTITUDE_M = 8849
MIN_TEMPERATURE_C_X10 = -600
MAX_TEMPERATURE_C_X10 = 500

# Daily check-in scales are 1 (best) to 5 (worst) for fatigue and
# soreness; sleep is exact minutes in a day.
SCALE_MIN = 1
SCALE_MAX = 5
MAX_SLEEP_MINUTES = 1440
# A check-in older than this no longer describes today's member.
CHECKIN_RECENT_DAYS = 2
# Fatigue flag thresholds: high self-reported fatigue or under six
# hours of sleep both put a member on the flag report.
FATIGUE_FLAG_LEVEL = 4
SLEEP_FLAG_MINUTES = 360
# Readiness red lines are stricter than the amber flag thresholds.
SLEEP_RED_MINUTES = 300
FATIGUE_RED_LEVEL = 5
SORENESS_FLAG_LEVEL = 4
# Trailing hours at or above this share of the weekly cap turn a
# member amber before the cap itself is breached (exact per-mille).
HOURS_AMBER_PER_MILLE = 850

STANDDOWN_REASONS = ("fatigue", "illness", "injury", "personal", "other")
# Stored status is active/cleared; ``expired`` is derived from the end
# date at read time and never written, so history stays truthful.
STANDDOWN_STATUSES = ("active", "cleared", "expired")
READINESS_LEVELS = ("green", "amber", "red")
# Assignment statuses that count as duty for rest accounting. Declined
# and no-show assignments never put the member on the mountain.
DUTY_ASSIGNMENT_STATUSES = ("assigned", "confirmed", "completed")
