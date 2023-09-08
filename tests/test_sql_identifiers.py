"""SQL identifier guards: spliced names are checked, values are bound."""

import sqlite3
from datetime import datetime

import pytest

from ridgeward import records, tour_common
from ridgeward.errors import ValidationError


@pytest.mark.parametrize(
    "bad",
    ["members; DROP TABLE members", "member-id", "members--", "1members", "a b", "a'b", ""],
)
def test_require_identifier_refuses_non_plain_names(bad: str) -> None:
    with pytest.raises(ValidationError) as caught:
        records.require_identifier(bad, "table")
    assert caught.value.code == "invalid_table"


def test_require_identifier_accepts_plain_and_qualified_names() -> None:
    assert records.require_identifier("tour_bookings", "table") == "tour_bookings"
    assert records.require_identifier("b.departure_id") == "b.departure_id"


def test_overlap_guard_refuses_bad_table_before_querying() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    with pytest.raises(ValidationError) as caught:
        tour_common.require_no_overlap(
            conn,
            table="tour_bookings; DROP TABLE members",
            column="guide_id",
            owner_pk=1,
            owner_label="guide",
            starts_at=datetime(2026, 1, 1, 9),
            ends_at=datetime(2026, 1, 1, 11),
            occupying=("booked",),
            error_code="guide_overlap",
        )
    assert caught.value.code == "invalid_table"


def test_overlap_guard_binds_occupying_statuses() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE slots (id INTEGER, code TEXT, owner_id INTEGER, "
        "status TEXT, starts_at TEXT, ends_at TEXT)"
    )
    conn.execute(
        "INSERT INTO slots VALUES (1, 'S-01', 7, 'booked', "
        "'2026-01-01T09:00:00', '2026-01-01T11:00:00')"
    )
    # A status carrying a quote is a value, not SQL: it matches
    # nothing instead of breaking out of the IN list.
    tour_common.require_no_overlap(
        conn,
        table="slots",
        column="owner_id",
        owner_pk=7,
        owner_label="owner",
        starts_at=datetime(2026, 1, 1, 10),
        ends_at=datetime(2026, 1, 1, 12),
        occupying=("booked' OR '1'='1",),
        error_code="owner_overlap",
    )


def test_stem_audit_status_refuses_bad_table_before_writing() -> None:
    from typing import cast

    from ridgeward import stem_registers
    from ridgeward.store import Store

    with pytest.raises(ValidationError) as caught:
        stem_registers.audit_status(
            cast(Store, object()),
            "dispatch",
            record={"id": 1, "code": "D-01", "status": "planned"},
            table="tour_departures; DROP TABLE members",
            entity="tour_departure",
            status="cancelled",
            reason="storm",
        )
    assert caught.value.code == "invalid_table"
