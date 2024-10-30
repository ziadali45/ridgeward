"""Avalanche control missions (operational records).

Control paths live in ``avalanche_paths``.

A mission lead must hold avalanche_level_2 certification valid on the
planned date. Completing a mission requires a recorded result; aborting
requires a reason. This module records what was done and observed; it
contains no instructions for handling control materials.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.avalanche_paths import get_path
from ridgeward.errors import CertificationError, ConflictError
from ridgeward.member_certifications import valid_certification_kinds
from ridgeward.register_lists import listing
from ridgeward.store import Store

_MISSION_SELECT = (
    "SELECT m.*, p.code AS path_code, z.code AS zone_code, "
    "lead.code AS lead_member_code FROM control_missions m "
    "JOIN control_paths p ON p.id = m.path_id "
    "JOIN zones z ON z.id = p.zone_id "
    "JOIN members lead ON lead.id = m.lead_member_id "
)
_MISSION_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code path_code zone_code lead_member_code method status planned_at "
    "started_at completed_at result crown_depth_cm release_width_m notes"
)


get_mission = records.code_getter(
    _MISSION_SELECT + "WHERE m.code = ?",
    _MISSION_FIELDS,
    "control mission",
    "control_mission_not_found",
)


def create_mission(
    store: Store,
    actor: str,
    *,
    code: str,
    path_code: str,
    lead_member_code: str,
    method: str,
    planned_at: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "control mission code")
    clean_method = validation.require_choice(method, "method", vocab.CONTROL_METHODS)
    planned = timeutil.parse_datetime(planned_at, "planned_at")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        path = get_path(store.conn, path_code)
        if path["status"] != "active":
            raise ConflictError(
                f"control path {path['code']} is {path['status']}", code="path_retired"
            )
        lead = members.active_member(store.conn, lead_member_code, "member")
        held = valid_certification_kinds(
            store.conn, records.record_id(lead), planned.date()
        )
        if "avalanche_level_2" not in held:
            raise CertificationError(
                f"mission lead {lead['code']} lacks valid avalanche_level_2 "
                f"certification on {planned.date().isoformat()}"
            )
        records.ensure_code_available(
            store.conn,
            "control_missions",
            clean_code,
            "control mission",
            "duplicate_control_mission_code",
        )
        store.insert_stamped(
            actor,
            "create",
            "control_mission",
            "INSERT INTO control_missions(code, path_id, lead_member_id, method, status, "
            "planned_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'planned', ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(path),
                records.record_id(lead),
                clean_method,
                timeutil.format_datetime(planned),
                clean_notes,
            ),
            {"code": clean_code, "path": path["code"], "method": clean_method},
        )
    return get_mission(store.conn, clean_code)


list_missions = listing(
    _MISSION_SELECT,
    _MISSION_FIELDS,
    (
        ("status", "m.status", vocab.MISSION_STATUSES),
        (
            "path_code",
            "m.path_id",
            records.id_filter(get_path),
        ),
    ),
    search_columns=(),
    order_by="m.planned_at, m.code",
)
