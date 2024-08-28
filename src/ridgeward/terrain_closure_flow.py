"""Terrain closure flow: advancing and syncing feature closures.

Split from ``terrain_closures``, which keeps creating and
listing scheduled maintenance closures. Activating a closure
puts the feature into maintenance; completing or cancelling
an active closure drops it to closed, pending a passing
inspection, so the work crew never hands a feature straight
back to the public. The sync sweep states closures against
the day they are read on.
"""

from __future__ import annotations

from ridgeward import records, terrain_common, terrain_features, timeutil, validation, vocab_terrain
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.terrain_closures import get_closure


def advance_closure(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.CLOSURE_STATUSES)
    with store.write_transaction():
        closure = get_closure(store.conn, code)
        records.require_transition(
            vocab_terrain.CLOSURE_TRANSITIONS, closure, clean_status, "closure"
        )
        feature = terrain_features.get_feature(store.conn, str(closure["feature_code"]))
        if clean_status == "active":
            if feature["status"] == "retired":
                raise ConflictError(
                    f"feature {feature['code']} is retired; the closure cannot activate",
                    code="feature_retired",
                )
            feature_status: str | None = "maintenance"
        elif closure["status"] == "active" and feature["status"] == "maintenance":
            # Completed or cancelled mid-work: closed pending inspection.
            feature_status = "closed"
        else:
            feature_status = None
        stamp = timeutil.now_stamp()
        store.conn.execute(
            "UPDATE feature_closures SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, stamp, closure["id"]),
        )
        if feature_status is not None:
            store.conn.execute(
                "UPDATE terrain_features SET status = ?, updated_at = ? WHERE id = ?",
                (feature_status, stamp, feature["id"]),
            )
        store.audit(
            actor,
            "advance",
            "feature_closure",
            records.record_id(closure),
            {
                "code": closure["code"],
                "from": closure["status"],
                "to": clean_status,
                "feature_status": feature_status,
            },
        )
    result = get_closure(store.conn, code)
    result["feature_status"] = terrain_features.get_feature(
        store.conn, str(result["feature_code"])
    )["status"]
    return result


def sync_closures(store: Store, actor: str, *, on: str | None = None) -> dict[str, object]:
    """Bring closures in line with the calendar for one day.

    Scheduled closures whose window has started activate (feature to
    maintenance); active closures whose window has ended complete
    (feature to closed pending inspection). Each move is audited
    through the same advance path a manual command would take, and a
    second sync on the same day changes nothing.
    """
    when = terrain_common.past_date(on, "on") if on else timeutil.today_utc()
    stamp = timeutil.format_date(when)
    activated: list[str] = []
    completed: list[str] = []
    with store.write_transaction():
        starting = store.conn.execute(
            "SELECT code FROM feature_closures WHERE status = 'scheduled' "
            "AND starts_on <= ? AND ends_on >= ? ORDER BY starts_on, code",
            (stamp, stamp),
        ).fetchall()
        for row in starting:
            advance_closure(store, actor, str(row["code"]), "active")
            activated.append(str(row["code"]))
        ending = store.conn.execute(
            "SELECT code FROM feature_closures WHERE status = 'active' "
            "AND ends_on < ? ORDER BY ends_on, code",
            (stamp,),
        ).fetchall()
        for row in ending:
            advance_closure(store, actor, str(row["code"]), "completed")
            completed.append(str(row["code"]))
        missed = store.conn.execute(
            "SELECT code FROM feature_closures WHERE status = 'scheduled' "
            "AND ends_on < ? ORDER BY ends_on, code",
            (stamp,),
        ).fetchall()
        for row in missed:
            advance_closure(store, actor, str(row["code"]), "completed")
            completed.append(str(row["code"]))
    return {"on": stamp, "activated": activated, "completed": completed}
