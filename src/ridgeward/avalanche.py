"""Avalanche control paths and missions (operational records).

A mission lead must hold avalanche_level_2 certification valid on the
planned date. Completing a mission requires a recorded result; aborting
requires a reason. This module records what was done and observed; it
contains no instructions for handling control materials.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.errors import CertificationError, ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_PATH_SELECT = (
    "SELECT p.*, z.code AS zone_code FROM control_paths p JOIN zones z ON z.id = p.zone_id "
)
_MISSION_SELECT = (
    "SELECT m.*, p.code AS path_code, z.code AS zone_code, "
    "lead.code AS lead_member_code FROM control_missions m "
    "JOIN control_paths p ON p.id = m.path_id "
    "JOIN zones z ON z.id = p.zone_id "
    "JOIN members lead ON lead.id = m.lead_member_id "
)
_PATH_FIELDS = ("id", "code", "zone_code", "name", "status", "aspect", "notes")
_MISSION_FIELDS_TEXT = (
    "id code path_code zone_code lead_member_code method status planned_at "
    "started_at completed_at result crown_depth_cm release_width_m notes"
)
_MISSION_FIELDS: tuple[str, ...] = tuple(_MISSION_FIELDS_TEXT.split())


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
    prepare=lambda store, c: c.__setitem__(
        "zone_id", zones.zone_id(store.conn, str(c["zone_code"]))
    ),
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
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        path = get_path(store.conn, path_code)
        if path["status"] != "active":
            raise ConflictError(
                f"control path {path['code']} is {path['status']}", code="path_retired"
            )
        lead = members.active_member(store.conn, lead_member_code, "member")
        held = members.valid_certification_kinds(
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
        store.insert_audited(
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
                stamp,
                stamp,
            ),
            {"code": clean_code, "path": path["code"], "method": clean_method},
        )
    return get_mission(store.conn, clean_code)


def advance_mission(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    at: str | None = None,
    result: str | None = None,
    crown_depth_cm: int | None = None,
    release_width_m: int | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = validation.require_choice(new_status, "status", vocab.MISSION_STATUSES)
    clean_result = validation.optional_choice(result, "result", vocab.MISSION_RESULTS)
    clean_crown = validation.optional_int(crown_depth_cm, "crown_depth_cm", minimum=0, maximum=1000)
    clean_width = validation.optional_int(
        release_width_m, "release_width_m", minimum=0, maximum=100000
    )
    clean_note = validation.optional_text(note, "note", max_length=1000)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        mission = get_mission(store.conn, code)
        current = str(mission["status"])
        records.require_transition(
            vocab.MISSION_TRANSITIONS,
            current,
            clean_status,
            "control mission",
            str(mission["code"]),
        )
        if (
            when < timeutil.parse_stored_datetime(str(mission["planned_at"]))
            and clean_status != "aborted"
        ):
            raise ValidationError(
                "mission time must not precede planned_at", code="date_before_report"
            )
        if clean_status == "completed" and clean_result is None:
            raise ValidationError("completing a mission requires --result", code="missing_field")
        if clean_status == "aborted" and not clean_note:
            raise ValidationError("aborting a mission requires --note", code="missing_field")
        if clean_result is not None and clean_status != "completed":
            raise ValidationError(
                "a result can only be recorded when completing a mission", code="result_too_early"
            )
        started_at = (
            timeutil.format_datetime(when)
            if clean_status == "in_progress"
            else mission["started_at"]
        )
        completed_at = (
            timeutil.format_datetime(when)
            if clean_status in ("completed", "aborted")
            else mission["completed_at"]
        )
        notes = mission["notes"]
        if clean_note:
            notes = f"{notes}\n{clean_note}".strip() if notes else clean_note
        store.execute_audited(
            actor,
            "status",
            "control_mission",
            records.record_id(mission),
            "UPDATE control_missions SET status = ?, started_at = ?, completed_at = ?, "
            "result = COALESCE(?, result), crown_depth_cm = COALESCE(?, crown_depth_cm), "
            "release_width_m = COALESCE(?, release_width_m), notes = ?, updated_at = ? "
            "WHERE id = ?",
            (
                clean_status,
                started_at,
                completed_at,
                clean_result,
                clean_crown,
                clean_width,
                notes,
                timeutil.now_stamp(),
                records.record_id(mission),
            ),
            {"code": mission["code"], "from": current, "to": clean_status, "result": clean_result},
        )
    return get_mission(store.conn, code)


list_missions = listing(
    _MISSION_SELECT,
    _MISSION_FIELDS,
    (
        ("status", "m.status", vocab.MISSION_STATUSES),
        (
            "path_code",
            "m.path_id",
            lambda conn, v: records.record_id(get_path(conn, str(v))) if v else None,
        ),
    ),
    search_columns=(),
    order_by="m.planned_at, m.code",
)


def avalanche_summary(conn: records.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM control_missions GROUP BY status ORDER BY status"
    ).fetchall()
    by_result = conn.execute(
        "SELECT result, COUNT(*) AS n FROM control_missions WHERE result IS NOT NULL "
        "GROUP BY result ORDER BY result"
    ).fetchall()
    releases = conn.execute(
        "SELECT COUNT(*) AS n FROM control_missions "
        "WHERE result IN ('small_release', 'large_release', 'partial_release')"
    ).fetchone()
    low_stock = conn.execute(
        "SELECT code, kind, quantity_on_hand, low_threshold FROM material_stock "
        "WHERE quantity_on_hand <= low_threshold ORDER BY code"
    ).fetchall()
    return {
        "missions_by_status": {row["status"]: row["n"] for row in by_status},
        "missions_by_result": {row["result"]: row["n"] for row in by_result},
        "releases": releases["n"],
        "low_stock": [dict(row) for row in low_stock],
    }


def path_history(
    conn: records.Connection,
    *,
    path_code: str | None = None,
    as_of: str | None = None,
    stale_after_days: int = 14,
) -> dict[str, object]:
    """Control history per path: what was done, what released, how long ago.

    Release rate is releases over completed missions in hundredths
    of a percent. A path is stale when its last completed mission
    is at least ``stale_after_days`` before ``as_of`` (or it has
    never completed one and is still active); retired paths are
    listed but never stale. Answers negative while any active
    path is stale.
    """
    threshold = validation.require_int(
        stale_after_days, "stale_after_days", minimum=1, maximum=3650
    )
    moment = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    only_path = records.record_id(get_path(conn, path_code)) if path_code else None
    rows = conn.execute(
        "SELECT p.code AS path_code, p.name, p.status, p.aspect, z.code AS zone_code, "
        "m.status AS mission_status, m.result, m.planned_at, m.completed_at, "
        "m.crown_depth_cm, m.release_width_m, m.method FROM control_paths p "
        "JOIN zones z ON z.id = p.zone_id "
        "LEFT JOIN control_missions m ON m.path_id = p.id "
        "WHERE (? IS NULL OR p.id = ?) ORDER BY p.code, m.planned_at, m.id",
        (only_path, only_path),
    ).fetchall()
    paths: dict[str, dict[str, object]] = {}
    for row in rows:
        entry = paths.setdefault(
            str(row["path_code"]),
            {
                "path_code": row["path_code"],
                "name": row["name"],
                "status": row["status"],
                "aspect": row["aspect"],
                "zone_code": row["zone_code"],
                "missions": 0,
                "completed": 0,
                "aborted": 0,
                "planned": 0,
                "releases": 0,
                "results": dict.fromkeys(vocab.MISSION_RESULTS, 0),
                "methods": {},
                "max_crown_depth_cm": None,
                "max_release_width_m": None,
                "last_completed_at": None,
                "last_result": None,
            },
        )
        if row["mission_status"] is None:
            continue
        entry["missions"] = int(str(entry["missions"])) + 1
        status = str(row["mission_status"])
        if status in ("completed", "aborted", "planned"):
            entry[status] = int(str(entry[status])) + 1
        methods = entry["methods"]
        assert isinstance(methods, dict)
        methods[str(row["method"])] = int(methods.get(str(row["method"]), 0)) + 1
        if row["result"]:
            results = entry["results"]
            assert isinstance(results, dict)
            results[str(row["result"])] = int(results[str(row["result"])]) + 1
            if row["result"] in ("small_release", "large_release", "partial_release"):
                entry["releases"] = int(str(entry["releases"])) + 1
        for key, column in (
            ("max_crown_depth_cm", "crown_depth_cm"),
            ("max_release_width_m", "release_width_m"),
        ):
            if row[column] is not None:
                current = entry[key]
                entry[key] = (
                    max(int(row[column]), int(str(current))) if current else int(row[column])
                )
        if status == "completed" and row["completed_at"]:
            entry["last_completed_at"] = row["completed_at"]
            entry["last_result"] = row["result"]
    history: list[dict[str, object]] = []
    stale_count = 0
    for entry in paths.values():
        completed = int(str(entry["completed"]))
        last = entry["last_completed_at"]
        days_since = (
            (moment - timeutil.parse_stored_datetime(str(last)).date()).days if last else None
        )
        stale = entry["status"] == "active" and (days_since is None or days_since >= threshold)
        stale_count += 1 if stale else 0
        history.append(
            {
                **entry,
                "release_rate_pct_x100": round(10000 * int(str(entry["releases"])) / completed)
                if completed
                else 0,
                "days_since_last_completed": days_since,
                "stale": stale,
            }
        )
    history.sort(key=lambda item: str(item["path_code"]))
    return {
        "as_of": timeutil.format_date(moment),
        "stale_after_days": threshold,
        "paths": history,
        "stale_count": stale_count,
    }
