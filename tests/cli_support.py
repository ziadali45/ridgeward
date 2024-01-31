"""Shared CLI runner and seed mechanics for every test suite.

``conftest`` re-exports these names and owns the fixtures; area
support modules state their seeds through the factories here.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ridgeward.cli import main

ACTOR = "dispatch"

# The shared seed day most area suites state their records on.
DAY = "2026-01-10"

# Dashboard counts for the snowmaking, facilities, and K9 areas,
# stated once: the dashboard shape pin splices these into its full
# key list and the round-07 suite checks each one on an empty hill.
SNOW_FACILITIES_K9_KEYS = (
    "snow_guns_running",
    "snow_guns_maintenance",
    "snow_sources_low",
    "snow_service_overdue",
    "facilities_restricted",
    "facilities_closed",
    "work_orders_overdue",
    "contractors_insurance_expired",
    "dogs_operational",
    "k9_deployments_open",
)


class Cli:
    """Run the real entry point and capture exit code plus parsed JSON."""

    def __init__(self, db_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.db_path = db_path
        self._capsys = capsys

    @property
    def capsys(self) -> pytest.CaptureFixture[str]:
        """The capture fixture, for building a second runner on one test."""
        return self._capsys

    def init_and_bootstrap(self) -> None:
        """Init a fresh database and bootstrap the dispatch admin."""
        code, _, err = self.run("init")
        assert code == 0, err
        code, _, err = self.run("auth", "bootstrap")
        assert code == 0, err

    def run(self, *args: str, actor: str | None = ACTOR) -> tuple[int, str, str]:
        argv = ["--db", str(self.db_path)]
        if actor is not None:
            argv += ["--actor", actor]
        argv += list(args)
        try:
            code = main(argv)
        except BaseException:
            # Argparse prints usage and raises SystemExit before the
            # capture below can run; drain it so the usage text does
            # not pollute the next command's captured stderr.
            self._capsys.readouterr()
            raise
        captured = self._capsys.readouterr()
        return code, captured.out, captured.err

    def json(self, *args: str, actor: str | None = ACTOR) -> tuple[int, object, str]:
        code, out, err = self.run("--json", *args, actor=actor)
        payload = json.loads(out) if out.strip() else None
        return code, payload, err

    def ok(self, *args: str, actor: str | None = ACTOR) -> object:
        code, payload, err = self.json(*args, actor=actor)
        assert code == 0, f"expected success, got {code}: {err}"
        return payload

    def error(self, *args: str, exit_code: int = 1, actor: str | None = ACTOR) -> str:
        """Run a command that must fail; return its stable error code."""
        code, _, err = self.json(*args, actor=actor)
        assert code == exit_code, f"expected exit {exit_code}, got {code}: {err}"
        return str(json.loads(err)["error"])

    def validation_error(self, *args: str, actor: str | None = ACTOR) -> str:
        """Run a command that must refuse as unusable input (exit 2).

        Validation refusals are the exit-2 half of the error
        contract; naming them here keeps suites from restating
        the exit code at every refusal.
        """
        return self.error(*args, exit_code=2, actor=actor)


# The dispatch admin every CLI test authenticates as. The secret
# travels only through the environment, exactly as in production.
TEST_SECRET = "test-dispatch-secret-0123456789"


def seed_member(
    cli: Cli,
    code: str = "M-01",
    *,
    role: str = "lead",
    certs: tuple[str, ...] = ("patrol", "first_aid"),
    expires_on: str = "2027-06-01",
) -> None:
    cli.ok(
        "member",
        "add",
        code,
        "--name",
        f"Member {code}",
        "--role",
        role,
        "--joined-on",
        "2024-11-01",
    )
    for kind in certs:
        cli.ok(
            "cert",
            "add",
            "--member",
            code,
            "--kind",
            kind,
            "--issued-on",
            "2025-01-01",
            "--expires-on",
            expires_on,
        )


def as_dict(payload: object) -> dict[str, object]:
    """Narrow a CLI payload to a dict, failing loudly otherwise."""
    assert isinstance(payload, dict)
    return payload


def as_list(payload: object) -> list[dict[str, object]]:
    """Narrow a CLI payload to a list of dicts."""
    assert isinstance(payload, list)
    assert all(isinstance(row, dict) for row in payload)
    return payload


def day_offset(offset: int) -> str:
    """An ISO date offset from today (UTC), for relative-date seeds."""
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def write_json(tmp_path: Path, name: str, payload: object) -> Path:
    """Write a JSON import payload under tmp_path and return its path."""
    target = tmp_path / name
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


def seed_zone(cli: Cli, code: str = "T-01", *, kind: str = "trail") -> None:
    cli.ok("zone", "add", code, "--name", f"Zone {code}", "--kind", kind)


def seed_zone_and_member(cli: Cli) -> None:
    """The common starting pair: one trail zone and one lead member."""
    seed_zone(cli)
    seed_member(cli)


def seed_open_incident(cli: Cli, code: str = "INC-01") -> object:
    """Report a minor incident in zone T-01 and return its record."""
    return cli.ok(
        "incident",
        "report",
        code,
        *flags(title="Skier down", severity="minor", zone="T-01"),
    )


def answer(cli: Cli, expected: int, *args: str, actor: str | None = ACTOR) -> object:
    """Run a command whose exit code is part of the answer."""
    code, payload, err = cli.json(*args, actor=actor)
    assert code == expected, f"expected exit {expected}, got {code}: {err}"
    return payload


def flags(**values: str | bool | None) -> tuple[str, ...]:
    """Build CLI flag arguments from keyword values.

    ``flags(member="M-01", low_only=True)`` becomes
    ``("--member", "M-01", "--low-only")``; None values are omitted so
    optional flags stay absent instead of passing an empty string.
    """
    built: list[str] = []
    for name, value in values.items():
        if value is None or value is False:
            continue
        built.append("--" + name.replace("_", "-"))
        if value is not True:
            built.append(value)
    return tuple(built)


def flag_values(
    overrides: dict[str, str | bool | None] | None = None,
    **values: str | bool | None,
) -> dict[str, str | bool | None]:
    """Seed flag defaults as a mutable dict, overrides winning.

    Support builders state their defaults once through here instead
    of repeating the annotated dict literal at every seed site; the
    override mapping travels positionally so a default and its
    override never collide as duplicate keywords.
    """
    merged = dict(values)
    merged.update(overrides or {})
    return merged


def seeded_cli(cli: Cli, seed: Callable[[Cli], None]) -> Cli:
    """Run one area seed function and hand back the same runner."""
    seed(cli)
    return cli


def area_ok(area: str) -> Callable[..., object]:
    """The ok wrapper for one command area: ``ok(cli, leaf, *args)``."""

    def ok(cli: Cli, *args: str) -> object:
        return cli.ok(area, *args)

    return ok


def area_error(area: str) -> Callable[..., None]:
    """The error wrapper for one area, asserting the exact code."""

    def error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
        assert cli.error(area, *args, exit_code=exit_code) == expected

    return error


def validation_error(error: Callable[..., object]) -> Callable[..., object]:
    """The exit-2 form of an area error wrapper.

    Validation refusals are the exit-2 half of the error
    contract, as with ``Cli.validation_error``; wrapping the
    area error once keeps suites from restating the exit code.
    """

    def wrapper(cli: Cli, expected: str, *args: object, **kwargs: object) -> object:
        return error(cli, expected, *args, exit_code=2, **kwargs)

    return wrapper


def area_raw_error(area: str) -> Callable[..., str]:
    """The raw error wrapper for one area, returning the code."""

    def raw_error(cli: Cli, *args: str, exit_code: int = 1) -> str:
        return cli.error(area, *args, exit_code=exit_code)

    return raw_error


def area_answer(area: str) -> Callable[..., object]:
    """The answer wrapper for one area, exit code part of the answer."""

    def answer_in(cli: Cli, expected: int, *args: str) -> object:
        return answer(cli, expected, area, *args)

    return answer_in


def leaf_helpers(
    area: str,
) -> tuple[Callable[..., object], Callable[..., None], Callable[..., object]]:
    """Ok/error/answer for leaves taking an optional code plus flags."""

    def ok(cli: Cli, leaf: str, code: str | None = None, **overrides: str) -> object:
        args = (code,) if code else ()
        return cli.ok(area, leaf, *args, *flags(**overrides))

    def error(
        cli: Cli,
        expected: str,
        leaf: str,
        code: str | None = None,
        *,
        exit_code: int = 1,
        **overrides: str,
    ) -> None:
        args = (code,) if code else ()
        assert cli.error(area, leaf, *args, *flags(**overrides), exit_code=exit_code) == expected

    def answer_in(
        cli: Cli, expected: int, leaf: str, code: str | None = None, **overrides: str | bool
    ) -> object:
        args = (code,) if code else ()
        return answer(cli, expected, area, leaf, *args, *flags(**overrides))

    return ok, error, answer_in


def coded_seed(
    area: str, leaf: str, default_code: str | None, **defaults: str | bool | None
) -> Callable[..., object]:
    """A register seed builder: coded leaf, exact defaults, overrides.

    Support modules state each seed once as data through here
    instead of repeating the defaults-plus-``_seed`` body per leaf.
    A default string may carry ``{code}`` for the record code, as
    in ``name="Lot {code}"``; overrides win and None omits a flag.
    """

    def seed(cli: Cli, code: str | None = default_code, **overrides: str | bool | None) -> object:
        assert code is not None, f"{area} {leaf} seed needs a code"
        values: dict[str, str | bool | None] = {
            key: (value.format(code=code) if isinstance(value, str) else value)
            for key, value in defaults.items()
        }
        values.update(overrides)
        return cli.ok(area, leaf, code, *flags(**values))

    return seed


def area_helpers(
    area: str,
) -> tuple[Callable[..., object], Callable[..., None], Callable[..., object], Callable[..., str]]:
    """Ok, error, answer, and raw-error wrappers for one area.

    Support modules unpack the wrappers they expose, so each area
    states its command prefix once instead of defining four
    near-identical forwarding functions.
    """
    return area_ok(area), area_error(area), area_answer(area), area_raw_error(area)


def flag_error_factory(error: Callable[..., object]) -> Callable[..., None]:
    """A refused-leaf helper stated as flag keywords, not raw argv."""

    def flag_error(
        cli: Cli,
        expected: str,
        leaf: str,
        code: str | None = None,
        exit_code: int = 1,
        **kw: str,
    ) -> None:
        args = (code,) if code else ()
        error(cli, expected, leaf, *args, *flags(**kw), exit_code=exit_code)

    return flag_error


def refused_factory(
    error: Callable[..., object],
) -> Callable[[str, dict[str, str]], Callable[..., None]]:
    """Refused-leaf helpers stating only what differs from a seed."""

    def refused(leaf: str, defaults: dict[str, str]) -> Callable[..., None]:
        def refuse(cli: Cli, expected: str, code: str, exit_code: int = 1, **kw: str) -> None:
            error(cli, expected, leaf, code, *flags(**{**defaults, **kw}), exit_code=exit_code)

        return refuse

    return refused


def flag_seed(area: str, leaf: str, **defaults: str | bool | None) -> Callable[..., object]:
    """A codeless seed builder: exact flag defaults, overrides win."""

    def seed(cli: Cli, **overrides: str | bool | None) -> object:
        values: dict[str, str | bool | None] = {**defaults, **overrides}
        return cli.ok(area, leaf, *flags(**values))

    return seed


# The exact morning-briefing header contract, stated once beside
# the payload helper so suites pin the shape without restating it.
BRIEFING_HEADER_KEYS = frozenset(
    {
        "active_members",
        "banquet_bookings_today",
        "banquet_enquiries_without_coordinator",
        "banquet_milestones_overdue",
        "banquet_spaces_open",
        "bookings_today",
        "closed_zones",
        "complaints_open",
        "debrief_actions_overdue",
        "dogs_operational",
        "equipment_overdue",
        "events_open",
        "events_running",
        "expired_certifications",
        "facilities_closed",
        "fleet_service_overdue",
        "fleet_work_orders_open",
        "forecast_stale_regions",
        "instructors_active",
        "k9_deployments_open",
        "kids_enrolled_today",
        "kids_present_today",
        "kids_rooms_open",
        "kids_unnotified_incidents_today",
        "lift_defects_critical_open",
        "lifts_closed",
        "lifts_maintenance",
        "lifts_operating",
        "lodge_arrivals_today",
        "lodge_housekeeping_overdue",
        "lodge_properties_open",
        "lodge_rooms_ready",
        "lost_items_unclaimed",
        "lots_full",
        "low_stock_products",
        "loyalty_campaigns_live",
        "loyalty_members_active",
        "loyalty_points_expiring_soon",
        "loyalty_points_outstanding",
        "open_incidents",
        "open_zones",
        "parking_incidents_open",
        "passes_active",
        "rentals_overdue",
        "retail_orders_overdue",
        "scans_refused_today",
        "segment_checks_overdue",
        "segments_needs_repair",
        "shops_open",
        "sla_overdue",
        "snow_guns_running",
        "snow_sources_low",
        "spa_bookings_today",
        "spa_pools_open_without_check",
        "spa_rooms_open",
        "standdowns_active",
        "tabs_open",
        "tour_departures_today",
        "tour_unsigned_bookings_today",
        "tour_weather_holds_today",
        "vehicles_in_service",
        "vehicles_inside",
        "vehicles_out_of_service",
        "venues_open",
        "wellness_flags_today",
        "work_orders_overdue",
    }
)


def briefing_payload(cli: Cli, expected: int, *args: str) -> dict[str, object]:
    """The morning briefing payload, asserting its quiet/not exit code."""
    code, payload, err = cli.json("report", "briefing", *args)
    assert code == expected, f"briefing exit {expected}, got {code}: {err}"
    assert isinstance(payload, dict), err
    return payload


SeedMember = Callable[..., None]


def late_cancel_refused(
    error: Callable[..., object],
    cli: Cli,
    expected: str,
    leaf: str,
    code: str,
    *status: str,
    at: str | None = None,
) -> None:
    """A cancellation stated too late, refused with its exact code.

    Every booking area refuses the same late cancellation the
    same way; suites state only the area error wrapper, the
    leaf, the record, and whether the leaf takes a status word
    and a moment.
    """
    args = [leaf, code, *status, "--reason", "too late"]
    if at is not None:
        args += ["--at", at]
    error(cli, expected, *args)
