"""Billing summary: billed, collected, outstanding, overdue.

The invoice register issues and voids invoices; this module
reads the ledger back as one position -- invoices by status,
exact cents billed on live invoices against cents collected,
and the overdue invoices with their combined balance.
"""

from __future__ import annotations

from ridgeward import records
from ridgeward.billing import list_invoices


def billing_summary(conn: records.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM invoices GROUP BY status"
    ).fetchall()
    totals = conn.execute(
        "SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_lines l "
        "JOIN invoices i ON i.id = l.invoice_id WHERE i.status != 'void') AS billed, "
        "(SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_payments) AS collected"
    ).fetchone()
    overdue = list_invoices(conn, overdue_only=True)
    return {
        "invoices_by_status": {row["status"]: row["n"] for row in by_status},
        "billed_cents": totals["billed"],
        "collected_cents": totals["collected"],
        "outstanding_cents": int(totals["billed"]) - int(totals["collected"]),
        "overdue_invoices": [invoice["code"] for invoice in overdue],
        "overdue_balance_cents": sum(int(str(i["balance_cents"])) for i in overdue),
    }
