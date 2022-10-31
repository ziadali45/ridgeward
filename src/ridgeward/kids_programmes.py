"""Kids club programmes: half and full days, priced exact.

A programme is the catalogue entry enrolments are sold from:
kind (half or full day), exact-cent price, exact age bounds in
months, a session window in minutes after midnight whose length
must match the kind, and the exact-cent late fee per started 15
minutes. Enrolling snapshots price, window, and late rate, so
repricing a programme never rewrites a session already sold.
Retiring stops new enrolments while leaving sold ones to run.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.kids_common import apply_updates, clean_name, clean_notes, create_coded
from ridgeward.store import Store
from ridgeward.vocab_kids import (
    KIND_DURATION_MINUTES,
    MAX_AGE_MONTHS,
    MAX_LATE_FEE_CENTS,
    MAX_PRICE_CENTS,
    MIN_AGE_MONTHS,
    PROGRAMME_KINDS,
    PROGRAMME_STATUSES,
)

_PROGRAMME_SELECT = (
    "SELECT p.*, "
    "(SELECT COUNT(*) FROM kids_enrolments e WHERE e.programme_id = p.id) "
    "AS enrolments_count, "
    "(SELECT COUNT(*) FROM kids_enrolments e WHERE e.programme_id = p.id "
    "AND e.status = 'enrolled') AS live_enrolments, "
    "(SELECT COALESCE(SUM(e.total_cents - e.refund_cents), 0) FROM kids_enrolments e "
    "WHERE e.programme_id = p.id) AS net_revenue_cents "
    "FROM kids_programmes p "
)
_PROGRAMME_FIELDS_TEXT = (
    "id code name kind price_cents min_age_months max_age_months "
    "start_minute end_minute late_fee_cents status enrolments_count "
    "live_enrolments net_revenue_cents notes"
)
_PROGRAMME_FIELDS: tuple[str, ...] = tuple(_PROGRAMME_FIELDS_TEXT.split())


def _programme_dict(row: sqlite3.Row) -> dict[str, object]:
    record = records.row_dict(row, _PROGRAMME_FIELDS)
    record["duration_minutes"] = int(str(record["end_minute"])) - int(str(record["start_minute"]))
    return record


def get_programme(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _PROGRAMME_SELECT + "WHERE p.code = ?",
        code,
        "kids programme",
        "programme_not_found",
    )
    return _programme_dict(row)


_INT_BOUNDS = {
    "price_cents": (0, MAX_PRICE_CENTS),
    "min_age_months": (MIN_AGE_MONTHS, MAX_AGE_MONTHS),
    "max_age_months": (MIN_AGE_MONTHS, MAX_AGE_MONTHS),
    "start_minute": (0, 1_439),
    "end_minute": (1, 1_440),
    "late_fee_cents": (0, MAX_LATE_FEE_CENTS),
}


def _clean_int(value: int, field: str) -> int:
    low, high = _INT_BOUNDS[field]
    return validation.require_int(value, field, minimum=low, maximum=high)


def _int_cleaner(field: str) -> validation.Cleaner:
    low, high = _INT_BOUNDS[field]
    return validation.bounded(field, high, low)


def _check_shape(kind: str, min_age: int, max_age: int, start: int, end: int) -> None:
    """Age bounds ordered; window length matches the kind sold."""
    if max_age < min_age:
        raise ValidationError(
            f"max_age_months {max_age} is below min_age_months {min_age}",
            code="age_bounds_invalid",
        )
    shortest, longest = KIND_DURATION_MINUTES[kind]
    duration = end - start
    if not shortest <= duration <= longest:
        raise ValidationError(
            f"a {kind} session runs {shortest} to {longest} minutes, got {duration} "
            f"from minute {start} to {end}",
            code="session_window_invalid",
        )


def create_programme(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    price_cents: int,
    min_age_months: int,
    max_age_months: int,
    start_minute: int,
    end_minute: int,
    late_fee_cents: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "programme code")
    clean_kind = validation.require_choice(kind, "kind", PROGRAMME_KINDS)
    values = (
        clean_code,
        clean_name(name),
        clean_kind,
        _clean_int(price_cents, "price_cents"),
        _clean_int(min_age_months, "min_age_months"),
        _clean_int(max_age_months, "max_age_months"),
        _clean_int(start_minute, "start_minute"),
        _clean_int(end_minute, "end_minute"),
        _clean_int(late_fee_cents, "late_fee_cents"),
        clean_notes(notes),
    )
    _check_shape(clean_kind, values[4], values[5], values[6], values[7])
    with store.write_transaction():
        create_coded(
            store,
            actor,
            table="kids_programmes",
            entity="kids_programme",
            label="kids programme",
            duplicate_code="duplicate_programme_code",
            code=clean_code,
            sql=(
                "INSERT INTO kids_programmes(code, name, kind, price_cents, "
                "min_age_months, max_age_months, start_minute, end_minute, "
                "late_fee_cents, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=values,
        )
    return get_programme(store.conn, clean_code)


def list_programmes(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    return records.filtered_rows(
        conn,
        _PROGRAMME_SELECT,
        _PROGRAMME_FIELDS,
        (
            ("p.kind", validation.optional_choice(kind, "kind", PROGRAMME_KINDS)),
            ("p.status", validation.optional_choice(status, "status", PROGRAMME_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("p.code", "p.name"),
        order_by="p.code",
        mapper=_programme_dict,
    )


# Retiring is terminal: an active programme may retire, never return.
_PROGRAMME_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("retired",), "retired": ()}


def update_programme(
    store: Store,
    actor: str,
    programme_code: str,
    *,
    name: str | None = None,
    price_cents: int | None = None,
    min_age_months: int | None = None,
    max_age_months: int | None = None,
    start_minute: int | None = None,
    end_minute: int | None = None,
    late_fee_cents: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a programme, reprice it, or retire it.

    Kind is identity, not a correction: a half day does not
    become a full day by update, because sold enrolments earned
    their window from the kind. The merged shape is rechecked,
    so moving one window edge cannot break the kind's length.
    """
    updates = validation.collect_updates(
        ("name", name, clean_name),
        ("price_cents", price_cents, _int_cleaner("price_cents")),
        ("min_age_months", min_age_months, _int_cleaner("min_age_months")),
        ("max_age_months", max_age_months, _int_cleaner("max_age_months")),
        ("start_minute", start_minute, _int_cleaner("start_minute")),
        ("end_minute", end_minute, _int_cleaner("end_minute")),
        ("late_fee_cents", late_fee_cents, _int_cleaner("late_fee_cents")),
        ("status", status, validation.choice("status", PROGRAMME_STATUSES)),
        ("notes", notes, clean_notes),
    )
    with store.write_transaction():
        programme = get_programme(store.conn, programme_code)
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != programme["status"]:
            records.require_transition(
                _PROGRAMME_TRANSITIONS,
                str(programme["status"]),
                new_status,
                "kids programme",
                str(programme["code"]),
            )
        merged = {**programme, **updates}
        _check_shape(
            str(merged["kind"]),
            int(str(merged["min_age_months"])),
            int(str(merged["max_age_months"])),
            int(str(merged["start_minute"])),
            int(str(merged["end_minute"])),
        )
        apply_updates(
            store,
            actor,
            table="kids_programmes",
            entity="kids_programme",
            record=programme,
            updates=updates,
        )
    return get_programme(store.conn, programme_code)


def require_active_programme(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A programme that may take an enrolment: exists and active."""
    programme = get_programme(conn, code)
    if programme["status"] != "active":
        raise ConflictError(
            f"programme {programme['code']} is retired and takes no enrolments",
            code="programme_retired",
        )
    return programme
