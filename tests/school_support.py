"""Shared seed builders for the ski school and rental test suites.

The base hill: members M-01 (level3, ski+snowboard, en+de) and M-02
(level1, ski, en) teaching as INS-01 and INS-02; group product
GRP-01 (ski, 120 minutes, 6 students, 4500 cents each, 50 percent
cancel fee); private PRV-01 (ski, 60 minutes, 12000 cents); kids
KID-01 (ski, 90 minutes, 8 students, 3000 cents, 25 percent fee);
race RAC-01 (ski, 180 minutes, 10 students, 8000 cents); skis
SKI-01 at 2500 cents a day and helmet HEL-01 at 700.
"""

from __future__ import annotations

from conftest import Cli, flags, seed_member


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("school", leaf, code, *flags(**{**defaults, **overrides}))


def seed_instructor(cli: Cli, code: str = "INS-01", **overrides: str | None) -> object:
    defaults = {
        "member": "M-01",
        "cert_level": "level3",
        "languages": "en,de",
        "disciplines": "ski,snowboard",
    }
    return _seed(cli, "instructor-add", code, defaults, overrides)


def seed_product(cli: Cli, code: str = "GRP-01", **overrides: str | None) -> object:
    defaults = {
        "name": f"Product {code}",
        "kind": "group",
        "discipline": "ski",
        "duration_minutes": "120",
        "max_students": "6",
        "price_cents": "4500",
        "cancel_fee_pct": "50",
    }
    return _seed(cli, "product-add", code, defaults, overrides)


def seed_booking(cli: Cli, code: str = "BKG-01", **overrides: str | None) -> object:
    defaults = {
        "product": "GRP-01",
        "instructor": "INS-01",
        "starts_at": "2026-01-15T09:00",
        "students_count": "4",
    }
    return _seed(cli, "booking-add", code, defaults, overrides)


def seed_item(cli: Cli, code: str = "SKI-01", **overrides: str | None) -> object:
    defaults = {"kind": "skis", "size": "170cm", "daily_rate_cents": "2500"}
    return _seed(cli, "item-add", code, defaults, overrides)


def seed_rental(cli: Cli, code: str = "RNT-01", **overrides: str | None) -> object:
    defaults = {
        "item": "SKI-01",
        "customer_name": "Walk In",
        "out_at": "2026-01-15T08:00",
        "due_at": "2026-01-16T08:00",
    }
    return _seed(cli, "rental-out", code, defaults, overrides)


def seed_school_base(cli: Cli) -> None:
    """Two instructors, four products, two fleet items, no bookings."""
    seed_member(cli, "M-01")
    seed_member(cli, "M-02")
    seed_instructor(cli)
    seed_instructor(
        cli,
        "INS-02",
        member="M-02",
        cert_level="level1",
        languages="en",
        disciplines="ski",
    )
    seed_product(cli)
    seed_product(
        cli,
        "PRV-01",
        kind="private",
        duration_minutes="60",
        max_students="1",
        price_cents="12000",
    )
    seed_product(
        cli,
        "KID-01",
        kind="kids",
        duration_minutes="90",
        max_students="8",
        price_cents="3000",
        cancel_fee_pct="25",
    )
    seed_product(
        cli,
        "RAC-01",
        kind="race",
        duration_minutes="180",
        max_students="10",
        price_cents="8000",
    )
    seed_item(cli)
    seed_item(cli, "HEL-01", kind="helmet", size="M", daily_rate_cents="700")


def school_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One school command must fail with exactly this stable code."""
    assert cli.error("school", *args, exit_code=exit_code) == expected


def add_student(cli: Cli, booking: str = "BKG-01", **overrides: str | None) -> object:
    values: dict[str, str | None] = {
        "booking": booking,
        "name": "Adult Student",
        "age": "30",
        "ability_level": "beginner",
        **overrides,
    }
    return cli.ok("school", "student-add", *flags(**values))


def _refused(
    cli: Cli,
    expected: str,
    leaf: str,
    code: str | None,
    defaults: dict[str, str],
    overrides: dict[str, str | None],
    exit_code: int,
) -> None:
    args = (code,) if code else ()
    school_error(
        cli, expected, leaf, *args, *flags(**{**defaults, **overrides}), exit_code=exit_code
    )


def booking_refused(
    cli: Cli, expected: str, code: str = "BKG-01", *, exit_code: int = 1, **overrides: str | None
) -> None:
    """A booking-add refusal against the base group lesson defaults."""
    defaults = {
        "product": "GRP-01",
        "instructor": "INS-01",
        "starts_at": "2026-01-15T09:00",
        "students_count": "1",
    }
    _refused(cli, expected, "booking-add", code, defaults, overrides, exit_code)


def instructor_refused(
    cli: Cli, expected: str, code: str = "INS-01", *, exit_code: int = 1, **overrides: str | None
) -> None:
    defaults = {
        "member": "M-01",
        "cert_level": "level2",
        "languages": "en",
        "disciplines": "ski",
    }
    _refused(cli, expected, "instructor-add", code, defaults, overrides, exit_code)


def product_refused(
    cli: Cli, expected: str, code: str = "GRP-09", *, exit_code: int = 2, **overrides: str | None
) -> None:
    defaults = {
        "name": "Refused Product",
        "kind": "group",
        "discipline": "ski",
        "duration_minutes": "60",
        "max_students": "4",
        "price_cents": "1000",
    }
    _refused(cli, expected, "product-add", code, defaults, overrides, exit_code)


def student_refused(
    cli: Cli, expected: str, *, exit_code: int = 1, **overrides: str | None
) -> None:
    defaults = {"booking": "BKG-01", "name": "Student", "age": "30", "ability_level": "beginner"}
    _refused(cli, expected, "student-add", None, defaults, overrides, exit_code)


def rental_refused(
    cli: Cli, expected: str, code: str = "RNT-01", *, exit_code: int = 1, **overrides: str | None
) -> None:
    defaults = {"item": "SKI-01", "customer_name": "Walk In", "out_at": "2026-01-15T08:00"}
    _refused(cli, expected, "rental-out", code, defaults, overrides, exit_code)
