"""Bulletin publication gates and supersession.

Nothing reaches the public from here unless the region is active, a
second forecaster reviewed it, danger is rated, problems (or their
explicit absence) are named, and field evidence is cited. Overlap
with a live bulletin is refused; the honest path is supersession,
which links the replacement to the bulletin it retires.
"""

from __future__ import annotations

import sqlite3

from ridgeward import forecast, members, records, timeutil, vocab
from ridgeward.errors import ConflictError
from ridgeward.store import Store


def content_counts(conn: sqlite3.Connection, bulletin_id: object) -> dict[str, int]:
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM forecast_ratings WHERE bulletin_id = ?) AS ratings, "
        "(SELECT COUNT(*) FROM forecast_problems WHERE bulletin_id = ?) AS problems, "
        "(SELECT COUNT(*) FROM forecast_evidence WHERE bulletin_id = ?) AS evidence",
        (bulletin_id, bulletin_id, bulletin_id),
    ).fetchone()
    return {
        "ratings": int(row["ratings"]),
        "problems": int(row["problems"]),
        "evidence": int(row["evidence"]),
    }


def _publish_checks(
    conn: sqlite3.Connection,
    bulletin: dict[str, object],
    reviewer_code: str,
    *,
    ignore_bulletin_id: object = None,
) -> dict[str, object]:
    """Every gate between in_review and the public, in refusal order."""
    if bulletin["region_status"] == "suspended":
        raise ConflictError(
            f"forecast region {bulletin['region_code']} is suspended and cannot publish",
            code="region_suspended",
        )
    reviewer = members.active_member(
        conn, reviewer_code, "reviewer", error_code="reviewer_not_active"
    )
    if reviewer["id"] == bulletin["author_id"]:
        raise ConflictError(
            f"reviewer {reviewer['code']} authored bulletin {bulletin['code']}; "
            "a second forecaster must review it",
            code="reviewer_is_author",
        )
    counts = content_counts(conn, bulletin["id"])
    if counts["ratings"] == 0:
        raise ConflictError(
            f"bulletin {bulletin['code']} has no danger rating for any elevation band",
            code="rating_required",
        )
    if counts["problems"] == 0 and not str(bulletin["no_problem_statement"]).strip():
        raise ConflictError(
            f"bulletin {bulletin['code']} names no avalanche problem and carries "
            "no explicit no-problem statement",
            code="problem_statement_required",
        )
    if counts["evidence"] == 0:
        raise ConflictError(
            f"bulletin {bulletin['code']} cites no snowpack or weather evidence",
            code="evidence_required",
        )
    if str(bulletin["valid_until"]) <= timeutil.now_stamp():
        raise ConflictError(
            f"bulletin {bulletin['code']} validity ended at {bulletin['valid_until']}; "
            "draft a fresh bulletin instead of publishing a stale one",
            code="bulletin_window_elapsed",
        )
    overlap = conn.execute(
        "SELECT code FROM forecast_bulletins WHERE region_id = ? "
        "AND status = 'published' AND id != ? AND (? IS NULL OR id != ?) "
        "AND valid_from < ? AND valid_until > ? ORDER BY code LIMIT 1",
        (
            bulletin["region_id"],
            bulletin["id"],
            ignore_bulletin_id,
            ignore_bulletin_id,
            bulletin["valid_until"],
            bulletin["valid_from"],
        ),
    ).fetchone()
    if overlap is not None:
        raise ConflictError(
            f"published bulletin {overlap['code']} already covers part of this "
            "window for the region; supersede it instead of overlapping",
            code="bulletin_overlap",
        )
    return reviewer


def _mark_published(
    store: Store,
    actor: str,
    bulletin: dict[str, object],
    reviewer: dict[str, object],
    supersedes: dict[str, object] | None,
) -> None:
    stamp = timeutil.now_stamp()
    store.conn.execute(
        "UPDATE forecast_bulletins SET status = 'published', reviewer_id = ?, "
        "published_at = ?, supersedes_id = ?, updated_at = ? WHERE id = ?",
        (
            reviewer["id"],
            stamp,
            supersedes["id"] if supersedes is not None else None,
            stamp,
            bulletin["id"],
        ),
    )
    store.audit(
        actor,
        "publish",
        "forecast_bulletin",
        records.record_id(bulletin),
        {
            "code": bulletin["code"],
            "region": bulletin["region_code"],
            "reviewer": reviewer["code"],
            "overall_danger": bulletin["overall_danger"],
            "supersedes": supersedes["code"] if supersedes is not None else None,
        },
    )


def publish_bulletin(store: Store, actor: str, code: str, reviewer_code: str) -> dict[str, object]:
    with store.write_transaction():
        bulletin = forecast.get_bulletin(store.conn, code)
        records.require_transition(
            vocab.BULLETIN_TRANSITIONS,
            str(bulletin["status"]),
            "published",
            "bulletin",
            str(bulletin["code"]),
        )
        reviewer = _publish_checks(store.conn, bulletin, reviewer_code)
        _mark_published(store, actor, bulletin, reviewer, None)
    return forecast.get_bulletin(store.conn, code)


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
        records.require_transition(
            vocab.BULLETIN_TRANSITIONS,
            str(new["status"]),
            "published",
            "bulletin",
            str(new["code"]),
        )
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
        store.conn.execute(
            "UPDATE forecast_bulletins SET status = 'superseded', superseded_by_id = ?, "
            "updated_at = ? WHERE id = ?",
            (new["id"], timeutil.now_stamp(), old["id"]),
        )
        store.audit(
            actor,
            "superseded",
            "forecast_bulletin",
            records.record_id(old),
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
            store.conn.execute(
                "UPDATE forecast_bulletins SET status = 'expired', updated_at = ? WHERE id = ?",
                (timeutil.now_stamp(), row["id"]),
            )
            store.audit(
                actor,
                "expire",
                "forecast_bulletin",
                int(row["id"]),
                {"code": row["code"], "at": moment},
            )
    return {"at": moment, "expired": [row["code"] for row in rows], "count": len(rows)}
