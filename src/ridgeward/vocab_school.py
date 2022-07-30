"""Ski school and rental vocabularies.

Money is exact integer cents and time is exact integer minutes
everywhere: a lesson price is ``price_cents`` per student, a booking
total is that price times its student count, cancellation fees and
refunds are whole cents derived by round-half-up integer arithmetic,
and a rental charge is its snapshotted ``daily_rate_cents`` times the
number of started 24-hour periods the item was out. Nothing here is
ever a float, so revenue reports reconcile to the cent.
"""

from __future__ import annotations

# Instructors are patrol members seconded to the school. Certification
# is the teaching level they hold; race coaching needs level2 or above.
CERT_LEVELS = ("level1", "level2", "level3")
CERT_RANK: dict[str, int] = {"level1": 1, "level2": 2, "level3": 3}
RACE_MIN_CERT_RANK = 2
DISCIPLINES = ("ski", "snowboard", "telemark")
# Languages an instructor can teach in, as short codes on the CLI.
LANGUAGES = ("en", "de", "fr", "es", "it", "ar", "ja", "zh")
# An instructor teaches only while active; on_leave and inactive pause
# new bookings without erasing history, retired is terminal.
INSTRUCTOR_STATUSES = ("active", "on_leave", "inactive", "retired")
INSTRUCTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("on_leave", "inactive", "retired"),
    "on_leave": ("active", "inactive", "retired"),
    "inactive": ("active", "retired"),
    "retired": (),
}

# Lesson products. Price is per student; a private lesson is exactly
# one student by definition, a kids lesson is minors only.
PRODUCT_KINDS = ("group", "private", "kids", "race")
PRODUCT_STATUSES = ("active", "retired")
PRODUCT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("retired",),
    "retired": (),
}
MIN_DURATION_MINUTES = 30
MAX_DURATION_MINUTES = 480
MAX_STUDENTS = 20
MAX_PRICE_CENTS = 1_000_000
# Cancellation is free at least this many hours before the lesson
# starts; inside the window the product's fee percent is kept.
FREE_CANCEL_HOURS = 48
DEFAULT_CANCEL_FEE_PCT = 50

# Bookings. A group session is every live booking sharing product,
# instructor, and start time; their student counts together may not
# exceed the product capacity. Any other overlap for the instructor
# is refused outright.
BOOKING_STATUSES = ("booked", "confirmed", "completed", "cancelled", "no_show")
BOOKING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("confirmed", "no_show"),
    "confirmed": ("completed", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
# Statuses that hold the instructor's time and a seat in the session.
BOOKING_LIVE_STATUSES = ("booked", "confirmed")
# Statuses that still occupy the instructor for overlap purposes,
# including a lesson already taught.
BOOKING_OCCUPYING_STATUSES = ("booked", "confirmed", "completed")
ABILITY_LEVELS = ("first_time", "beginner", "intermediate", "advanced", "expert")
MIN_STUDENT_AGE = 3
MAX_STUDENT_AGE = 99
ADULT_AGE = 18

# Rental fleet. ``rented`` is earned by a rental going out and
# released when it comes back; manual moves never enter or leave it.
ITEM_KINDS = ("skis", "boots", "poles", "helmet", "snowboard")
ITEM_STATUSES = ("available", "rented", "maintenance", "retired")
ITEM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("maintenance", "retired"),
    "rented": (),
    "maintenance": ("available", "retired"),
    "retired": (),
}
MAX_DAILY_RATE_CENTS = 100_000
MAX_DAMAGE_CENTS = 1_000_000

RENTAL_STATUSES = ("out", "returned")
# A rental is charged per started period of this many hours.
RENTAL_PERIOD_HOURS = 24
MAX_RENTAL_DAYS = 60

REVENUE_GROUPINGS = ("product", "day")
