"""Commerce school yield: places, minutes, and net per hour."""

from commerce_support import commerce, group_row
from conftest import Cli
from school_support import seed_booking, seed_school_base


def test_school_yield_four_students_six_places(cli: Cli) -> None:
    seed_school_base(cli)
    seed_booking(cli)
    report = commerce(
        cli, "school-yield", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    instructor = group_row(report, "INS-01")
    assert instructor["bookings"] == 1
    assert instructor["students"] == 4
    assert instructor["places"] == 6
    assert instructor["fill_bps"] == 6667
    assert instructor["teaching_minutes"] == 120
    assert instructor["net_cents"] == 18000
    assert instructor["net_per_student_cents"] == 4500
    assert instructor["net_per_teaching_hour_cents"] == 9000
    assert instructor["students_per_lesson_x10"] == 40
    assert group_row(report, "INS-02")["bookings"] == 0
