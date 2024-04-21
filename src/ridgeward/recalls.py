"""Manufacturer recall notices and quarantine.

Issuing a recall matches register assets by manufacturer, optional model,
and a serial prefix or inclusive serial range; every matched asset still
in service is quarantined in the same transaction. An asset leaves
quarantine only after its recall rows carry an inspection note.
"""

from __future__ import annotations

from ridgeward import assets, records, timeutil, validation, vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_RECALL_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code manufacturer model serial_prefix serial_from serial_to severity "
    "issued_on status description cleared_on"
)
get_recall = records.code_getter(
    "SELECT * FROM recall_notices WHERE code = ?",
    _RECALL_FIELDS,
    "recall notice",
    "recall_not_found",
)


def _matches(recall: dict[str, object], asset: dict[str, object]) -> bool:
    if str(asset["manufacturer"]).lower() != str(recall["manufacturer"]).lower():
        return False
    if recall["model"] and str(asset["model"]).lower() != str(recall["model"]).lower():
        return False
    serial = str(asset["serial_number"]).upper()
    prefix = str(recall["serial_prefix"]).upper()
    if prefix and not serial.startswith(prefix):
        return False
    low = str(recall["serial_from"]).upper()
    high = str(recall["serial_to"]).upper()
    return not (low and not low <= serial <= high)


def issue_recall(
    store: Store,
    actor: str,
    *,
    code: str,
    manufacturer: str,
    severity: str,
    issued_on: str | None = None,
    model: str = "",
    serial_prefix: str = "",
    serial_from: str = "",
    serial_to: str = "",
    description: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "recall code")
    clean_maker = validation.require_text(manufacturer, "manufacturer", max_length=120)
    clean_severity = validation.require_choice(severity, "severity", vocab.RECALL_SEVERITIES)
    issued = timeutil.parse_date(issued_on, "issued_on") if issued_on else timeutil.today_utc()
    if issued > timeutil.today_utc():
        raise ValidationError("issued_on must not be in the future", code="date_in_future")
    clean_model = validation.optional_text(model, "model", max_length=120)
    clean_prefix = validation.optional_text(serial_prefix, "serial_prefix", max_length=64)
    clean_from = validation.optional_text(serial_from, "serial_from", max_length=64)
    clean_to = validation.optional_text(serial_to, "serial_to", max_length=64)
    if bool(clean_from) != bool(clean_to):
        raise ValidationError(
            "serial_from and serial_to must be given together", code="serial_range_incomplete"
        )
    if clean_from and clean_from.upper() > clean_to.upper():
        raise ValidationError(
            f"serial_from {clean_from} is after serial_to {clean_to}", code="serial_range_reversed"
        )
    if not clean_prefix and not clean_from:
        raise ValidationError(
            "a recall needs a serial_prefix or a serial_from/serial_to range",
            code="serial_scope_required",
        )
    clean_description = validation.optional_text(description, "description", max_length=1000)
    stamp = timeutil.now_stamp()
    affected: list[str] = []
    quarantined: list[str] = []
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "recall_notices", clean_code, "recall notice", "duplicate_recall_code"
        )
        recall_id = store.insert_audited(
            actor,
            "create",
            "recall_notice",
            "INSERT INTO recall_notices(code, manufacturer, model, serial_prefix, "
            "serial_from, serial_to, severity, issued_on, status, description, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
            (
                clean_code,
                clean_maker,
                clean_model,
                clean_prefix,
                clean_from,
                clean_to,
                clean_severity,
                timeutil.format_date(issued),
                clean_description,
                stamp,
                stamp,
            ),
            {"code": clean_code, "severity": clean_severity},
        )
        recall = get_recall(store.conn, clean_code)
        candidates = assets.list_assets(store.conn, as_of=timeutil.format_date(issued))
        for asset in candidates:
            if asset["status"] not in ("in_service", "quarantined"):
                continue
            if not _matches(recall, asset):
                continue
            affected.append(str(asset["code"]))
            records.insert(
                store.conn,
                "INSERT INTO recall_assets(recall_id, asset_id, quarantined_on, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (recall_id, asset["id"], timeutil.format_date(issued), stamp, stamp),
            )
            if asset["status"] == "in_service":
                store.conn.execute(
                    "UPDATE assets SET status = 'quarantined', updated_at = ? WHERE id = ?",
                    (stamp, asset["id"]),
                )
                quarantined.append(str(asset["code"]))
        store.audit(
            actor,
            "recall_issue",
            "recall_notice",
            recall_id,
            {"code": clean_code, "affected": affected, "quarantined": quarantined},
        )
    result = get_recall(store.conn, clean_code)
    result["affected_assets"] = affected
    result["affected_count"] = len(affected)
    result["quarantined_assets"] = quarantined
    result["quarantined_count"] = len(quarantined)
    return result


def list_recalls(
    conn: records.Connection, *, status: str | None = None, severity: str | None = None
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.RECALL_STATUSES)
    clean_severity = validation.optional_choice(severity, "severity", vocab.RECALL_SEVERITIES)
    rows = records.list_rows(
        conn,
        "SELECT r.*, COUNT(ra.id) AS affected_count, "
        "SUM(CASE WHEN ra.cleared_on IS NULL THEN 1 ELSE 0 END) AS uncleared_count "
        "FROM recall_notices r LEFT JOIN recall_assets ra ON ra.recall_id = r.id "
        "WHERE (? IS NULL OR r.status = ?) AND (? IS NULL OR r.severity = ?) "
        "GROUP BY r.id ORDER BY r.issued_on DESC, r.code",
        (clean_status, clean_status, clean_severity, clean_severity),
        (*_RECALL_FIELDS, "affected_count", "uncleared_count"),
    )
    for row in rows:
        row["uncleared_count"] = int(str(row["uncleared_count"] or 0))
    return rows
