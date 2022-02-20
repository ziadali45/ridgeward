"""Output rendering: JSON for machines, aligned text for people.

Renderers format only. Every derivation (counts, shortfalls, statuses)
happens in the domain layer before a value reaches this module.
"""

from __future__ import annotations

import json


def render_json(payload: object) -> str:
    return json.dumps(payload, indent=2, sort_keys=True)


def _cell(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def render_table(rows: list[dict[str, object]]) -> str:
    if not rows:
        return "(no records)"
    columns = list(rows[0].keys())
    widths = {
        column: max(len(column), *(len(_cell(row.get(column))) for row in rows))
        for column in columns
    }
    header = "  ".join(column.ljust(widths[column]) for column in columns)
    separator = "  ".join("-" * widths[column] for column in columns)
    lines = [header, separator]
    for row in rows:
        lines.append("  ".join(_cell(row.get(column)).ljust(widths[column]) for column in columns))
    return "\n".join(lines)


def render_record(record: dict[str, object]) -> str:
    width = max(len(key) for key in record) if record else 0
    lines: list[str] = []
    for key, value in record.items():
        if isinstance(value, dict):
            lines.append(f"{key}:")
            for sub_key, sub_value in value.items():
                lines.append(f"  {sub_key}: {_cell(sub_value)}")
        elif isinstance(value, list):
            lines.append(f"{key}: {', '.join(_cell(item) for item in value) or '-'}")
        else:
            lines.append(f"{key.ljust(width)}  {_cell(value)}")
    return "\n".join(lines)


def render(payload: object, *, json_output: bool) -> str:
    if json_output:
        return render_json(payload)
    if isinstance(payload, list):
        rows = [row for row in payload if isinstance(row, dict)]
        return render_table(rows)
    if isinstance(payload, dict):
        return render_record(payload)
    return _cell(payload)
