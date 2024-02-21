"""Work order aging: overdue orders and the aging report.

The register and its lifecycle live in work_orders; this module
reads the same rows against a date and buckets open orders by how
long they have waited past their due date."""

from __future__ import annotations

from ridgeward import facilities, records, timeutil
from ridgeward import vocab_facilities as vocab
from ridgeward.work_orders import list_work_orders


def overdue_work_orders(
    conn: records.Connection, *, as_of: str | None = None, facility_code: str | None = None
) -> list[dict[str, object]]:
    when = facilities.parse_day(as_of, "as_of")
    orders = list_work_orders(conn, facility_code=facility_code, as_of=timeutil.format_date(when))
    overdue = []
    for order in orders:
        if order["overdue"]:
            order["days_overdue"] = -int(str(order["days_until_due"]))
            overdue.append(order)
    return overdue


def aging_report(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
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
