"""Typed errors with stable codes and a documented exit-code contract.

Exit codes everywhere in Ridgeward:
    0  the command answered successfully
    1  a negative or partial answer (not found, domain refusal, partial import)
    2  unusable input or environment (validation, usage, missing database)
"""

from __future__ import annotations


class RidgewardError(Exception):
    """Base class for every error Ridgeward raises on purpose."""

    code: str = "ridgeward_error"
    exit_code: int = 2

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


class ValidationError(RidgewardError):
    """Input that cannot be accepted as given; never silently corrected."""

    code = "validation_error"
    exit_code = 2


class UnknownFieldError(ValidationError):
    code = "unknown_field"


class NotFoundError(RidgewardError):
    """A referenced record does not exist."""

    code = "not_found"
    exit_code = 1


class ConflictError(RidgewardError):
    """The request conflicts with current state or a domain rule."""

    code = "conflict"
    exit_code = 1


class DuplicateError(ConflictError):
    code = "duplicate"


class StateTransitionError(ConflictError):
    code = "invalid_state_transition"


class CertificationError(ConflictError):
    code = "certification_not_valid"


class ScheduleConflictError(ConflictError):
    code = "schedule_conflict"


class EnvironmentError_(RidgewardError):
    """The environment cannot serve the request (no database, bad path)."""

    code = "environment_error"
    exit_code = 2


class DatabaseNotInitializedError(EnvironmentError_):
    code = "database_not_initialized"


class PartialImportError(RidgewardError):
    """Some import rows landed and some did not; reported as partial."""

    code = "partial_import"
    exit_code = 1


class AuthorizationError(RidgewardError):
    """Authentication or role authorization refused the command."""

    code = "authorization_denied"
    exit_code = 2
