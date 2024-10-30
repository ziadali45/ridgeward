"""Fleet inspection items, split from ``fleet_inspections``.

Opening and listing inspections stay there; recording each
daily-check item once -- a failure naming its defect
severity, a pass carrying none -- reads on its own.
"""

from __future__ import annotations

from ridgeward import fleet_common as fc
from ridgeward import timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.fleet_inspections import inspection_view
from ridgeward.store import Store


def add_item(
    store: Store,
    actor: str,
    code: str,
    *,
    item: str,
    result: str,
    severity: str = "none",
    notes: str = "",
) -> dict[str, object]:
    """Record one daily-check item exactly once, severity honest."""
    clean_item = validation.require_choice(item, "item", vocab_fleet.INSPECTION_ITEMS)
    clean_result = validation.require_choice(result, "result", vocab_fleet.INSPECTION_RESULTS)
    clean_severity = validation.require_choice(severity, "severity", vocab_fleet.DEFECT_SEVERITIES)
    if clean_result == "fail" and clean_severity == "none":
        raise ValidationError(
            f"failed item {clean_item} needs a defect severity", code="severity_required"
        )
    if clean_result != "fail" and clean_severity != "none":
        raise ValidationError(
            f"item {clean_item} {clean_result} cannot carry severity {clean_severity}",
            code="severity_not_allowed",
        )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        inspection = inspection_view(store.conn, code)
        if inspection["status"] != "open":
            raise ConflictError(
                f"inspection {code} is {inspection['status']}; items are closed",
                code="inspection_not_open",
            )
        existing = store.conn.execute(
            "SELECT id FROM fleet_inspection_items WHERE inspection_id = ? AND item = ?",
            (inspection["id"], clean_item),
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"inspection {code} already records item {clean_item}",
                code="duplicate_inspection_item",
            )
        line_id = store.insert_audited(
            actor,
            "inspection_item",
            "fleet_inspection",
            "INSERT INTO fleet_inspection_items(inspection_id, item, result, severity, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                inspection["id"],
                clean_item,
                clean_result,
                clean_severity,
                clean_notes,
                timeutil.now_stamp(),
            ),
            lambda line_id: {
                "code": code,
                "line_id": line_id,
                "item": clean_item,
                "result": clean_result,
                "severity": clean_severity,
            },
            entity_id=fc.num(inspection, "id"),
        )
    entry = inspection_view(store.conn, code)
    entry["line_id"] = line_id
    entry["items_remaining"] = len(vocab_fleet.INSPECTION_ITEMS) - fc.num(entry, "items_recorded")
    return entry
