"""Commerce receivables and unused guest value, split from exposure.

commerce_exposure keeps deposit exposure -- money promised
before service. This module looks the other way: balances
ageing past service across every area that carries a tab, and
the points and sessions guests hold but have not spent, each
figure exact cents or points on a stated anchor date."""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import timeutil
from ridgeward.commerce_receivable_items import receivable_items
from ridgeward.vocab_commerce import AGE_BUCKETS


def receivables_ageing(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
) -> dict[str, object]:
    """Open balances aged from service, bucketed like refunds.

    Each item states its area, code, service day, age, and
    exact balance; rows roll items up per area with the same
    0-7/8-30/31-90/91-plus buckets refund ageing uses, so the
    two reports read side by side. Balances past ninety days
    exit 1.
    """
    anchor = cc.as_of_day(as_of)
    items: list[dict[str, object]] = []
    per_area: dict[str, dict[str, dict[str, int]]] = {}
    combined = cc.blank_buckets(AGE_BUCKETS)
    attention = 0
    for area, code, service_day, balance in receivable_items(conn, cc.day_text(anchor)):
        age = (anchor - timeutil.parse_stored_date(service_day)).days
        label = cc.age_bucket(age)
        buckets = per_area.setdefault(area, cc.blank_buckets(AGE_BUCKETS))
        buckets[label]["count"] += 1
        buckets[label]["cents"] += balance
        combined[label]["count"] += 1
        combined[label]["cents"] += balance
        attention += 1 if age > 90 else 0
        items.append(
            {
                "area": area,
                "code": code,
                "service_day": service_day,
                "age_days": age,
                "bucket": label,
                "balance_cents": balance,
            }
        )
    items.sort(key=lambda item: (-int(str(item["age_days"])), str(item["code"])))
    rows = [
        {
            "area": area,
            "items": sum(bucket["count"] for bucket in buckets.values()),
            "balance_cents": sum(bucket["cents"] for bucket in buckets.values()),
            "buckets": cc.bucket_rows(buckets),
        }
        for area, buckets in sorted(per_area.items())
    ]
    return {
        "as_of": cc.day_text(anchor),
        "rows": rows,
        "items": items,
        "totals": {
            "items": len(items),
            "balance_cents": sum(cc.num(item, "balance_cents") for item in items),
            "buckets": cc.bucket_rows(combined),
        },
        "attention": attention,
    }
