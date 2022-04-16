"""Avalanche forecast regions and bulletin lifecycle.

A bulletin is a reviewed statement, not a note: the author drafts it,
a different member reviews it, and publication is refused until the
region is active, at least one elevation band carries a danger
rating, the avalanche problems (or an explicit statement that there
are none) are named, and field evidence backs the call. Two published
bulletins for one region may not overlap; the replacement supersedes
the old one so the public chain stays auditable.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import forecast_regions, members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_BULLETIN_SELECT = (
    "SELECT b.*, r.code AS region_code, r.name AS region_name, "
    "r.status AS region_status, a.code AS author_code, rv.code AS reviewer_code, "
    "old.code AS supersedes_code, new.code AS superseded_by_code, "
    "(SELECT MAX(level) FROM forecast_ratings WHERE bulletin_id = b.id) AS overall_danger "
    "FROM forecast_bulletins b "
    "JOIN forecast_regions r ON r.id = b.region_id "
    "JOIN members a ON a.id = b.author_id "
    "LEFT JOIN members rv ON rv.id = b.reviewer_id "
    "LEFT JOIN forecast_bulletins old ON old.id = b.supersedes_id "
    "LEFT JOIN forecast_bulletins new ON new.id = b.superseded_by_id "
)
_BULLETIN_FIELDS = (
    "id",
    "code",
    "region_code",
    "region_name",
    "region_status",
    "region_id",
    "author_id",
    "author_code",
    "reviewer_code",
    "valid_from",
    "valid_until",
    "status",
    "headline",
    "summary",
    "no_problem_statement",
    "supersedes_code",
    "superseded_by_code",
    "published_at",
    "overall_danger",
    "notes",
)

_fetch_bulletin = records.code_getter(
    _BULLETIN_SELECT + "WHERE b.code = ?", _BULLETIN_FIELDS, "bulletin", "bulletin_not_found"
)


def danger_label(level: object) -> str | None:
    """Public label for a danger level, or None when unrated."""
    if level is None:
        return None
    return vocab.DANGER_LABELS[int(str(level))]


def get_bulletin(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    bulletin = _fetch_bulletin(conn, code)
    bulletin["danger_label"] = danger_label(bulletin["overall_danger"])
    return bulletin


def active_member(conn: sqlite3.Connection, code: str, role: str) -> dict[str, object]:
    """Resolve a member who must currently be on the active roster."""
    member = members.get_member(conn, code)
    if member["status"] != "active":
        raise ConflictError(
            f"{role} {member['code']} is {member['status']}, not active",
            code=f"{role}_not_active",
        )
    return member


def validate_window(valid_from: str, valid_until: str) -> tuple[datetime, datetime]:
    """A bulletin window runs forward and speaks for at most 72 hours."""
    starts = timeutil.parse_datetime(valid_from, "valid_from")
    ends = timeutil.parse_datetime(valid_until, "valid_until")
    if ends <= starts:
        raise ValidationError(
            "valid_until must be after valid_from", code="bulletin_window_invalid"
        )
    if ends - starts > timedelta(hours=vocab.MAX_BULLETIN_HOURS):
        raise ValidationError(
            f"a bulletin may cover at most {vocab.MAX_BULLETIN_HOURS} hours, "
            f"got {(ends - starts).total_seconds() / 3600:.1f}",
            code="bulletin_window_too_long",
        )
    return starts, ends


def create_bulletin(
    store: Store,
    actor: str,
    *,
    code: str,
    region_code: str,
    author_code: str,
    valid_from: str,
    valid_until: str,
    headline: str | None = None,
    summary: str | None = None,
    no_problem_statement: str | None = None,
    notes: str = "",
    clone_from: str | None = None,
) -> dict[str, object]:
    """Draft a bulletin, optionally carrying ratings/problems forward.

    Cloning is how forecasters start tomorrow's bulletin from today's:
    ratings and problems copy over for rework, but evidence never does,
    because a new statement needs fresh field observations behind it.
    Headline and summary may be omitted only when cloning supplies them.
    """
    clean_code = validation.require_code(code, "bulletin code")
    starts, ends = validate_window(valid_from, valid_until)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    cloned_ratings = 0
    cloned_problems = 0
    with store.write_transaction():
        region = forecast_regions.get_region(store.conn, region_code)
        author = active_member(store.conn, author_code, "author")
        source = get_bulletin(store.conn, clone_from) if clone_from else None
        if source is not None and source["region_code"] != region["code"]:
            raise ConflictError(
                f"bulletin {source['code']} covers {source['region_code']}; cloning "
                f"into {region['code']} would carry another region's danger call",
                code="clone_region_mismatch",
            )
        clean_headline = validation.require_text(
            headline if headline is not None else _source_text(source, "headline"),
            "headline",
            max_length=200,
        )
        clean_summary = validation.require_text(
            summary if summary is not None else _source_text(source, "summary"),
            "summary",
            max_length=2000,
        )
        clean_statement = validation.optional_text(
            no_problem_statement
            if no_problem_statement is not None
            else _source_text(source, "no_problem_statement"),
            "no_problem_statement",
            max_length=500,
        )
        records.ensure_code_available(
            store.conn, "forecast_bulletins", clean_code, "bulletin", "duplicate_bulletin_code"
        )
        bulletin_id = store.insert_audited(
            actor,
            "create",
            "forecast_bulletin",
            "INSERT INTO forecast_bulletins(code, region_id, author_id, valid_from, "
            "valid_until, status, headline, summary, no_problem_statement, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                region["id"],
                author["id"],
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                clean_headline,
                clean_summary,
                clean_statement,
                clean_notes,
                stamp,
                stamp,
            ),
            {
                "code": clean_code,
                "region": region["code"],
                "author": author["code"],
                "cloned_from": source["code"] if source is not None else None,
            },
        )
        if source is not None:
            cloned_ratings, cloned_problems = _copy_content(store, source["id"], bulletin_id, stamp)
    bulletin = get_bulletin(store.conn, clean_code)
    bulletin["cloned_from"] = validation.require_code(clone_from) if clone_from else None
    bulletin["cloned_ratings"] = cloned_ratings
    bulletin["cloned_problems"] = cloned_problems
    return bulletin


def _source_text(source: dict[str, object] | None, field: str) -> str | None:
    return str(source[field]) if source is not None else None


def _copy_content(store: Store, source_id: object, bulletin_id: int, stamp: str) -> tuple[int, int]:
    ratings = store.conn.execute(
        "INSERT INTO forecast_ratings(bulletin_id, band, level, trend, rationale, "
        "created_at, updated_at) SELECT ?, band, level, trend, rationale, ?, ? "
        "FROM forecast_ratings WHERE bulletin_id = ?",
        (bulletin_id, stamp, stamp, source_id),
    )
    problems = store.conn.execute(
        "INSERT INTO forecast_problems(bulletin_id, problem_type, aspects, "
        "elevation_min_m, elevation_max_m, likelihood, destructive_size, "
        "travel_advice, created_at) SELECT ?, problem_type, aspects, "
        "elevation_min_m, elevation_max_m, likelihood, destructive_size, "
        "travel_advice, ? FROM forecast_problems WHERE bulletin_id = ?",
        (bulletin_id, stamp, source_id),
    )
    return ratings.rowcount, problems.rowcount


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
            author_id = active_member(store.conn, author_code, "author")["id"]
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
    conn: sqlite3.Connection, bulletin: dict[str, object], starts: datetime, ends: datetime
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
        records.require_transition(
            vocab.BULLETIN_TRANSITIONS,
            str(bulletin["status"]),
            clean_status,
            "bulletin",
            str(bulletin["code"]),
        )
        store.conn.execute(
            "UPDATE forecast_bulletins SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), bulletin["id"]),
        )
        store.audit(
            actor,
            "status",
            "forecast_bulletin",
            records.record_id(bulletin),
            {"code": bulletin["code"], "from": bulletin["status"], "to": clean_status},
        )
    return get_bulletin(store.conn, code)


def list_bulletins(
    conn: sqlite3.Connection,
    *,
    region_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.BULLETIN_STATUSES)
    region_pk = (
        records.record_id(forecast_regions.get_region(conn, region_code)) if region_code else None
    )
    rows = records.list_rows(
        conn,
        _BULLETIN_SELECT + "WHERE (? IS NULL OR b.region_id = ?) "
        "AND (? IS NULL OR b.status = ?) ORDER BY b.valid_from DESC, b.code",
        (region_pk, region_pk, clean_status, clean_status),
        _BULLETIN_FIELDS,
    )
    for row in rows:
        row["danger_label"] = danger_label(row["overall_danger"])
    return rows
