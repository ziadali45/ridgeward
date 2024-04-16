"""Parking exits: closing a stay and pricing it.

Split from parking_entries: entry scans and listing stay
there; the exit scan settles the stay against the permit
bound at entry time.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.errors import ValidationError
from ridgeward.parking_common import exit_charges
from ridgeward.parking_entries import get_entry
from ridgeward.parking_lots import get_lot
from ridgeward.store import Store


def exit_entry(
    store: Store,
    actor: str,
    code: str,
    *,
    exited_at: str | None = None,
    lost_ticket: bool = False,
) -> dict[str, object]:
    """Scan a vehicle out and settle its exact-cent charge.

    Exits are allowed from a closed or maintenance lot: closing
    stops arrivals, it never traps the cars already parked. The
    charge is computed from the lot's current rates and the permit
    bound at entry, then stored on the entry so revenue reports
    read what was charged, not what rates say later.
    """
    exited = dc.moment(exited_at, "exited_at")
    with store.write_transaction():
        entry = get_entry(store.conn, code)
        records.require_status(entry, "inside", "parking entry")
        entered = timeutil.parse_stored_datetime(str(entry["entered_at"]))
        if exited < entered:
            raise ValidationError(
                f"exited_at {timeutil.format_datetime(exited)} is before entered_at "
                f"{entry['entered_at']}",
                code="invalid_exit_time",
            )
        lot = get_lot(store.conn, str(entry["lot_code"]))
        duration = int((exited - entered).total_seconds()) // 60
        charges = exit_charges(
            duration_minutes=duration,
            hourly_cents=dc.num(lot, "hourly_cents"),
            grace_minutes=dc.num(lot, "grace_minutes"),
            max_stay_minutes=dc.num(lot, "max_stay_minutes"),
            overstay_cents_per_hour=dc.num(lot, "overstay_cents_per_hour"),
            lost_ticket_fee_cents=dc.num(lot, "lost_ticket_fee_cents"),
            permit_covered=bool(entry["permit_covered"]),
            lost_ticket=lost_ticket,
        )
        store.execute_audited(
            actor,
            "exit",
            "parking_entry",
            records.record_id(entry),
            "UPDATE parking_entries SET status = 'exited', exited_at = ?, "
            "duration_minutes = ?, base_cents = ?, overstay_minutes = ?, "
            "overstay_hours = ?, overstay_cents = ?, lost_ticket = ?, "
            "lost_ticket_cents = ?, fee_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(exited),
                duration,
                charges["base_cents"],
                charges["overstay_minutes"],
                charges["overstay_hours"],
                charges["overstay_cents"],
                1 if lost_ticket else 0,
                charges["lost_ticket_cents"],
                charges["fee_cents"],
                timeutil.now_stamp(),
                entry["id"],
            ),
            {
                "code": entry["code"],
                "plate": entry["plate"],
                "fee_cents": charges["fee_cents"],
                "lost_ticket": lost_ticket,
            },
        )
    return get_entry(store.conn, code)
