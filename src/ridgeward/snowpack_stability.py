"""Snowpack stability tests and pit summary.

Split from ``snowpack``: stability test recording and the
pit summary; pit and layer creation stay there."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ValidationError
from ridgeward.snowpack import _TEST_FIELDS, WEAK_GRAINS, get_pit, list_layers
from ridgeward.store import Store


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
    clean_kind = validation.require_choice(kind, "kind", vocab.STABILITY_TEST_KINDS)
    clean_result = validation.require_choice(result, "result", vocab.STABILITY_RESULTS)
    clean_score = validation.optional_int(score, "score", minimum=0, maximum=100)
    clean_fracture = validation.optional_int(
        fracture_depth_cm, "fracture_depth_cm", minimum=0, maximum=1000
    )
    clean_notes = validation.optional_text(notes, "notes")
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
        new_id = store.insert_audited(
            actor,
            "stability_test",
            "snow_pit",
            "INSERT INTO stability_tests(pit_id, kind, result, score, fracture_depth_cm, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                pit["id"],
                clean_kind,
                clean_result,
                clean_score,
                clean_fracture,
                clean_notes,
                timeutil.now_stamp(),
            ),
            {"code": pit["code"], "kind": clean_kind, "result": clean_result},
            entity_id=records.record_id(pit),
        )
    row = store.conn.execute(
        "SELECT t.*, p.code AS pit_code FROM stability_tests t "
        "JOIN snow_pits p ON p.id = t.pit_id WHERE t.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _TEST_FIELDS)


def list_stability_tests(conn: records.Connection, pit_code: str) -> list[dict[str, object]]:
    pit = get_pit(conn, pit_code)
    return records.list_rows(
        conn,
        "SELECT t.*, p.code AS pit_code FROM stability_tests t "
        "JOIN snow_pits p ON p.id = t.pit_id WHERE t.pit_id = ? ORDER BY t.id",
        (pit["id"],),
        _TEST_FIELDS,
    )


def pit_summary(conn: records.Connection, pit_code: str) -> dict[str, object]:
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
