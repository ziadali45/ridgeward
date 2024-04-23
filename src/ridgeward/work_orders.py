"""Facility work orders: assignment, blocking, completion, aging.

Exactly one assignee at most: a member or a contractor, never both.
A contractor whose insurance has lapsed on the day the order opens
cannot take it. Completion demands the actual cost in exact cents and
a note; variance against the estimate is derived, in cents and in
basis points rounded to nearest with ties away from zero.
"""

from __future__ import annotations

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
__FIELDS_TEXT = (
    "id code facility_code title category priority status requested_by_code "
    "assigned_member_code contractor_code opened_on due_on "
    "estimated_cost_cents actual_cost_cents blocked_reason completion_note "
    "completed_on notes"
)
_FIELDS: tuple[str, ...] = tuple(__FIELDS_TEXT.split())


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
    conn: records.Connection, code: str, *, as_of: str | None = None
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
    clean_notes, stamp = facilities.notes_and_stamp(notes)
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
            {"code": clean_code, "facility": facility["code"], "category": clean_category},
        )
    return get_work_order(store.conn, clean_code, as_of=timeutil.format_date(opened))


def list_work_orders(
    conn: records.Connection,
    *,
    facility_code: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    contractor_code: str | None = None,
    assigned_member_code: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    contractor_pk = (
        records.record_id(facility_contractors.get_contractor(conn, contractor_code))
        if contractor_code
        else None
    )
    clause, values = facilities.where_clause(
        (
            (
                "w.facility_id = ?",
                facilities.facility_id(conn, facility_code) if facility_code else None,
            ),
            ("w.status = ?", validation.optional_choice(status, "status", vocab.WORK_STATUSES)),
            (
                "w.priority = ?",
                validation.optional_choice(priority, "priority", vocab.WORK_PRIORITIES),
            ),
            (
                "w.category = ?",
                validation.optional_choice(category, "category", vocab.WORK_CATEGORIES),
            ),
            ("w.contractor_id = ?", contractor_pk),
            (
                "w.assigned_member_id = ?",
                members.member_id(conn, assigned_member_code) if assigned_member_code else None,
            ),
        )
    )
    rows = records.list_rows(conn, _SELECT + clause + "ORDER BY w.due_on, w.code", values, _FIELDS)
    when = facilities.parse_day(as_of, "as_of")
    return [_enrich(row, when) for row in rows]
