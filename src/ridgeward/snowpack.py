"""Snowpack profiles: pits, layers, and stability tests.

A pit is dug at a place and time; its layers must tile the profile
without overlap and never extend below the declared total depth, so a
profile that cannot physically exist is refused at entry. Stability
tests record fracture behaviour against the same pit.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_stamp, now_utc, parse_datetime
from ridgeward.validation import (
    optional_choice,
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_int,
)

_PIT_SELECT = (
    "SELECT p.*, z.code AS zone_code, m.code AS observer_code FROM snow_pits p "
    "LEFT JOIN zones z ON z.id = p.zone_id "
    "LEFT JOIN members m ON m.id = p.observer_member_id "
)
_PIT_FIELDS = (
    "id",
    "code",
    "zone_code",
    "observer_code",
    "dug_at",
    "elevation_m",
    "aspect",
    "slope_degrees",
    "total_depth_cm",
    "notes",
)
_LAYER_FIELDS = (
    "id",
    "pit_code",
    "depth_top_cm",
    "thickness_cm",
    "hardness",
    "grain_type",
    "temperature_c",
    "notes",
)
_TEST_FIELDS = ("id", "pit_code", "kind", "result", "score", "fracture_depth_cm", "notes")
# Weak-layer grain types a forecaster watches; used by the summary.
WEAK_GRAINS = ("faceted", "depth_hoar", "surface_hoar")


def get_pit(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PIT_SELECT + "WHERE p.code = ?", code, "snow pit", "pit_not_found"
    )
    return records.row_dict(row, _PIT_FIELDS)


def create_pit(
    store: Store,
    actor: str,
    *,
    code: str,
    aspect: str,
    slope_degrees: int,
    total_depth_cm: int,
    dug_at: str | None = None,
    zone_code: str | None = None,
    observer_code: str | None = None,
    elevation_m: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "pit code")
    clean_aspect = require_choice(aspect, "aspect", vocab.ASPECTS)
    clean_slope = require_int(slope_degrees, "slope_degrees", minimum=0, maximum=60)
    clean_depth = require_int(total_depth_cm, "total_depth_cm", minimum=10, maximum=1000)
    dug = parse_datetime(dug_at, "dug_at") if dug_at else now_utc()
    if dug > now_utc():
        raise ValidationError("dug_at must not be in the future", code="date_in_future")
    clean_elevation = optional_int(elevation_m, "elevation_m", minimum=0, maximum=9000)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        observer_pk = members.member_id(store.conn, observer_code) if observer_code else None
        records.ensure_code_available(
            store.conn, "snow_pits", clean_code, label="snow pit", error_code="duplicate_pit_code"
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO snow_pits(code, zone_id, observer_member_id, dug_at, elevation_m, "
            "aspect, slope_degrees, total_depth_cm, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                observer_pk,
                format_datetime(dug),
                clean_elevation,
                clean_aspect,
                clean_slope,
                clean_depth,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "snow_pit", new_id, {"code": clean_code})
    return get_pit(store.conn, clean_code)


def list_pits(
    conn: sqlite3.Connection, *, zone_code: str | None = None, aspect: str | None = None
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_aspect = optional_choice(aspect, "aspect", vocab.ASPECTS)
    return records.list_rows(
        conn,
        _PIT_SELECT + "WHERE (? IS NULL OR p.zone_id = ?) AND (? IS NULL OR p.aspect = ?) "
        "ORDER BY p.dug_at DESC, p.code",
        (zone_pk, zone_pk, clean_aspect, clean_aspect),
        _PIT_FIELDS,
    )


def add_layer(
    store: Store,
    actor: str,
    *,
    pit_code: str,
    depth_top_cm: int,
    thickness_cm: int,
    hardness: str,
    grain_type: str,
    temperature_c: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_top = require_int(depth_top_cm, "depth_top_cm", minimum=0, maximum=1000)
    clean_thickness = require_int(thickness_cm, "thickness_cm", minimum=1, maximum=1000)
    clean_hardness = require_choice(hardness, "hardness", vocab.LAYER_HARDNESS)
    clean_grain = require_choice(grain_type, "grain_type", vocab.GRAIN_TYPES)
    clean_temp = optional_int(temperature_c, "temperature_c", minimum=-40, maximum=5)
    clean_notes = optional_text(notes, "notes")
    with store.write_transaction():
        pit = get_pit(store.conn, pit_code)
        bottom = clean_top + clean_thickness
        if bottom > int(str(pit["total_depth_cm"])):
            raise ValidationError(
                f"layer bottom {bottom} cm exceeds pit depth {pit['total_depth_cm']} cm",
                code="layer_below_pit",
            )
        overlap = store.conn.execute(
            "SELECT id FROM snow_layers WHERE pit_id = ? AND depth_top_cm < ? "
            "AND depth_top_cm + thickness_cm > ?",
            (pit["id"], bottom, clean_top),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"layer {clean_top}-{bottom} cm overlaps an existing layer in pit {pit['code']}",
                code="layer_overlap",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO snow_layers(pit_id, depth_top_cm, thickness_cm, hardness, "
            "grain_type, temperature_c, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                pit["id"],
                clean_top,
                clean_thickness,
                clean_hardness,
                clean_grain,
                clean_temp,
                clean_notes,
                now_stamp(),
            ),
        )
        store.audit(
            actor,
            "layer",
            "snow_pit",
            records.record_id(pit),
            {"code": pit["code"], "depth_top_cm": clean_top, "grain_type": clean_grain},
        )
    row = store.conn.execute(
        "SELECT l.*, p.code AS pit_code FROM snow_layers l JOIN snow_pits p ON p.id = l.pit_id "
        "WHERE l.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _LAYER_FIELDS)


def list_layers(conn: sqlite3.Connection, pit_code: str) -> list[dict[str, object]]:
    pit = get_pit(conn, pit_code)
    return records.list_rows(
        conn,
        "SELECT l.*, p.code AS pit_code FROM snow_layers l JOIN snow_pits p ON p.id = l.pit_id "
        "WHERE l.pit_id = ? ORDER BY l.depth_top_cm",
        (pit["id"],),
        _LAYER_FIELDS,
    )


def add_stability_test(
    store: Store,
    actor: str,
    *,
    pit_code: str,
    kind: str,
    result: str,
    score: int | None = None,
    fracture_depth_cm: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = require_choice(kind, "kind", vocab.STABILITY_TEST_KINDS)
    clean_result = require_choice(result, "result", vocab.STABILITY_RESULTS)
    clean_score = optional_int(score, "score", minimum=0, maximum=100)
    clean_fracture = optional_int(fracture_depth_cm, "fracture_depth_cm", minimum=0, maximum=1000)
    clean_notes = optional_text(notes, "notes")
    if clean_result == "propagation" and clean_fracture is None:
        raise ValidationError(
            "a propagation result needs the fracture_depth_cm it propagated on",
            code="fracture_depth_required",
        )
    if clean_result == "no_fracture" and clean_fracture is not None:
        raise ValidationError(
            "a no_fracture result cannot carry a fracture depth", code="fracture_depth_unexpected"
        )
    with store.write_transaction():
        pit = get_pit(store.conn, pit_code)
        if clean_fracture is not None and clean_fracture > int(str(pit["total_depth_cm"])):
            raise ValidationError(
                f"fracture depth {clean_fracture} cm exceeds pit depth {pit['total_depth_cm']} cm",
                code="fracture_below_pit",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO stability_tests(pit_id, kind, result, score, fracture_depth_cm, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                pit["id"],
                clean_kind,
                clean_result,
                clean_score,
                clean_fracture,
                clean_notes,
                now_stamp(),
            ),
        )
        store.audit(
            actor,
            "stability_test",
            "snow_pit",
            records.record_id(pit),
            {"code": pit["code"], "kind": clean_kind, "result": clean_result},
        )
    row = store.conn.execute(
        "SELECT t.*, p.code AS pit_code FROM stability_tests t "
        "JOIN snow_pits p ON p.id = t.pit_id WHERE t.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _TEST_FIELDS)


def list_stability_tests(conn: sqlite3.Connection, pit_code: str) -> list[dict[str, object]]:
    pit = get_pit(conn, pit_code)
    return records.list_rows(
        conn,
        "SELECT t.*, p.code AS pit_code FROM stability_tests t "
        "JOIN snow_pits p ON p.id = t.pit_id WHERE t.pit_id = ? ORDER BY t.id",
        (pit["id"],),
        _TEST_FIELDS,
    )


def pit_summary(conn: sqlite3.Connection, pit_code: str) -> dict[str, object]:
    """Profile completeness, weak layers, and worst test result."""
    pit = get_pit(conn, pit_code)
    layers = list_layers(conn, pit_code)
    tests = list_stability_tests(conn, pit_code)
    covered = sum(int(str(layer["thickness_cm"])) for layer in layers)
    total = int(str(pit["total_depth_cm"]))
    weak = [
        layer
        for layer in layers
        if layer["grain_type"] in WEAK_GRAINS or layer["hardness"] == "fist"
    ]
    rank = {result: index for index, result in enumerate(vocab.STABILITY_RESULTS)}
    worst = max((str(test["result"]) for test in tests), key=lambda r: rank[r], default=None)
    return {
        "pit": pit,
        "layer_count": len(layers),
        "covered_cm": covered,
        "total_depth_cm": total,
        "coverage_percent": round(100 * covered / total) if total else 0,
        "weak_layers": weak,
        "test_count": len(tests),
        "worst_result": worst,
        "propagation_seen": any(test["result"] == "propagation" for test in tests),
    }
