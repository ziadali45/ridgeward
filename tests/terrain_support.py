"""Seed builders for the terrain boundary, feature, and repair suites."""

from __future__ import annotations

from cli_support import Cli, area_error, flags, seed_member, seed_zone, validation_error


def seed_terrain_base(cli: Cli) -> None:
    """Trail zone T-01, terrain-park zone TP-01, and lead member M-01."""
    seed_zone(cli)
    seed_zone(cli, "TP-01", kind="terrain_park")
    seed_member(cli)


def _seed_terrain(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    values: dict[str, str | bool | None] = {**defaults, **overrides}
    return cli.ok("terrain", leaf, code, *flags(**values))


def seed_segment(cli: Cli, code: str = "SEG-01", **overrides: str | None) -> object:
    return _seed_terrain(
        cli,
        "segment-add",
        code,
        {
            "zone": "T-01",
            "name": f"Segment {code}",
            "kind": "rope_line",
            "length_m": "450",
            "check_interval_days": "7",
            "installed_on": "2026-01-01",
        },
        overrides,
    )


def seed_feature(cli: Cli, code: str = "FEA-01", **overrides: str | None) -> object:
    return _seed_terrain(
        cli,
        "feature-add",
        code,
        {
            "zone": "TP-01",
            "name": f"Feature {code}",
            "kind": "jump",
            "size_m": "12",
            "built_on": "2026-01-01",
        },
        overrides,
    )


def seed_repair(cli: Cli, code: str = "REP-01", **overrides: str | None) -> object:
    return _seed_terrain(
        cli,
        "repair-add",
        code,
        {
            "segment": "SEG-01",
            "title": f"Repair {code}",
            "priority": "normal",
            "opened_on": "2026-01-06",
        },
        overrides,
    )


def seed_boundary(cli: Cli) -> None:
    """Terrain base plus segment SEG-01."""
    seed_terrain_base(cli)
    seed_segment(cli)


def seed_park(cli: Cli) -> None:
    """Terrain base plus feature FEA-01."""
    seed_terrain_base(cli)
    seed_feature(cli)


def check_segment(cli: Cli, result: str, at: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "segment": "SEG-01",
        "member": "M-01",
        "result": result,
        "checked_at": at,
        **extra,
    }
    return cli.ok("terrain", "check-record", *flags(**values))


def inspect_feature(cli: Cli, result: str, at: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "feature": "FEA-01",
        "member": "M-01",
        "result": result,
        "inspected_at": at,
        **extra,
    }
    return cli.ok("terrain", "inspection-record", *flags(**values))


def add_closure(cli: Cli, code: str, starts: str, ends: str) -> object:
    return cli.ok(
        "terrain",
        "closure-add",
        code,
        *flags(feature="FEA-01", starts_on=starts, ends_on=ends, reason="Reshape lip"),
    )


terrain_error = area_error("terrain")
terrain_validation_error = validation_error(terrain_error)
