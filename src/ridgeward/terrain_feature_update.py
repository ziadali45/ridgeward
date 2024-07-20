"""Correcting terrain-park feature facts after registration.

Split from ``terrain_features``, which keeps creation,
listing, and the reopening guard. Name, size, difficulty,
and notes may be corrected while a feature lives; a retired
feature is frozen history and refuses every update.
"""

from __future__ import annotations

from ridgeward import records, validation, vocab_terrain
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.terrain_features import get_feature


def update_feature(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    size_m: int | None = None,
    difficulty: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct feature facts; retired features are frozen history."""
    updates = validation.collect_updates(
        ("name", name, validation.text("name")),
        ("size_m", size_m, validation.bounded("size_m", vocab_terrain.MAX_FEATURE_SIZE_M, 1)),
        (
            "difficulty",
            difficulty,
            validation.choice("difficulty", vocab_terrain.FEATURE_DIFFICULTIES),
        ),
        ("notes", notes, validation.optional("notes")),
    )
    with store.write_transaction():
        feature = get_feature(store.conn, code)
        if feature["status"] == "retired":
            raise ConflictError(
                f"feature {feature['code']} is retired and cannot be updated",
                code="feature_retired",
            )
        records.apply_updates(store, actor, "terrain_features", "terrain_feature", feature, updates)
    return get_feature(store.conn, code)
