"""Terrain-park feature creation, split from ``terrain_features``.

The register -- get, list, status guard, and the inspection
and closure probes -- stays there; creating a feature in a
terrain-park zone, with its kind, difficulty, and built-on
rules, reads on its own.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab_terrain, zones
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.terrain_common import past_date
from ridgeward.terrain_features import get_feature


def create_feature(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    size_m: int,
    kind: str,
    zone_code: str,
    difficulty: str = "medium",
    built_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "feature code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab_terrain.FEATURE_KINDS)
    clean_difficulty = validation.require_choice(
        difficulty, "difficulty", vocab_terrain.FEATURE_DIFFICULTIES
    )
    size = validation.require_int(
        size_m, "size_m", minimum=1, maximum=vocab_terrain.MAX_FEATURE_SIZE_M
    )
    built = past_date(built_on, "built_on")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        if zone["kind"] != "terrain_park":
            raise ValidationError(
                f"zone {zone['code']} is a {zone['kind']}, not a terrain_park",
                code="zone_not_terrain_park",
            )
        records.ensure_code_available(
            store.conn, "terrain_features", clean_code, "feature", "duplicate_feature_code"
        )
        store.insert_stamped(
            actor,
            "create",
            "terrain_feature",
            "INSERT INTO terrain_features(code, zone_id, name, kind, difficulty, status, "
            "built_on, size_m, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone["id"],
                clean_name,
                clean_kind,
                clean_difficulty,
                timeutil.format_date(built),
                size,
                clean_notes,
            ),
            {"code": clean_code, "zone": zone["code"], "kind": clean_kind},
        )
    return get_feature(store.conn, clean_code)
