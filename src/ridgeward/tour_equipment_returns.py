"""Tour avalanche equipment returns and loss fees.

Split from tour_field: issuing a kit and listing issues stay
there; accumulating returns and pricing lost units live here.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.tour_bookings import get_booking
from ridgeward.tour_common import loss_fee_cents
from ridgeward.tour_field import _ISSUE_SELECT, _clean_counts, _issue_dict, _issue_for_booking
from ridgeward.vocab_tour import EQUIPMENT_KINDS


def return_equipment(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    beacon_returned: int = 0,
    shovel_returned: int = 0,
    probe_returned: int = 0,
    beacon_lost: int = 0,
    shovel_lost: int = 0,
    probe_lost: int = 0,
    at: str | None = None,
) -> dict[str, object]:
    """Record returned and lost units against a booking's kit.

    Counts accumulate: a party may bring back two beacons now and
    report the third lost tomorrow. No kind may ever account for
    more units than were issued, and the loss fee is recomputed
    from the cumulative lost counts at exact replacement cents.
    """
    returned_at = dc.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        issue = _issue_for_booking(store.conn, records.record_id(booking))
        if issue is None:
            raise ConflictError(
                f"booking {booking['code']} has no equipment issue to return",
                code="equipment_not_issued",
            )
        party = int(str(booking["party_size"]))
        returning = _clean_counts(
            {"beacon": beacon_returned, "shovel": shovel_returned, "probe": probe_returned},
            party_size=party,
            label="returned",
        )
        losing = _clean_counts(
            {"beacon": beacon_lost, "shovel": shovel_lost, "probe": probe_lost},
            party_size=party,
            label="lost",
        )
        if sum(returning.values()) + sum(losing.values()) == 0:
            raise ValidationError("record at least one returned or lost unit", code="no_changes")
        totals: dict[str, dict[str, int]] = {}
        for kind in EQUIPMENT_KINDS:
            totals[kind] = {
                "returned": int(str(issue[f"{kind}_returned"])) + returning[kind],
                "lost": int(str(issue[f"{kind}_lost"])) + losing[kind],
            }
            accounted = totals[kind]["returned"] + totals[kind]["lost"]
            if accounted > int(str(issue[f"{kind}_issued"])):
                raise ConflictError(
                    f"{kind}: {accounted} returned/lost exceeds "
                    f"{issue[f'{kind}_issued']} issued to booking {booking['code']}",
                    code="return_exceeds_issued",
                )
        fee = loss_fee_cents({kind: totals[kind]["lost"] for kind in EQUIPMENT_KINDS})
        outstanding = sum(
            int(str(issue[f"{kind}_issued"])) - totals[kind]["returned"] - totals[kind]["lost"]
            for kind in EQUIPMENT_KINDS
        )
        closed = outstanding == 0
        store.execute_audited(
            actor,
            "update",
            "tour_equipment_issue",
            int(str(issue["id"])),
            "UPDATE tour_equipment_issues SET beacon_returned = ?, "
            "shovel_returned = ?, probe_returned = ?, beacon_lost = ?, "
            "shovel_lost = ?, probe_lost = ?, loss_fee_cents = ?, "
            "status = ?, returned_at = ?, updated_at = ? WHERE id = ?",
            (
                totals["beacon"]["returned"],
                totals["shovel"]["returned"],
                totals["probe"]["returned"],
                totals["beacon"]["lost"],
                totals["shovel"]["lost"],
                totals["probe"]["lost"],
                fee,
                "returned" if closed else "issued",
                timeutil.format_datetime(returned_at) if closed else None,
                timeutil.now_stamp(),
                issue["id"],
            ),
            {
                "booking": booking["code"],
                "returned": returning,
                "lost": losing,
                "loss_fee_cents": fee,
                "outstanding_total": outstanding,
            },
        )
        row = store.conn.execute(_ISSUE_SELECT + "WHERE e.id = ?", (issue["id"],)).fetchone()
    return _issue_dict(row)
