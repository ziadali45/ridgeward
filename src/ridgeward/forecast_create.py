"""Avalanche bulletin creation: drafting and cloning content.

Split from ``forecast``, which keeps the bulletin register
reads and the window rule. A bulletin is a reviewed statement,
not a note: creation names the author, the region, and the
valid window, and may clone the ratings and problems of an
earlier bulletin as the starting draft the author then edits.
Publication gates stay in ``forecast_publish``.
"""

from __future__ import annotations

from ridgeward import forecast_regions, members, records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.forecast import get_bulletin, validate_window
from ridgeward.store import Store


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
        author = members.active_member(
            store.conn, author_code, "author", error_code="author_not_active"
        )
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
        bulletin_id = store.insert_stamped(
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
            ),
            {
                "code": clean_code,
                "region": region["code"],
                "author": author["code"],
                "cloned_from": source["code"] if source is not None else None,
            },
            stamp=stamp,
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
