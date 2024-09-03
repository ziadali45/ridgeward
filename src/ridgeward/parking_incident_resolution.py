"""Resolving lot incidents, including towing a vehicle out.

Resolving states what was done; towing names the tow company
and the exact-cent fee, and when the towed plate is still
scanned inside that lot, the tow closes the entry in the same
transaction so occupancy never counts a car already gone.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import parking_incidents, records, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.vocab_parking import INCIDENT_OUTCOMES, MAX_TOW_FEE_CENTS


def resolve_incident(
    store: Store,
    actor: str,
    code: str,
    *,
    outcome: str,
    resolution: str | None = None,
    resolved_at: str | None = None,
    tow_company: str | None = None,
    tow_fee_cents: int = 0,
) -> dict[str, object]:
    """Resolve an open incident, or tow the vehicle it names.

    A tow names its company and fee and closes the matching inside
    entry at the tow moment with no exit fee: the tow fee is the
    charge, and billing hourly rent on a car the mountain removed
    would double-count the same afternoon.
    """
    clean_outcome = validation.require_choice(outcome, "outcome", INCIDENT_OUTCOMES)
    clean_resolution = dc.require_reason(resolution, "resolve an incident")
    resolved = dc.moment(resolved_at, "resolved_at")
    fee = validation.require_int(
        tow_fee_cents, "tow_fee_cents", minimum=0, maximum=MAX_TOW_FEE_CENTS
    )
    company = validation.optional_text(tow_company, "tow_company", max_length=160)
    if clean_outcome == "towed" and not company:
        raise ValidationError("a tow requires --tow-company", code="tow_company_required")
    if clean_outcome == "resolved" and (company or fee):
        raise ValidationError(
            "tow company and fee belong to a tow outcome", code="tow_fields_on_resolve"
        )
    with store.write_transaction():
        incident = parking_incidents.get_incident(store.conn, code)
        records.require_status(incident, "open", "parking incident")
        occurred = timeutil.parse_stored_datetime(str(incident["occurred_at"]))
        if resolved < occurred:
            raise ValidationError(
                "resolved_at must not be before occurred_at", code="invalid_resolution_time"
            )
        entry_pk: int | None = None
        if clean_outcome == "towed" and incident["plate"]:
            entry = store.conn.execute(
                "SELECT e.id AS entry_pk, e.code AS entry_code, e.entered_at AS entered_at "
                "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
                "WHERE l.code = ? AND e.plate = ? AND e.status = 'inside' "
                "ORDER BY e.code LIMIT 1",
                (incident["lot_code"], incident["plate"]),
            ).fetchone()
            if entry is not None:
                entered = timeutil.parse_stored_datetime(str(entry["entered_at"]))
                duration = max(0, int((resolved - entered).total_seconds()) // 60)
                entry_pk = int(entry["entry_pk"])
                store.update_stamped(
                    actor,
                    "tow",
                    "parking_entry",
                    entry_pk,
                    "UPDATE parking_entries SET status = 'towed', exited_at = ?, "
                    "duration_minutes = ?, updated_at = ? WHERE id = ?",
                    (timeutil.format_datetime(resolved), duration),
                    {"code": entry["entry_code"], "incident": incident["code"]},
                )
        store.update_stamped(
            actor,
            "resolve",
            "parking_incident",
            records.record_id(incident),
            "UPDATE parking_incidents SET status = ?, entry_id = ?, tow_company = ?, "
            "tow_fee_cents = ?, resolved_at = ?, resolution = ?, updated_at = ? "
            "WHERE id = ?",
            (
                clean_outcome,
                entry_pk,
                company,
                fee,
                timeutil.format_datetime(resolved),
                clean_resolution,
            ),
            {
                "code": incident["code"],
                "outcome": clean_outcome,
                "tow_fee_cents": fee,
                "resolution": clean_resolution,
            },
        )
    return parking_incidents.get_incident(store.conn, code)
