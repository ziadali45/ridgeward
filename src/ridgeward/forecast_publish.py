"""Bulletin publication gates.

Nothing reaches the public from here unless the region is active, a
second forecaster reviewed it, danger is rated, problems (or their
explicit absence) are named, and field evidence is cited. Overlap
with a live bulletin is refused; the honest path is supersession
in ``forecast_retire``, which links the replacement to the
bulletin it retires through these same gates.
"""

from __future__ import annotations

from ridgeward import forecast, members, records, timeutil, vocab
from ridgeward.errors import ConflictError
from ridgeward.store import Store


def content_counts(conn: records.Connection, bulletin_id: object) -> dict[str, int]:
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
    conn: records.Connection,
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
    store.update_stamped(
        actor,
        "publish",
        "forecast_bulletin",
        records.record_id(bulletin),
        "UPDATE forecast_bulletins SET status = 'published', reviewer_id = ?, "
        "published_at = ?, supersedes_id = ?, updated_at = ? WHERE id = ?",
        (
            reviewer["id"],
            stamp,
            supersedes["id"] if supersedes is not None else None,
        ),
        {
            "code": bulletin["code"],
            "region": bulletin["region_code"],
            "reviewer": reviewer["code"],
            "overall_danger": bulletin["overall_danger"],
            "supersedes": supersedes["code"] if supersedes is not None else None,
        },
        stamp=stamp,
    )


def publish_bulletin(store: Store, actor: str, code: str, reviewer_code: str) -> dict[str, object]:
    with store.write_transaction():
        bulletin = forecast.get_bulletin(store.conn, code)
        records.require_transition(vocab.BULLETIN_TRANSITIONS, bulletin, "published", "bulletin")
        reviewer = _publish_checks(store.conn, bulletin, reviewer_code)
        _mark_published(store, actor, bulletin, reviewer, None)
    return forecast.get_bulletin(store.conn, code)
