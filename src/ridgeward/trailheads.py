"""Trailhead registers: capacity and closure rules.

A trailhead caps how many parties may start the same day and cannot
close while parties are still out under its permits.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_TRAILHEAD_SELECT = (
    "SELECT t.*, z.code AS zone_code FROM trailheads t LEFT JOIN zones z ON z.id = t.zone_id "
)

_TRAILHEAD_FIELDS_TEXT = "id code zone_code name status capacity_parties notes"
_TRAILHEAD_FIELDS: tuple[str, ...] = tuple(_TRAILHEAD_FIELDS_TEXT.split())


get_trailhead = records.code_getter(
    _TRAILHEAD_SELECT + "WHERE t.code = ?", _TRAILHEAD_FIELDS, "trailhead", "trailhead_not_found"
)


create_trailhead = creator(
    "trailheads",
    "trailhead",
    "trailhead",
    "duplicate_trailhead_code",
    get_trailhead,
    (
        ("code", validation.code_field("trailhead code")),
        ("name", validation.text("name", 160)),
        ("capacity_parties", validation.bounded("capacity_parties", 500, 1), 20),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None, None),
    ),
    "code zone_id name status capacity_parties notes",
    literals={"status": "open"},
    prepare=lambda store, c: c.__setitem__(
        "zone_id", zones.zone_id(store.conn, str(c["zone_code"])) if c.get("zone_code") else None
    ),
)


def set_trailhead_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.TRAILHEAD_STATUSES)
    with store.write_transaction():
        trailhead = get_trailhead(store.conn, code)
        records.require_status_change(trailhead, clean_status, "trailhead")
        if clean_status == "closed":
            out = store.conn.execute(
                "SELECT COUNT(*) AS n FROM backcountry_permits WHERE trailhead_id = ? "
                "AND status IN ('issued', 'active', 'overdue')",
                (trailhead["id"],),
            ).fetchone()
            if int(out["n"]) > 0:
                raise ConflictError(
                    f"trailhead {trailhead['code']} has {out['n']} party(ies) still "
                    "out; account for them before closing",
                    code="trailhead_parties_out",
                )
        store.execute_audited(
            actor,
            "status",
            "trailhead",
            records.record_id(trailhead),
            "UPDATE trailheads SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), trailhead["id"]),
            {"code": trailhead["code"], "to": clean_status},
        )
    return get_trailhead(store.conn, code)


list_trailheads = listing(
    _TRAILHEAD_SELECT,
    _TRAILHEAD_FIELDS,
    (("status", "t.status", vocab.TRAILHEAD_STATUSES),),
    search_columns=(),
)
