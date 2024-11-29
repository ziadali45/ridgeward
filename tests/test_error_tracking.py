"""External error tracking: opt-in, internal errors only, scrubbed."""

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from ridgeward import error_tracking
from ridgeward.config import resolve_settings
from ridgeward.errors import ValidationError

DSN = "https://publickey@o42.ingest.sentry.io/7"


class StubScope:
    def __init__(self) -> None:
        self.tags: dict[str, str] = {}
        self.fingerprint: list[str] = []

    def set_tag(self, key: str, value: str) -> None:
        self.tags[key] = value


class StubSdk:
    """Records what the real SDK would be asked to do; no network."""

    def __init__(self) -> None:
        self.init_kwargs: dict[str, object] = {}
        self.captured: list[BaseException] = []
        self.scope = StubScope()
        self.flush_timeouts: list[float] = []

    def init(self, **kwargs: object) -> None:
        self.init_kwargs = kwargs

    @contextmanager
    def new_scope(self) -> Iterator[StubScope]:
        yield self.scope

    def capture_exception(self, exc: BaseException) -> str:
        self.captured.append(exc)
        return "event-123"

    def flush(self, timeout: float) -> None:
        self.flush_timeouts.append(timeout)


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> StubSdk:
    sdk = StubSdk()
    monkeypatch.setattr(error_tracking, "sentry_sdk", sdk)
    monkeypatch.setattr(error_tracking, "_enabled", False)
    return sdk


def test_disabled_without_dsn(stub: StubSdk) -> None:
    assert error_tracking.init_error_tracking(None) is False
    assert error_tracking.capture_internal_error(RuntimeError("boom"), "dashboard") is None
    assert stub.init_kwargs == {}
    assert stub.captured == []


def test_init_is_privacy_locked(stub: StubSdk) -> None:
    assert error_tracking.init_error_tracking(DSN, "staging") is True
    assert stub.init_kwargs["dsn"] == DSN
    assert stub.init_kwargs["environment"] == "staging"
    assert stub.init_kwargs["traces_sample_rate"] == 0.0
    assert stub.init_kwargs["max_breadcrumbs"] == 0
    assert stub.init_kwargs["before_send"] is error_tracking.scrub_event
    collection = stub.init_kwargs["data_collection"]
    assert isinstance(collection, dict)
    assert collection["user_info"] is False
    assert collection["database_query_data"] is False
    assert collection["stack_frame_variables"] is False
    assert collection["frame_context_lines"] == 0


def test_capture_tags_command_and_flushes(stub: StubSdk) -> None:
    error_tracking.init_error_tracking(DSN)
    exc = RuntimeError("patient detail")
    assert error_tracking.capture_internal_error(exc, "dashboard") == "event-123"
    assert stub.captured == [exc]
    assert stub.scope.tags == {"command": "dashboard", "error_code": "internal_error"}
    assert stub.scope.fingerprint == ["RuntimeError", "dashboard"]
    assert stub.flush_timeouts == [2.0]


def test_scrub_event_strips_payloads_and_values() -> None:
    event = {
        "user": {"id": "dispatch"},
        "request": {"url": "https://example.invalid/?patient=1"},
        "extra": {"note": "record contents"},
        "breadcrumbs": [{"message": "clicked"}],
        "contexts": {"runtime": {"name": "python"}},
        "exception": {"values": [{"type": "RuntimeError", "value": "patient detail"}]},
        "tags": {"command": "dashboard"},
    }
    scrubbed = error_tracking.scrub_event(event, {})  # type: ignore[arg-type]
    assert scrubbed == {
        "exception": {"values": [{"type": "RuntimeError", "value": "<redacted>"}]},
        "tags": {"command": "dashboard"},
    }


def test_invalid_dsn_is_refused_without_echoing_it() -> None:
    with pytest.raises(ValidationError) as caught:
        error_tracking.validate_dsn("not-a-dsn-with-secret")
    assert caught.value.code == "invalid_choice"
    assert "not-a-dsn-with-secret" not in caught.value.message
    with pytest.raises(ValidationError):
        error_tracking.validate_dsn("ftp://key@host/1")
    with pytest.raises(ValidationError):
        error_tracking.validate_dsn("https://host-without-key/1")


def test_settings_resolve_sentry_environment() -> None:
    settings = resolve_settings(
        None,
        None,
        False,
        environ={
            "RIDGEWARD_SENTRY_DSN": f"  {DSN}  ",
            "RIDGEWARD_SENTRY_ENVIRONMENT": " staging ",
        },
    )
    assert settings.sentry_dsn == DSN
    assert settings.sentry_environment == "staging"
    blank = resolve_settings(None, None, False, environ={"RIDGEWARD_SENTRY_DSN": "  "})
    assert blank.sentry_dsn is None
    assert blank.sentry_environment == "production"
    with pytest.raises(ValidationError):
        resolve_settings(None, None, False, environ={"RIDGEWARD_SENTRY_DSN": "junk"})


def test_sdk_surface_still_exists() -> None:
    """Pin the SDK calls the integration relies on across upgrades."""
    sdk = error_tracking.sentry_sdk
    assert isinstance(sdk, SimpleNamespace) or all(
        hasattr(sdk, name) for name in ("init", "new_scope", "capture_exception", "flush")
    )
