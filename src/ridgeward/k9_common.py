"""Shared state checks for the K9 programme.

Every K9 area asks the same questions of a dog: who handles it, is
its avalanche-search certification valid on a given day, is an injury
still blocking it, and when is it next due at the vet. Those answers
live here once, as single bound queries, so dogs, deployments, and
readiness can never drift into different definitions of ready.
"""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import records, timeutil, vocab_k9
from ridgeward.errors import ConflictError, ValidationError

DOG_SELECT = (
    "SELECT d.*, h.code AS handler_code, h.name AS handler_name, "
    "(SELECT COUNT(*) FROM k9_certifications c WHERE c.dog_id = d.id) "
    "AS certification_count, "
    "(SELECT COUNT(*) FROM k9_deployments p WHERE p.dog_id = d.id) "
    "AS deployment_count, "
    "(SELECT COUNT(*) FROM k9_training_sessions t WHERE t.dog_id = d.id) "
    "AS training_count, "
    "(SELECT w.kg_x10 FROM k9_weight_logs w WHERE w.dog_id = d.id "
    "ORDER BY w.on_date DESC, w.id DESC LIMIT 1) AS latest_weight_kg_x10 "
    "FROM k9_dogs d JOIN members h ON h.id = d.handler_id "
)
DOG_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name breed born_on sex status handler_code handler_name notes "
    "certification_count deployment_count training_count latest_weight_kg_x10"
)


def dog_dict(row: records.Row, as_of: date) -> dict[str, object]:
    """One dog record with its age derived against ``as_of``."""
    dog = records.row_dict(row, DOG_FIELDS)
    born = timeutil.parse_stored_date(str(dog["born_on"]))
    age_days = (as_of - born).days
    dog["age_days"] = age_days
    dog["age_years"] = age_days // 365
    return dog


def get_dog(conn: records.Connection, code: str, as_of: date | None = None) -> dict[str, object]:
    row = records.fetch_by_code(conn, DOG_SELECT + "WHERE d.code = ?", code, "dog", "dog_not_found")
    return dog_dict(row, as_of or timeutil.today_utc())


def checked_dog_day(
    conn: records.Connection, dog_code: str, on_date: str
) -> tuple[dict[str, object], date]:
    """A dog and a stated day that is neither future nor pre-birth."""
    when = timeutil.parse_date(on_date, "on_date")
    if when > timeutil.today_utc():
        raise ValidationError("on_date must not be in the future", code="date_in_future")
    dog = get_dog(conn, dog_code)
    if when < timeutil.parse_stored_date(str(dog["born_on"])):
        raise ValidationError("on_date must not precede the dog's birth", code="date_before_birth")
    return dog, when


def window_params(start: date | None, end: date | None) -> tuple[str | None, ...]:
    """Bound pairs for an optional date window: each bound twice.

    List queries test ``(? IS NULL OR col >= ?)`` per bound, so the
    start and end stamps each appear twice in the parameter tuple.
    """
    first = timeutil.format_date(start) if start else None
    last = timeutil.format_date(end) if end else None
    return (first, first, last, last)


def require_not_retired(dog: dict[str, object], action: str) -> None:
    if dog["status"] == "retired":
        raise ConflictError(
            f"dog {dog['code']} is retired; {action} is no longer possible",
            code="dog_retired",
        )


def cert_valid_on(conn: records.Connection, dog_pk: int, on_date: date) -> bool:
    """Whether an avalanche-search certification covers ``on_date``."""
    stamp = timeutil.format_date(on_date)
    row = conn.execute(
        "SELECT id FROM k9_certifications WHERE dog_id = ? AND kind = ? "
        "AND issued_on <= ? AND expires_on >= ? LIMIT 1",
        (dog_pk, vocab_k9.OPERATIONAL_CERT_KIND, stamp, stamp),
    ).fetchone()
    return row is not None


def require_operational_cert(
    conn: records.Connection, dog: dict[str, object], on_date: date
) -> None:
    if not cert_valid_on(conn, records.record_id(dog), on_date):
        raise ConflictError(
            f"dog {dog['code']} has no valid {vocab_k9.OPERATIONAL_CERT_KIND} "
            f"certification on {timeutil.format_date(on_date)}; operational "
            "status and deployment require one",
            code="k9_certification_required",
        )


def injury_blocked_on(conn: records.Connection, dog_pk: int, on_date: date) -> bool:
    """An injury on or before ``on_date`` with no later clearing visit."""
    stamp = timeutil.format_date(on_date)
    row = conn.execute(
        "SELECT "
        "(SELECT MAX(on_date) FROM k9_vet_visits WHERE dog_id = ? "
        "AND kind = 'injury' AND on_date <= ?) AS last_injury, "
        "(SELECT MAX(on_date) FROM k9_vet_visits WHERE dog_id = ? "
        "AND cleared = 1 AND on_date <= ?) AS last_cleared",
        (dog_pk, stamp, dog_pk, stamp),
    ).fetchone()
    injury = row["last_injury"]
    if injury is None:
        return False
    cleared = row["last_cleared"]
    return cleared is None or str(cleared) < str(injury)


def vet_due_on(conn: records.Connection, dog_pk: int, as_of: date) -> date | None:
    """Next vet due date from the latest visit on or before ``as_of``.

    ``None`` means the dog has never been seen. A visit without an
    explicit next due date falls back to the default yearly interval.
    """
    row = conn.execute(
        "SELECT on_date, next_due_on FROM k9_vet_visits WHERE dog_id = ? "
        "AND on_date <= ? ORDER BY on_date DESC, id DESC LIMIT 1",
        (dog_pk, timeutil.format_date(as_of)),
    ).fetchone()
    if row is None:
        return None
    if row["next_due_on"] is not None:
        return timeutil.parse_stored_date(str(row["next_due_on"]))
    seen = timeutil.parse_stored_date(str(row["on_date"]))
    return seen + timedelta(days=vocab_k9.VET_DEFAULT_INTERVAL_DAYS)
