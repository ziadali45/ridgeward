"""Avalanche control paths: the named lines missions run on.

Split from avalanche, which keeps control missions. A path is a
coded register row in a zone; missions refuse a retired path, so
the path register and its listing live here where the mission
module and the reports read them directly.
"""

from __future__ import annotations

from ridgeward import records, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.register_lists import listing

_PATH_SELECT = (
    "SELECT p.*, z.code AS zone_code FROM control_paths p JOIN zones z ON z.id = p.zone_id "
)
_PATH_FIELDS = ("id", "code", "zone_code", "name", "status", "aspect", "notes")


get_path = records.code_getter(
    _PATH_SELECT + "WHERE p.code = ?", _PATH_FIELDS, "control path", "control_path_not_found"
)


create_path = creator(
    "control_paths",
    "control_path",
    "control path",
    "duplicate_control_path_code",
    get_path,
    (
        ("code", validation.code_field("control path code")),
        ("name", validation.text("name", 120)),
        ("aspect", validation.optional("aspect", 40), ""),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None),
    ),
    "code zone_id name status aspect notes",
    literals={"status": "active"},
    prepare=zones.zone_prepare,
    detail=lambda c: {"code": c["code"], "zone": c["zone_code"]},
)


list_paths = listing(
    _PATH_SELECT,
    _PATH_FIELDS,
    (
        ("status", "p.status", vocab.CONTROL_PATH_STATUSES),
        ("zone_code", "p.zone_id", lambda conn, v: zones.zone_id(conn, str(v)) if v else None),
    ),
    search_columns=(),
)
