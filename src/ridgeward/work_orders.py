"""Facility work orders: assignment, blocking, completion, aging.

Exactly one assignee at most: a member or a contractor, never both.
A contractor whose insurance has lapsed on the day the order opens
cannot take it. Completion demands the actual cost in exact cents and
a note; variance against the estimate is derived, in cents and in
basis points rounded to nearest with ties away from zero.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import facilities, facility_contractors, members, records, timeutil, validation
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT w.*, f.code AS facility_code, r.code AS requested_by_code, "
    "a.code AS assigned_member_code, c.code AS contractor_code "
    "FROM work_orders w "
    "JOIN facilities f ON f.id = w.facility_id "
    "JOIN members r ON r.id = w.requested_by_id "
    "LEFT JOIN members a ON a.id = w.assigned_member_id "
    "LEFT JOIN contractors c ON c.id = w.contractor_id "
)
_FIELDS = (
    "id",
    "code",
    "facility_code",
    "title",
    "category",
    "priority",
    "status",
    "requested_by_code",
    "assigned_member_code",
    "contractor_code",
    "opened_on",
    "due_on",
    "estimated_cost_cents",
    "actual_cost_cents",
    "blocked_reason",
    "completion_note",
    "completed_on",
    "notes",
)


def variance_basis_points(estimated: int, actual: int) -> int | None:
    """Signed variance in basis points; None when the estimate is zero."""
    if estimated == 0:
        return None
    numerator = (actual - estimated) * 10_000
    quotient, remainder = divmod(abs(numerator), estimated)
    if remainder * 2 >= estimated:
        quotient += 1
    return quotient if numerator >= 0 else -quotient


def _enrich(order: dict[str, object], as_of: date) -> dict[str, object]:
    opened = timeutil.parse_stored_date(str(order["opened_on"]))
    due = timeutil.parse_stored_date(str(order["due_on"]))
    order["age_days"] = (as_of - opened).days
    order["days_until_due"] = (due - as_of).days
    order["overdue"] = order["status"] in vocab.OPEN_WORK_STATUSES and due < as_of
    actual = order["actual_cost_cents"]
    if actual is None:
        order["variance_cents"] = None
        order["variance_basis_points"] = None
    else:
        estimated = int(str(order["estimated_cost_cents"]))
        order["variance_cents"] = int(str(actual)) - estimated
        order["variance_basis_points"] = variance_basis_points(estimated, int(str(actual)))
    return order


def get_work_order(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE w.code = ?", code, "work order", "work_order_not_found"
    )
    return _enrich(records.row_dict(row, _FIELDS), facilities.parse_day(as_of, "as_of"))


def create_work_order(
    store: Store,
    actor: str,
    code: str,
    *,
    facility_code: str,
    title: str,
    category: str,
    priority: str = "normal",
    requested_by_code: str,
    assigned_member_code: str | None = None,
    contractor_code: str | None = None,
    opened_on: str | None = None,
    due_on: str,
    estimated_cost_cents: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "work order code")
    clean_title = validation.require_text(title, "title", max_length=200)
    clean_category = validation.require_choice(category, "category", vocab.WORK_CATEGORIES)
    clean_priority = validation.require_choice(priority, "priority", vocab.WORK_PRIORITIES)
    estimated = validation.require_int(
        estimated_cost_cents, "estimated_cost_cents", minimum=0, maximum=vocab.MAX_COST_CENTS
    )
    opened = facilities.require_not_future(
        facilities.parse_day(opened_on, "opened_on"), "opened_on"
    )
    due = timeutil.parse_date(due_on, "due_on")
    if due < opened:
        raise ValidationError("due_on must not be before opened_on", code="due_before_opened")
    if assigned_member_code and contractor_code:
        raise ValidationError(
            "assign either a member or a contractor, not both", code="conflicting_fields"
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        facility = facilities.get_facility(store.conn, facility_code)
        requester_pk = members.member_id(store.conn, requested_by_code)
        member_pk = (
            members.member_id(store.conn, assigned_member_code) if assigned_member_code else None
        )
        contractor_pk = None
        if contractor_code:
            contractor = facility_contractors.require_usable_contractor(
                store.conn, contractor_code, opened
            )
            contractor_pk = records.record_id(contractor)
        records.ensure_code_available(
            store.conn, "work_orders", clean_code, "work order", "duplicate_work_order_code"
        )
        store.insert_audited(
            actor,
            "create",
            "work_order",
            "INSERT INTO work_orders(code, facility_id, title, category, priority, status, "
            "requested_by_id, assigned_member_id, contractor_id, opened_on, due_on, "
            "estimated_cost_cents, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                facility["id"],
                clean_title,
                clean_category,
                clean_priority,
                requester_pk,
                member_pk,
                contractor_pk,
                timeutil.format_date(opened),
                timeutil.format_date(due),
                estimated,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "facility": facility["code"]},
        )
    return get_work_order(store.conn, clean_code, as_of=timeutil.format_date(opened))


def list_work_orders(
    conn: sqlite3.Connection,
    *,
    facility_code: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    contractor_code: str | None = None,
    assigned_member_code: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.WORK_STATUSES)
    clean_priority = validation.optional_choice(priority, "priority", vocab.WORK_PRIORITIES)
    clean_category = validation.optional_choice(category, "category", vocab.WORK_CATEGORIES)
    facility_pk = facilities.facility_id(conn, facility_code) if facility_code else None
    contractor_pk = (
        records.record_id(facility_contractors.get_contractor(conn, contractor_code))
        if contractor_code
        else None
    )
    member_pk = members.member_id(conn, assigned_member_code) if assigned_member_code else None
    when = facilities.parse_day(as_of, "as_of")
    rows = records.list_rows(
        conn,
        _SELECT + "WHERE (? IS NULL OR w.facility_id = ?) AND (? IS NULL OR w.status = ?) "
        "AND (? IS NULL OR w.priority = ?) AND (? IS NULL OR w.category = ?) "
        "AND (? IS NULL OR w.contractor_id = ?) "
        "AND (? IS NULL OR w.assigned_member_id = ?) "
        "ORDER BY w.due_on, w.code",
        (
            facility_pk,
            facility_pk,
            clean_status,
            clean_status,
            clean_priority,
            clean_priority,
            clean_category,
            clean_category,
            contractor_pk,
            contractor_pk,
            member_pk,
            member_pk,
        ),
        _FIELDS,
    )
    return [_enrich(row, when) for row in rows]


def advance_work_order(
    store: Store,
    actor: str,
    code: str,
    *,
    status: str,
    blocked_reason: str = "",
    actual_cost_cents: int | None = None,
    completion_note: str = "",
    completed_on: str | None = None,
) -> dict[str, object]:
    """Move an order through its state machine with terminal gates."""
    clean_status = validation.require_choice(status, "status", vocab.WORK_STATUSES)
    clean_blocked = validation.optional_text(blocked_reason, "blocked_reason", max_length=300)
    clean_note = validation.optional_text(completion_note, "completion_note", max_length=500)
    with store.write_transaction():
        order = get_work_order(store.conn, code)
        records.require_transition(
            vocab.WORK_TRANSITIONS,
            str(order["status"]),
            clean_status,
            "work order",
            str(order["code"]),
        )
        assignments = ["status = ?"]
        values: list[object] = [clean_status]
        if clean_status == "blocked":
            if not clean_blocked:
                raise ValidationError(
                    "a blocked work order needs --blocked-reason", code="blocked_reason_required"
                )
            assignments.append("blocked_reason = ?")
            values.append(clean_blocked)
        elif order["status"] == "blocked":
            assignments.append("blocked_reason = ''")
        if clean_status == "done":
            if actual_cost_cents is None:
                raise ValidationError(
                    "completing a work order needs --actual-cost-cents",
                    code="actual_cost_required",
                )
            actual = validation.require_int(
                actual_cost_cents, "actual_cost_cents", minimum=0, maximum=vocab.MAX_COST_CENTS
            )
            if not clean_note:
                raise ValidationError(
                    "completing a work order needs --completion-note",
                    code="completion_note_required",
                )
            completed = facilities.require_not_future(
                facilities.parse_day(completed_on, "completed_on"), "completed_on"
            )
            if completed < timeutil.parse_stored_date(str(order["opened_on"])):
                raise ValidationError(
                    "completed_on must not precede opened_on", code="completed_before_opened"
                )
            assignments.extend(["actual_cost_cents = ?", "completion_note = ?", "completed_on = ?"])
            values.extend([actual, clean_note, timeutil.format_date(completed)])
        elif actual_cost_cents is not None or clean_note or completed_on:
            raise ValidationError(
                "actual cost and completion note belong to the done transition",
                code="conflicting_fields",
            )
        assignments.append("updated_at = ?")
        values.extend([timeutil.now_stamp(), order["id"]])
        store.conn.execute(
            f"UPDATE work_orders SET {', '.join(assignments)} WHERE id = ?", tuple(values)
        )
        store.audit(
            actor,
            "status",
            "work_order",
            records.record_id(order),
            {"code": order["code"], "status": clean_status},
        )
    return get_work_order(store.conn, code)


def overdue_work_orders(
    conn: sqlite3.Connection, *, as_of: str | None = None, facility_code: str | None = None
) -> list[dict[str, object]]:
    when = facilities.parse_day(as_of, "as_of")
    orders = list_work_orders(conn, facility_code=facility_code, as_of=timeutil.format_date(when))
    overdue = []
    for order in orders:
        if order["overdue"]:
            order["days_overdue"] = -int(str(order["days_until_due"]))
            overdue.append(order)
    return overdue


def aging_report(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Open work bucketed by age, with estimated cents per bucket."""
    when = facilities.parse_day(as_of, "as_of")
    orders = [
        order
        for order in list_work_orders(conn, as_of=timeutil.format_date(when))
        if order["status"] in vocab.OPEN_WORK_STATUSES
    ]
    buckets: list[dict[str, object]] = []
    for label, oldest in vocab.AGING_BUCKETS:
        members_in = [
            order for order in orders if _in_bucket(int(str(order["age_days"])), label, oldest)
        ]
        buckets.append(
            {
                "bucket": label,
                "count": len(members_in),
                "estimated_cost_cents": sum(
                    int(str(order["estimated_cost_cents"])) for order in members_in
                ),
                "codes": [order["code"] for order in members_in],
            }
        )
    return {
        "as_of": timeutil.format_date(when),
        "open_count": len(orders),
        "overdue_count": sum(1 for order in orders if order["overdue"]),
        "buckets": buckets,
    }


def _in_bucket(age: int, label: str, oldest: int | None) -> bool:
    if label == "0_7":
        return age <= 7
    if label == "8_30":
        return 8 <= age <= 30
    if label == "31_90":
        return 31 <= age <= 90
    return oldest is None and age >= 91
