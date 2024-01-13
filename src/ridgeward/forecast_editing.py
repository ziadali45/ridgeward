"""Bulletin editing and advancement.

forecast creates the bulletin; this module edits it while
editable and advances its status, refusing to orphan
evidence."""

from __future__ import annotations

from datetime import datetime, timedelta

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.forecast import get_bulletin, validate_window
from ridgeward.store import Store


def require_editable(bulletin: dict[str, object]) -> None:
    """Published words are frozen; only draft/review bulletins change."""
    if bulletin["status"] not in ("draft", "in_review"):
        raise ConflictError(
            f"bulletin {bulletin['code']} is {bulletin['status']}; its content is locked",
            code="bulletin_locked",
        )


def update_bulletin(
    store: Store,
    actor: str,
    code: str,
    *,
    headline: str | None = None,
    summary: str | None = None,
    no_problem_statement: str | None = None,
    valid_from: str | None = None,
    valid_until: str | None = None,
    author_code: str | None = None,
) -> dict[str, object]:
    provided = (headline, summary, no_problem_statement, valid_from, valid_until, author_code)
    if all(value is None for value in provided):
        raise ValidationError("nothing to update: pass at least one field", code="no_changes")
    with store.write_transaction():
        bulletin = get_bulletin(store.conn, code)
        require_editable(bulletin)
        new_headline = (
            validation.require_text(headline, "headline", max_length=200)
            if headline is not None
            else str(bulletin["headline"])
        )
        new_summary = (
            validation.require_text(summary, "summary", max_length=2000)
            if summary is not None
            else str(bulletin["summary"])
        )
        new_statement = (
            validation.optional_text(no_problem_statement, "no_problem_statement", max_length=500)
            if no_problem_statement is not None
            else str(bulletin["no_problem_statement"])
        )
        starts, ends = validate_window(
            valid_from or str(bulletin["valid_from"]),
            valid_until or str(bulletin["valid_until"]),
        )
        if (valid_from, valid_until) != (None, None):
            _refuse_orphaned_evidence(store.conn, bulletin, starts, ends)
        # Shift change mid-draft: the incoming forecaster takes authorship,
        # which also frees the outgoing author to act as reviewer.
        author_id = bulletin["author_id"]
        if author_code is not None:
            author_id = members.active_member(
                store.conn, author_code, "author", error_code="author_not_active"
            )["id"]
        store.conn.execute(
            "UPDATE forecast_bulletins SET headline = ?, summary = ?, "
            "no_problem_statement = ?, valid_from = ?, valid_until = ?, "
            "author_id = ?, updated_at = ? WHERE id = ?",
            (
                new_headline,
                new_summary,
                new_statement,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                author_id,
                timeutil.now_stamp(),
                bulletin["id"],
            ),
        )
        changed = [
            name
            for name, value in zip(
                (
                    "headline",
                    "summary",
                    "no_problem_statement",
                    "valid_from",
                    "valid_until",
                    "author",
                ),
                provided,
                strict=True,
            )
            if value is not None
        ]
        store.audit(
            actor,
            "update",
            "forecast_bulletin",
            records.record_id(bulletin),
            {"code": bulletin["code"], "changed": changed},
        )
    return get_bulletin(store.conn, code)


def _refuse_orphaned_evidence(
    conn: records.Connection, bulletin: dict[str, object], starts: datetime, ends: datetime
) -> None:
    """Moving the window may not strand evidence outside its reach."""
    earliest = timeutil.format_datetime(starts - timedelta(hours=vocab.EVIDENCE_LOOKBACK_HOURS))
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM forecast_evidence WHERE bulletin_id = ? "
        "AND (observed_at < ? OR observed_at > ?)",
        (bulletin["id"], earliest, timeutil.format_datetime(ends)),
    ).fetchone()
    if int(row["n"]) > 0:
        raise ConflictError(
            f"the new window would orphan {row['n']} evidence entr(ies) on "
            f"bulletin {bulletin['code']}",
            code="evidence_outside_window",
        )


def advance_bulletin(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.BULLETIN_STATUSES)
    if clean_status == "published":
        raise ConflictError(
            "publication needs a reviewer and content checks; use forecast publish",
            code="publish_requires_review",
        )
    if clean_status == "superseded":
        raise ConflictError(
            "a bulletin is superseded by its replacement; use forecast supersede",
            code="supersede_requires_replacement",
        )
    with store.write_transaction():
        bulletin = get_bulletin(store.conn, code)
        records.require_transition(vocab.BULLETIN_TRANSITIONS, bulletin, clean_status, "bulletin")
        records.apply_status(
            store, actor, "forecast_bulletins", "forecast_bulletin", bulletin, clean_status
        )
    return get_bulletin(store.conn, code)
