"""Optional external error tracking through Sentry.

The local error journal stays the record of every refusal and
unexpected failure. When an operator sets ``RIDGEWARD_SENTRY_DSN``,
unexpected (internal) failures are also reported to that Sentry
project so a bug pages someone instead of waiting in the journal.
Typed refusals are expected answers, not bugs, and are never sent.

Privacy is the design constraint, not an afterthought: the database
holds patient and guest details, so events carry the exception type,
the leaf command, and the release only. Automatic collection of user
info, stack-frame variables, and database query data is off,
breadcrumbs and request/user/extra payloads are stripped in
``before_send``, and exception values (which may embed record
contents) are replaced before anything leaves the process.
"""

from typing import Any
from urllib.parse import urlparse

import sentry_sdk
from sentry_sdk.types import Event

from ridgeward import __version__
from ridgeward.errors import ValidationError

SENTRY_DSN_ENV_VAR = "RIDGEWARD_SENTRY_DSN"
SENTRY_ENVIRONMENT_ENV_VAR = "RIDGEWARD_SENTRY_ENVIRONMENT"
DEFAULT_ENVIRONMENT = "production"

_enabled = False


def validate_dsn(dsn: str) -> str:
    """Return the DSN unchanged, or refuse it without echoing it back.

    A DSN embeds a public key, so the refusal names the problem, never
    the value the operator pasted.
    """
    parsed = urlparse(dsn)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or not parsed.username:
        raise ValidationError(
            f"{SENTRY_DSN_ENV_VAR} must be a Sentry DSN URL (https://<key>@<host>/<project>)",
            code="invalid_choice",
        )
    return dsn


def scrub_event(event: Event, hint: dict[str, Any]) -> Event:
    """Strip anything that could carry record contents from an event."""
    event.pop("user", None)
    event.pop("request", None)
    event.pop("extra", None)
    event.pop("breadcrumbs", None)
    event.pop("contexts", None)
    exception = event.get("exception")
    if isinstance(exception, dict):
        values = exception.get("values")
        if isinstance(values, list):
            for value in values:
                if isinstance(value, dict) and "value" in value:
                    value["value"] = "<redacted>"
    return event


def init_error_tracking(dsn: str | None, environment: str = DEFAULT_ENVIRONMENT) -> bool:
    """Initialise Sentry when a DSN is configured; report whether it is on."""
    global _enabled
    if dsn is None:
        _enabled = False
        return False
    sentry_sdk.init(
        dsn=validate_dsn(dsn),
        release=f"ridgeward@{__version__}",
        environment=environment,
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "database_query_data": False,
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        traces_sample_rate=0.0,
        max_breadcrumbs=0,
        before_send=scrub_event,
    )
    _enabled = True
    return True


def capture_internal_error(exc: BaseException, command: str) -> str | None:
    """Report one unexpected failure; a no-op returning None when disabled.

    The CLI is short-lived, so flush before returning or the process
    exits with the event still queued.
    """
    if not _enabled:
        return None
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("command", command)
        scope.set_tag("error_code", "internal_error")
        scope.fingerprint = [type(exc).__name__, command]
        event_id = sentry_sdk.capture_exception(exc)
    sentry_sdk.flush(timeout=2.0)
    return str(event_id) if event_id is not None else None
