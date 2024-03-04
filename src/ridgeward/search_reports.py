"""Search operation reports: summary and probability gaps.

Split from searchops, which keeps opening and advancing
operations. The summary states area coverage and clue counts
for one operation; gaps rank the areas still holding
probability, so the next search goes where it earns most.
Both read the operation as stored and write nothing.
"""

from __future__ import annotations

from ridgeward import records
from ridgeward.searchops import get_operation


def operation_summary(conn: records.Connection, operation_code: str) -> dict[str, object]:
    operation = get_operation(conn, operation_code)
    weighted = conn.execute(
        "SELECT COALESCE(SUM(probability_percent), 0) AS probability, "
        "COALESCE(SUM(probability_percent * coverage_percent), 0) AS weighted "
        "FROM search_areas WHERE operation_id = ? AND status != 'excluded'",
        (records.record_id(operation),),
    ).fetchone()
    probability = int(weighted["probability"])
    weighted_coverage = round(int(weighted["weighted"]) / probability, 1) if probability else 0.0
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM search_areas WHERE operation_id = ? "
        "GROUP BY status ORDER BY status",
        (records.record_id(operation),),
    ).fetchall()
    clues = conn.execute(
        "SELECT significance, COUNT(*) AS n FROM search_clues WHERE operation_id = ? "
        "GROUP BY significance ORDER BY significance",
        (records.record_id(operation),),
    ).fetchall()
    return {
        "operation_code": operation["code"],
        "status": operation["status"],
        "areas_by_status": {row["status"]: row["n"] for row in by_status},
        "probability_total_percent": probability,
        "weighted_coverage_percent": weighted_coverage,
        "clues_by_significance": {row["significance"]: row["n"] for row in clues},
    }


def operation_gaps(conn: records.Connection, operation_code: str) -> dict[str, object]:
    """Where the remaining probability still sits, worst first.

    Remaining probability for an area is
    ``probability * (100 - coverage)`` in hundredths of a percent
    point, exact integer arithmetic: a 60% area half covered still
    holds 3000 (30.00 points). Excluded areas hold none -- the
    decision to exclude is recorded, not a gap. Attention items
    are unassigned priority-1/2 areas and unverified high
    significance clues; the report answers negative while any
    exist on an operation that is not completed or cancelled.
    """
    operation = get_operation(conn, operation_code)
    area_rows = conn.execute(
        "SELECT a.code, a.name, a.status, a.priority, a.probability_percent, "
        "a.coverage_percent, t.code AS assigned_team_code FROM search_areas a "
        "LEFT JOIN teams t ON t.id = a.assigned_team_id WHERE a.operation_id = ? "
        "ORDER BY a.priority, a.code",
        (records.record_id(operation),),
    ).fetchall()
    gaps: list[dict[str, object]] = []
    allocated = 0
    for row in area_rows:
        probability = int(row["probability_percent"])
        coverage = int(row["coverage_percent"])
        excluded = row["status"] == "excluded"
        allocated += 0 if excluded else probability
        remaining = 0 if excluded else probability * (100 - coverage)
        gaps.append(
            {
                "area_code": row["code"],
                "name": row["name"],
                "status": row["status"],
                "priority": int(row["priority"]),
                "probability_percent": probability,
                "coverage_percent": coverage,
                "remaining_probability_x100": remaining,
                "assigned_team_code": row["assigned_team_code"],
                "unassigned_high_priority": (
                    row["assigned_team_code"] is None
                    and int(row["priority"]) <= 2
                    and row["status"] not in ("cleared", "excluded")
                ),
            }
        )
    gaps.sort(
        key=lambda item: (
            -int(str(item["remaining_probability_x100"])),
            int(str(item["priority"])),
            str(item["area_code"]),
        )
    )
    clue_rows = conn.execute(
        "SELECT id, kind, significance, found_at, description FROM search_clues "
        "WHERE operation_id = ? AND verified = 0 AND significance = 'high' "
        "ORDER BY found_at, id",
        (records.record_id(operation),),
    ).fetchall()
    unverified_high = [dict(row) for row in clue_rows]
    attention = sum(1 for gap in gaps if gap["unassigned_high_priority"]) + len(unverified_high)
    if operation["status"] in ("completed", "cancelled"):
        attention = 0
    return {
        "operation_code": operation["code"],
        "status": operation["status"],
        "probability_allocated_percent": allocated,
        "probability_unallocated_percent": 100 - allocated,
        "remaining_probability_x100": sum(
            int(str(gap["remaining_probability_x100"])) for gap in gaps
        ),
        "areas": gaps,
        "unverified_high_clues": unverified_high,
        "attention_count": attention,
    }
