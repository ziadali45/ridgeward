"""Event entries: who races, in which category, with which bib.

An entry snapshots the event fee and must pay it exactly; there is
no discount to reconcile later. Category comes from age on the
start date and sex, never from the entrant's say-so. Confirmed
entries hold capacity spots; once the event is full a new entry
waitlists (or is refused outright when the caller will not wait),
and a withdrawal refunds the leaver in full and promotes the head
of the waitlist in the same transaction. Check-in issues the bib:
an entry races under the number it was checked in with.
"""

from __future__ import annotations

from ridgeward import event_register, records, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab

_ENTRY_SELECT = (
    "SELECT en.*, e.code AS event_code, e.kind AS event_kind, "
    "e.status AS event_status, e.starts_at AS event_starts_at "
    "FROM event_entries en JOIN events e ON e.id = en.event_id "
)
_ENTRY_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code event_code event_kind event_status entrant_name birth_date sex "
    "age_at_start category bib_number status fee_due_cents fee_paid_cents "
    "fee_refunded_cents entered_on checked_in_at withdrawn_on refund_reason notes"
)


def _entry_dict(conn: records.Connection, row: records.Row) -> dict[str, object]:
    entry = records.row_dict(row, _ENTRY_FIELDS)
    entry["net_cents"] = tc.num(entry, "fee_paid_cents") - tc.num(entry, "fee_refunded_cents")
    entry["waitlist_position"] = None
    if entry["status"] == "waitlisted":
        ahead = conn.execute(
            "SELECT COUNT(*) AS n FROM event_entries WHERE event_id = ? "
            "AND status = 'waitlisted' AND id < ?",
            (row["event_id"], row["id"]),
        ).fetchone()
        entry["waitlist_position"] = int(ahead["n"]) + 1
    return entry


def get_entry(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ENTRY_SELECT + "WHERE en.code = ?", code, "event entry", "entry_not_found"
    )
    return _entry_dict(conn, row)


def list_entries(
    conn: records.Connection,
    *,
    event_code: str | None = None,
    status: str | None = None,
    category: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.ENTRY_STATUSES)
    clean_category = validation.optional_text(category, "category", max_length=40) or None
    event_pk = records.record_id(event_register.get_event(conn, event_code)) if event_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _ENTRY_SELECT + "WHERE (? IS NULL OR en.event_id = ?) AND (? IS NULL OR en.status = ?) "
        "AND (? IS NULL OR en.category = ?) "
        "AND (? IS NULL OR en.code LIKE ? ESCAPE '\\' "
        "OR en.entrant_name LIKE ? ESCAPE '\\') "
        "ORDER BY e.starts_at, en.id",
        (
            event_pk,
            event_pk,
            clean_status,
            clean_status,
            clean_category,
            clean_category,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_entry_dict(conn, row) for row in rows]
