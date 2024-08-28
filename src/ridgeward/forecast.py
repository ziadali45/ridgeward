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

from datetime import datetime, timedelta

from ridgeward import forecast_regions, records, timeutil, validation, vocab
from ridgeward.errors import ValidationError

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
_BULLETIN_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code region_code region_name region_status region_id author_id "
    "author_code reviewer_code valid_from valid_until status headline summary "
    "no_problem_statement supersedes_code superseded_by_code published_at "
    "overall_danger notes"
)

_fetch_bulletin = records.code_getter(
    _BULLETIN_SELECT + "WHERE b.code = ?", _BULLETIN_FIELDS, "bulletin", "bulletin_not_found"
)


def danger_label(level: object) -> str | None:
    """Public label for a danger level, or None when unrated."""
    if level is None:
        return None
    return vocab.DANGER_LABELS[int(str(level))]


def get_bulletin(conn: records.Connection, code: str) -> dict[str, object]:
    bulletin = _fetch_bulletin(conn, code)
    bulletin["danger_label"] = danger_label(bulletin["overall_danger"])
    return bulletin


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


def list_bulletins(
    conn: records.Connection,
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
