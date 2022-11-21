"""Spa treatments: duration, price, qualification, safety.

A treatment is the catalogue entry bookings are made from: kind
(massage, facial, body, hydro, manicure, pedicure, ritual),
exact duration minutes, exact-cent price per guest, the single
therapist qualification it requires, and the contraindications
a guest must not attest to. Booking snapshots duration and
price, so repricing or retiming a treatment never rewrites a
booking already sold. Retiring a treatment stops new bookings
while leaving existing ones to run or cancel on their terms.
Contraindications are stored in vocabulary order; an unknown
value or a repeat is refused rather than silently cleaned up,
because a safety list that quietly drops a typo is a hazard.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.spa_common import (
    apply_updates,
    clean_name,
    clean_notes,
    clean_set,
    register,
    stored_list,
)
from ridgeward.store import Store
from ridgeward.vocab_spa import (
    CONTRAINDICATIONS,
    MAX_DURATION_MINUTES,
    MAX_PRICE_CENTS,
    MIN_DURATION_MINUTES,
    QUALIFICATIONS,
    TREATMENT_KINDS,
    TREATMENT_STATUSES,
)

_TREATMENT_SELECT = (
    "SELECT t.*, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.treatment_id = t.id) "
    "AS bookings_count, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.treatment_id = t.id "
    "AND b.status IN ('booked', 'confirmed')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.total_cents - b.refund_cents), 0) "
    "FROM spa_bookings b WHERE b.treatment_id = t.id) AS net_revenue_cents, "
    "(SELECT COUNT(*) FROM spa_packages p WHERE p.treatment_id = t.id "
    "AND p.status = 'active') AS active_packages "
    "FROM spa_treatments t "
)
_TREATMENT_FIELDS_TEXT = (
    "id code name kind duration_minutes price_cents qualification "
    "status bookings_count live_bookings net_revenue_cents "
    "active_packages notes"
)
_TREATMENT_FIELDS: tuple[str, ...] = tuple(_TREATMENT_FIELDS_TEXT.split())
_INT_BOUNDS = {
    "duration_minutes": (MIN_DURATION_MINUTES, MAX_DURATION_MINUTES),
    "price_cents": (0, MAX_PRICE_CENTS),
}
# Retiring is terminal: an active treatment may retire, never return.
_TREATMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("retired",), "retired": ()}


def _treatment_dict(row: sqlite3.Row) -> dict[str, object]:
    treatment = records.row_dict(row, _TREATMENT_FIELDS)
    treatment["contraindications"] = stored_list(row["contraindications"])
    return treatment


get_treatment = mapped_getter(
    _TREATMENT_SELECT + "WHERE t.code = ?", "spa treatment", "treatment_not_found", _treatment_dict
)


def create_treatment(
    store: Store,
    actor: str,
    *,
    code: str,
    duration_minutes: int,
    price_cents: int,
    kind: str,
    name: str,
    qualification: str,
    contraindications: tuple[str, ...] = (),
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "treatment code")
    values = (
        clean_code,
        clean_name(name),
        validation.require_choice(kind, "kind", TREATMENT_KINDS),
        validation.require_int(
            duration_minutes,
            "duration_minutes",
            minimum=MIN_DURATION_MINUTES,
            maximum=MAX_DURATION_MINUTES,
        ),
        validation.require_int(price_cents, "price_cents", minimum=0, maximum=MAX_PRICE_CENTS),
        validation.require_choice(qualification, "qualification", QUALIFICATIONS),
        clean_set(contraindications, "contraindications", CONTRAINDICATIONS),
        clean_notes(notes),
    )
    with store.write_transaction():
        register(
            store,
            actor,
            "treatment",
            clean_code,
            sql=(
                "INSERT INTO spa_treatments(code, name, kind, duration_minutes, "
                "price_cents, qualification, contraindications, status, notes, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=values,
        )
    return get_treatment(store.conn, clean_code)


def list_treatments(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    qualification: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    return records.filtered_rows(
        conn,
        _TREATMENT_SELECT,
        _TREATMENT_FIELDS,
        (
            ("t.kind", validation.optional_choice(kind, "kind", TREATMENT_KINDS)),
            (
                "t.qualification",
                validation.optional_choice(qualification, "qualification", QUALIFICATIONS),
            ),
            ("t.status", validation.optional_choice(status, "status", TREATMENT_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("t.code", "t.name"),
        order_by="t.code",
        mapper=_treatment_dict,
    )


def update_treatment(
    store: Store,
    actor: str,
    treatment_code: str,
    *,
    name: str | None = None,
    duration_minutes: int | None = None,
    price_cents: int | None = None,
    qualification: str | None = None,
    contraindications: tuple[str, ...] | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a treatment, reprice it, or retire it.

    Kind is identity, not a correction: a hydro treatment does
    not become a manicure by update, because its bookings
    earned their room rules from the kind. Retiring follows
    the transition table and is terminal.
    """
    updates = validation.collect_updates(
        ("name", name, clean_name),
        (
            "duration_minutes",
            duration_minutes,
            validation.bounded("duration_minutes", MAX_DURATION_MINUTES, MIN_DURATION_MINUTES),
        ),
        ("price_cents", price_cents, validation.bounded("price_cents", MAX_PRICE_CENTS)),
        ("qualification", qualification, validation.choice("qualification", QUALIFICATIONS)),
        ("status", status, validation.choice("status", TREATMENT_STATUSES)),
        ("notes", notes, clean_notes),
    )
    if contraindications is not None:
        updates["contraindications"] = clean_set(
            contraindications, "contraindications", CONTRAINDICATIONS
        )
    with store.write_transaction():
        treatment = get_treatment(store.conn, treatment_code)
        # The view exposes the set as a list; compare like with like
        # so restating the same contraindications is a no-op.
        comparable = dict(treatment)
        stored = treatment["contraindications"]
        comparable["contraindications"] = ",".join(stored) if isinstance(stored, list) else ""
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != treatment["status"]:
            records.require_transition(
                _TREATMENT_TRANSITIONS,
                str(treatment["status"]),
                new_status,
                "spa treatment",
                str(treatment["code"]),
            )
        apply_updates(
            store,
            actor,
            table="spa_treatments",
            entity="spa_treatment",
            record=comparable,
            updates=updates,
        )
    return get_treatment(store.conn, treatment_code)


def require_active_treatment(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A treatment that may take a new booking: exists and active."""
    treatment = get_treatment(conn, code)
    if treatment["status"] != "active":
        raise ConflictError(
            f"spa treatment {treatment['code']} is retired and takes no bookings",
            code="treatment_retired",
        )
    return treatment
