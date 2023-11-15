"""Zones: trails, lifts, bowls, and other patrolled areas."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ridgeward import records, validation, vocab
from ridgeward.declared_creates import creator

if TYPE_CHECKING:
    from ridgeward.store import Store

ZONE_FIELDS = ("code", "name", "kind", "difficulty", "status", "elevation_m", "notes")


def _zone_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(row, ("id", *ZONE_FIELDS, "created_at", "updated_at"))


def get_zone(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM zones WHERE code = ?", code, label="zone", error_code="zone_not_found"
    )
    return _zone_dict(row)


def zone_id(conn: records.Connection, code: str) -> int:
    return int(str(get_zone(conn, code)["id"]))


def zone_prepare(store: Store, cleaned: dict[str, object]) -> None:
    """Resolve a declared creator's zone_code to its zone_id column.

    An absent or empty zone_code leaves the column null, for the
    registers whose zone is optional; a stated code must exist.
    """
    code = cleaned.get("zone_code")
    cleaned["zone_id"] = zone_id(store.conn, str(code)) if code else None


create_zone = creator(
    "zones",
    "zone",
    "zone",
    "duplicate_zone_code",
    get_zone,
    (
        ("code", validation.code_field("zone code")),
        ("name", validation.text("name", 120)),
        ("kind", validation.choice("kind", vocab.ZONE_KINDS)),
        ("difficulty", validation.choice("difficulty", vocab.ZONE_DIFFICULTIES), "unrated"),
        ("status", validation.choice("status", vocab.ZONE_STATUSES), "open"),
        ("elevation_m", validation.optional_int_field("elevation_m", 9000), None),
        ("notes", validation.optional("notes"), ""),
    ),
    "code name kind difficulty status elevation_m notes",
)


set_zone_status = records.status_setter(get_zone, vocab.ZONE_STATUSES, "zones", "zone", "zone")


def list_zones(
    conn: records.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    search: str | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.ZONE_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.ZONE_KINDS)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        "SELECT * FROM zones WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR kind = ?) "
        "AND (? IS NULL OR name LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\') "
        "ORDER BY code LIMIT ?",
        (clean_status, clean_status, clean_kind, clean_kind, pattern, pattern, pattern, limit),
    ).fetchall()
    return [_zone_dict(row) for row in rows]
