"""Shared helpers for the commerce report suites.

Commerce seeds come from the owning areas' own support
builders, so a commerce figure is always checked against
records the real commands created. The helpers here only run
a commerce leaf and pull one area's row out of its rows.
"""

from conftest import Cli, as_dict


def commerce(cli: Cli, leaf: str, *args: str, expected: int = 0) -> dict[str, object]:
    """Run one commerce leaf, asserting its exit code exactly."""
    code, payload, err = cli.json("commerce", leaf, *args)
    assert code == expected, f"commerce {leaf}: expected {expected}, got {code}: {err}"
    return as_dict(payload)


def _single_row(payload: dict[str, object], key: str, value: str) -> dict[str, object]:
    """The single row whose stated key carries the stated value."""
    rows = payload["rows"]
    assert isinstance(rows, list)
    matches = [row for row in rows if isinstance(row, dict) and row.get(key) == value]
    assert len(matches) == 1, f"expected one {value} row, got {matches}"
    return matches[0]


def area_row(payload: dict[str, object], area: str) -> dict[str, object]:
    """The single row for one trading area in a commerce report."""
    return _single_row(payload, "area", area)


def group_row(payload: dict[str, object], group: str) -> dict[str, object]:
    """The single row for one group label in a commerce report."""
    return _single_row(payload, "group", group)
