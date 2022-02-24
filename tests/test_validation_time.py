"""Unit tests for parsing and validation primitives."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from ridgeward.config import resolve_settings
from ridgeward.errors import ValidationError
from ridgeward.timeutil import parse_date, parse_datetime
from ridgeward.validation import escape_like, require_code, require_int, require_text


def test_parse_date_strict() -> None:
    assert parse_date("2026-01-15", "d") == date(2026, 1, 15)
    for bad in ("2026-1-15", "15/01/2026", "2026-02-30", "", "tomorrow"):
        with pytest.raises(ValidationError) as excinfo:
            parse_date(bad, "d")
        assert excinfo.value.code == "invalid_date"
        assert excinfo.value.exit_code == 2


def test_parse_datetime_utc_only() -> None:
    assert parse_datetime("2026-01-15T08:30", "t") == datetime(2026, 1, 15, 8, 30)
    assert parse_datetime("2026-01-15T08:30:00Z", "t") == datetime(2026, 1, 15, 8, 30)
    for bad in ("2026-01-15", "2026-01-15T08:30+02:00", "next monday"):
        with pytest.raises(ValidationError) as excinfo:
            parse_datetime(bad, "t")
        assert excinfo.value.code == "invalid_datetime"


def test_require_helpers_refuse_silent_correction() -> None:
    assert require_text("  Ana  ", "name") == "Ana"
    with pytest.raises(ValidationError):
        require_text("   ", "name")
    assert require_code("m-01") == "M-01"
    with pytest.raises(ValidationError):
        require_code("has space")
    assert require_int(3, "n", minimum=1, maximum=5) == 3
    with pytest.raises(ValidationError):
        require_int(6, "n", maximum=5)
    with pytest.raises(ValidationError):
        require_int(True, "n")


def test_escape_like() -> None:
    assert escape_like("100%_\\") == "100\\%\\_\\\\"


def test_resolve_settings_precedence() -> None:
    env = {"RIDGEWARD_DB": "/tmp/from-env.db", "RIDGEWARD_ACTOR": "env-actor"}
    settings = resolve_settings(None, None, False, env)
    assert str(settings.db_path) == "/tmp/from-env.db"
    assert settings.actor == "env-actor"
    settings = resolve_settings("/tmp/flag.db", "flag-actor", True, env)
    assert str(settings.db_path) == "/tmp/flag.db"
    assert settings.actor == "flag-actor"
    assert settings.json_output is True
    settings = resolve_settings(None, "  ", False, {})
    assert settings.actor is None
