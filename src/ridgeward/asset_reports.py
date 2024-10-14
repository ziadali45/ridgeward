"""Capital asset reports: schedule, portfolio, open recalls.

Split from assets, which keeps the register itself. The
schedule states one asset's depreciation rows, the portfolio
rolls book value and counts up by status and kind, and open
recall codes name the assets a recall still quarantines.
All three read the register; none of them writes to it.
"""

from __future__ import annotations

from ridgeward import depreciation, records, timeutil
from ridgeward.asset_list import list_assets
from ridgeward.assets import get_asset


def asset_schedule(conn: records.Connection, code: str) -> dict[str, object]:
    asset = get_asset(conn, code)
    rows = depreciation.depreciation_schedule(asset)
    return {
        "code": asset["code"],
        "depreciation_method": asset["depreciation_method"],
        "purchase_cost_cents": asset["purchase_cost_cents"],
        "salvage_cents": asset["salvage_cents"],
        "depreciable_base_cents": int(str(asset["purchase_cost_cents"]))
        - int(str(asset["salvage_cents"])),
        "total_depreciation_cents": sum(int(str(row["depreciation_cents"])) for row in rows),
        "rows": rows,
    }


def portfolio(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    held = list_assets(conn, as_of=timeutil.format_date(when))

    def grouped(key: str) -> dict[str, dict[str, int]]:
        buckets: dict[str, dict[str, int]] = {}
        for asset in held:
            bucket = buckets.setdefault(
                str(asset[key]),
                {"count": 0, "cost_cents": 0, "accumulated_cents": 0, "book_value_cents": 0},
            )
            bucket["count"] += 1
            bucket["cost_cents"] += int(str(asset["purchase_cost_cents"]))
            bucket["accumulated_cents"] += int(str(asset["accumulated_depreciation_cents"]))
            bucket["book_value_cents"] += int(str(asset["book_value_cents"]))
        return buckets

    in_service = [a for a in held if a["status"] == "in_service"]
    lifecycle = conn.execute(
        "SELECT (SELECT COUNT(*) FROM recall_notices WHERE status = 'open') AS open_recalls, "
        "(SELECT COUNT(*) FROM purchase_orders "
        "WHERE status IN ('sent', 'partially_received')) AS open_orders, "
        "(SELECT COALESCE(SUM((l.quantity - l.received_quantity) * l.unit_cost_cents), 0) "
        "FROM purchase_order_lines l JOIN purchase_orders o ON o.id = l.order_id "
        "WHERE o.status IN ('sent', 'partially_received')) AS orders_outstanding_cents, "
        "(SELECT COALESCE(SUM(cost_covered_cents), 0) FROM warranty_claims "
        "WHERE status IN ('approved', 'resolved')) AS warranty_covered_cents"
    ).fetchone()
    claim_rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM warranty_claims GROUP BY status"
    ).fetchall()
    return {
        "as_of": timeutil.format_date(when),
        "asset_count": len(held),
        "total_cost_cents": sum(int(str(a["purchase_cost_cents"])) for a in held),
        "total_book_value_cents": sum(int(str(a["book_value_cents"])) for a in held),
        "in_service_book_value_cents": sum(int(str(a["book_value_cents"])) for a in in_service),
        "by_status": grouped("status"),
        "by_kind": grouped("kind"),
        "fully_depreciated": [a["code"] for a in held if a["fully_depreciated"]],
        "quarantined": [a["code"] for a in held if a["status"] == "quarantined"],
        "open_recalls": int(lifecycle["open_recalls"]),
        "open_purchase_orders": int(lifecycle["open_orders"]),
        "orders_outstanding_cents": int(lifecycle["orders_outstanding_cents"]),
        "warranty_claims_by_status": {row["status"]: row["n"] for row in claim_rows},
        "warranty_covered_cents": int(lifecycle["warranty_covered_cents"]),
    }


def open_recall_codes(conn: records.Connection, asset_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT r.code FROM recall_assets ra JOIN recall_notices r ON r.id = ra.recall_id "
        "WHERE ra.asset_id = ? AND ra.cleared_on IS NULL AND r.status = 'open' ORDER BY r.code",
        (asset_id,),
    ).fetchall()
    return [str(row["code"]) for row in rows]
