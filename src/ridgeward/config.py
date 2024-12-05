"""Runtime configuration, resolved once at the CLI boundary.

The domain layer never reads the environment; it receives a
:class:`Settings` value. Precedence for the database path is: explicit
``--db`` flag, then ``RIDGEWARD_DB``, then ``~/.ridgeward/ridgeward.db``.
The actor and log level follow the same flag-then-environment pattern.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from ridgeward.error_tracking import (
    DEFAULT_ENVIRONMENT,
    SENTRY_DSN_ENV_VAR,
    SENTRY_ENVIRONMENT_ENV_VAR,
    validate_dsn,
)
from ridgeward.errors import ValidationError

DB_ENV_VAR = "RIDGEWARD_DB"
ACTOR_ENV_VAR = "RIDGEWARD_ACTOR"
LOG_LEVEL_ENV_VAR = "RIDGEWARD_LOG_LEVEL"

LOG_LEVELS = ("debug", "info", "warning", "error")
DEFAULT_LOG_LEVEL = "warning"


@dataclass(frozen=True)
class Settings:
    db_path: Path
    actor: str | None
    json_output: bool
    log_level: str = DEFAULT_LOG_LEVEL
    sentry_dsn: str | None = None
    sentry_environment: str = DEFAULT_ENVIRONMENT


def default_db_path() -> Path:
    return Path.home() / ".ridgeward" / "ridgeward.db"


def resolve_settings(
    db: str | None,
    actor: str | None,
    json_output: bool,
    environ: dict[str, str] | None = None,
    log_level: str | None = None,
) -> Settings:
    env = os.environ if environ is None else environ
    raw_path = db or env.get(DB_ENV_VAR) or str(default_db_path())
    path = Path(raw_path).expanduser()
    if str(path).strip() == "":
        raise ValidationError("database path must not be blank", code="blank_field")
    resolved_actor = actor if actor is not None else env.get(ACTOR_ENV_VAR)
    if resolved_actor is not None:
        resolved_actor = resolved_actor.strip() or None
    raw_level = log_level if log_level is not None else env.get(LOG_LEVEL_ENV_VAR)
    resolved_level = (raw_level or DEFAULT_LOG_LEVEL).strip().lower()
    if resolved_level not in LOG_LEVELS:
        raise ValidationError(
            f"log level must be one of {', '.join(LOG_LEVELS)}, got {raw_level!r}",
            code="invalid_choice",
        )
    raw_dsn = (env.get(SENTRY_DSN_ENV_VAR) or "").strip() or None
    sentry_dsn = validate_dsn(raw_dsn) if raw_dsn is not None else None
    sentry_environment = (
        env.get(SENTRY_ENVIRONMENT_ENV_VAR) or DEFAULT_ENVIRONMENT
    ).strip() or DEFAULT_ENVIRONMENT
    return Settings(
        db_path=path,
        actor=resolved_actor,
        json_output=json_output,
        log_level=resolved_level,
        sentry_dsn=sentry_dsn,
        sentry_environment=sentry_environment,
    )
