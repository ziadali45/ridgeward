"""JSON and CSV import with loud, per-row validation.

Imports run in one transaction with a savepoint per row: valid rows land,
invalid rows are reported with their position and reason, and the caller
gets a partial result (exit 1) rather than a silent skip or a lost batch.
Unknown fields are refused, never ignored. Register import
declarations live in ``transfer_registers``, workflow imports
(terrain, wellness, debrief) in ``transfer_workflow``, and field
extraction in ``transfer_fields``.
"""

from __future__ import annotations

import csv
import io
import json

from ridgeward.errors import RidgewardError, ValidationError
from ridgeward.records_core import field_tuple
from ridgeward.store import Store
from ridgeward.transfer_registers import _IMPORTERS

# Import choices read as a lookup list, grouped by area then
# alphabetical within the round-08/09 register tail.
IMPORT_KINDS: tuple[str, ...] = field_tuple(
    "members zones equipment teams courses stations vehicles volunteers requirements "
    "assets segments features checkins standdowns actions snowguns snowsources "
    "facilities contractors dogs gates instructors lessonproducts lifts rentalitems "
    "ticketproducts events groups lostitems menuitems venues lots routes "
    "shops retailproducts tourproducts kidsrooms kidsprogrammes "
    "sparooms spatreatments spatherapists fleetservices fleetlicences "
    "lodgeproperties lodgeroomtypes lodgerooms lodgeseasons banquetspaces "
    "banquetpackages banquetcoordinators loyaltytiers loyaltymembers "
    "loyaltyrewards loyaltycampaigns"
)


def _parse_json_payload(text: str, kind: str) -> list[dict[str, object]]:
    """JSON import records, from a bare list or a kind/records object."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            f"import file is not valid JSON: {exc}", code="invalid_json"
        ) from None
    if isinstance(payload, dict):
        payload_kind = payload.get("kind")
        if payload_kind is not None and payload_kind != kind:
            raise ValidationError(
                f"import file holds {payload_kind!r} records, not {kind!r}",
                code="kind_mismatch",
            )
        records = payload.get("records")
    else:
        records = payload
    if not isinstance(records, list):
        raise ValidationError(
            "JSON import must be a list of records or an object with a 'records' list",
            code="invalid_import_shape",
        )
    parsed: list[dict[str, object]] = []
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise ValidationError(
                f"record {index} is not an object", code="invalid_import_shape"
            )
        parsed.append({str(key): value for key, value in record.items()})
    return parsed


def _parse_csv_payload(text: str) -> list[dict[str, object]]:
    """CSV import records keyed by the header row."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValidationError("CSV import has no header row", code="invalid_csv")
    rows: list[dict[str, object]] = []
    for row in reader:
        if None in row:
            raise ValidationError("CSV row has more values than the header", code="invalid_csv")
        rows.append({key: value for key, value in row.items() if key is not None})
    return rows


def parse_import_payload(text: str, kind: str, fmt: str) -> list[dict[str, object]]:
    if kind not in IMPORT_KINDS:
        raise ValidationError(
            f"kind must be one of {', '.join(IMPORT_KINDS)}, got {kind!r}", code="invalid_choice"
        )
    if fmt == "json":
        return _parse_json_payload(text, kind)
    if fmt == "csv":
        return _parse_csv_payload(text)
    raise ValidationError(f"format must be json or csv, got {fmt!r}", code="invalid_choice")


def import_records(
    store: Store, actor: str, kind: str, records: list[dict[str, object]]
) -> dict[str, object]:
    importer = _IMPORTERS.get(kind)
    if importer is None:
        raise ValidationError(
            f"kind must be one of {', '.join(IMPORT_KINDS)}, got {kind!r}", code="invalid_choice"
        )
    if not records:
        raise ValidationError("import contains no records", code="empty_import")
    imported: list[str] = []
    failures: list[dict[str, object]] = []
    with store.write_transaction():
        for index, record in enumerate(records, start=1):
            try:
                with store.savepoint(f"import_row_{index}"):
                    created = importer(store, actor, record)
            except RidgewardError as exc:
                failures.append({"row": index, "error": exc.code, "message": exc.message})
            else:
                imported.append(str(created["code"]))
    return {
        "kind": kind,
        "imported": imported,
        "imported_count": len(imported),
        "failed_count": len(failures),
        "failures": failures,
    }
