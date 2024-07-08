"""Facility safety holds: the restrictions rules impose and lift.

Split from facilities, which keeps the register and its detail
view. A failed service on a critical system (heating, water,
electrical, fire_alarm) restricts its facility until a passing
service clears the last critical failure; generator and septic
failures do not restrict occupancy. A failed fire inspection
closes it until a fire pass. Restrictions record their reason,
so recovery only lifts a hold the rule itself imposed, never a
manual one.
"""

from __future__ import annotations

from ridgeward import records
from ridgeward import vocab_facilities as vocab
from ridgeward.store import Store


def apply_facility_status(
    store: Store, actor: str, facility: dict[str, object], status: str, reason: str
) -> None:
    store.update_stamped(
        actor,
        "status",
        "facility",
        records.record_id(facility),
        "UPDATE facilities SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
        (status, reason),
        {"code": facility["code"], "status": status, "reason": reason},
    )


def critical_failure_open(conn: records.Connection, facility_pk: int) -> bool:
    kinds = ",".join("?" for _ in vocab.CRITICAL_SYSTEM_KINDS)
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM building_systems WHERE facility_id = ? "
        f"AND status = 'out_of_service' AND kind IN ({kinds})",
        (facility_pk, *vocab.CRITICAL_SYSTEM_KINDS),
    ).fetchone()
    return int(row["n"]) > 0


def fire_hold_open(conn: records.Connection, facility_pk: int) -> bool:
    """True when the latest fire inspection failed with no pass since."""
    row = conn.execute(
        "SELECT result FROM facility_inspections WHERE facility_id = ? AND kind = 'fire' "
        "ORDER BY on_date DESC, id DESC LIMIT 1",
        (facility_pk,),
    ).fetchone()
    return row is not None and row["result"] == "fail"


def refresh_facility_hold(store: Store, actor: str, facility_pk: int) -> None:
    """Re-derive a rule-imposed hold after a service or inspection.

    Manual statuses (blank or free-text reason) are left alone; only
    holds this module imposed are lifted or downgraded.
    """
    row = store.conn.execute(
        "SELECT id, code, status, status_reason FROM facilities WHERE id = ?", (facility_pk,)
    ).fetchone()
    facility = records.row_dict(row, ("id", "code", "status", "status_reason"))
    reason = str(facility["status_reason"])
    if reason not in (vocab.RESTRICTION_CRITICAL_SYSTEM, vocab.RESTRICTION_FIRE_INSPECTION):
        return
    if fire_hold_open(store.conn, facility_pk):
        wanted = ("closed", vocab.RESTRICTION_FIRE_INSPECTION)
    elif critical_failure_open(store.conn, facility_pk):
        wanted = ("restricted", vocab.RESTRICTION_CRITICAL_SYSTEM)
    else:
        wanted = ("open", "")
    if (facility["status"], reason) != wanted:
        apply_facility_status(store, actor, facility, wanted[0], wanted[1])
