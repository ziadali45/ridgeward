"""Bulletin retirement: supersession and the expiry sweep.

Split from ``forecast_publish``, which keeps the publication
gates themselves. Two published bulletins for one region may
not overlap; the replacement supersedes the old one through
the same gates, linking the chain so it stays auditable, and
the expiry sweep moves bulletins whose validity has run out
into expired instead of leaving them looking live.
"""

from __future__ import annotations

from ridgeward import forecast, records, timeutil, vocab
from ridgeward.errors import ConflictError
from ridgeward.forecast_publish import _mark_published, _publish_checks
from ridgeward.store import Store


def supersede_bulletin(
    store: Store, actor: str, old_code: str, new_code: str, reviewer_code: str
) -> dict[str, object]:
    with store.write_transaction():
        old = forecast.get_bulletin(store.conn, old_code)
        new = forecast.get_bulletin(store.conn, new_code)
        if old["status"] != "published":
            raise ConflictError(
                f"bulletin {old['code']} is {old['status']}; only a published "
                "bulletin can be superseded",
                code="bulletin_not_published",
            )
        if new["region_code"] != old["region_code"]:
            raise ConflictError(
                f"bulletin {new['code']} covers {new['region_code']}, not "
                f"{old['region_code']}; a replacement must cover the same region",
                code="supersede_region_mismatch",
            )
        records.require_transition(vocab.BULLETIN_TRANSITIONS, new, "published", "bulletin")
        if not (
            str(new["valid_from"]) < str(old["valid_until"])
            and str(new["valid_until"]) > str(old["valid_from"])
        ):
            raise ConflictError(
                f"bulletin {new['code']} window does not overlap {old['code']}; "
                "publish it on its own instead of superseding",
                code="supersede_window_disjoint",
            )
        reviewer = _publish_checks(store.conn, new, reviewer_code, ignore_bulletin_id=old["id"])
        _mark_published(store, actor, new, reviewer, old)
        store.update_stamped(
            actor,
            "superseded",
            "forecast_bulletin",
            records.record_id(old),
            "UPDATE forecast_bulletins SET status = 'superseded', superseded_by_id = ?, "
            "updated_at = ? WHERE id = ?",
            (new["id"],),
            {"code": old["code"], "superseded_by": new["code"]},
        )
    return forecast.get_bulletin(store.conn, new_code)


def expire_bulletins(store: Store, actor: str, *, at: str | None = None) -> dict[str, object]:
    """Sweep published bulletins whose validity has run out into expired.

    Expiry is a statement too: the archive should show the bulletin
    ended, not leave it looking live to every later report. The sweep
    is idempotent, so a scheduler can run it hourly without harm.
    """
    moment = (
        timeutil.format_datetime(timeutil.parse_datetime(at, "at"))
        if at is not None
        else timeutil.now_stamp()
    )
    with store.write_transaction():
        rows = store.conn.execute(
            "SELECT id, code, region_id FROM forecast_bulletins "
            "WHERE status = 'published' AND valid_until <= ? ORDER BY valid_until, code",
            (moment,),
        ).fetchall()
        for row in rows:
            store.execute_audited(
                actor,
                "expire",
                "forecast_bulletin",
                int(row["id"]),
                "UPDATE forecast_bulletins SET status = 'expired', updated_at = ? WHERE id = ?",
                (timeutil.now_stamp(), row["id"]),
                {"code": row["code"], "at": moment},
            )
    return {"at": moment, "expired": [row["code"] for row in rows], "count": len(rows)}
