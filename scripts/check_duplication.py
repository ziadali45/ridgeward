"""Duplication gate: duplicate lines, repeated blocks, near-duplicate functions.

The measure is fixed and deliberately simple so numbers stay comparable
round over round: non-blank, non-comment lines, stripped; exact
duplicate lines raw and filtered (trivial closers removed); repeated
6-line blocks within each tree; near-duplicate function pairs by
Jaccard similarity over normalized body lines at 0.80 or above.

Ceilings ratchet down only. When a refactor lowers a measure, lower
its ceiling in the same change; never raise a ceiling to turn a red
gate green. A red gate is reported red.
"""

from __future__ import annotations

import ast
import collections
import itertools
import pathlib
import sys

TRIVIAL = {"}", ")", "]", "else:", "try:", "return", '"""', "(", "[", "{", ","}

# Ceilings ratcheted down after the round 05 dedup (insert-and-audit
# home, namespace imports, keyword flag building in tests), and again
# when dead duplicate order/period definitions left command modules.
# src filtered 32.99% / 77 blocks; tests filtered 28.56% / 5 blocks;
# round 06 data-driven handlers lowered src filtered 33.44 -> 32.98.
# Round 07 merged three areas at 33.24% / 79 blocks and deduped
# back under: one active-member rule, a register-insert tail, a
# briefing source table, and spec-driven register importers brought
# src to 32.93% / 65 blocks and tests to 27.75% / 5; ceilings
# ratcheted down to match.
# near-duplicate pairs 0 in both trees.
CEILINGS: dict[str, dict[str, float]] = {
    "src": {"filtered_pct": 32.82, "blocks": 65, "near_dup_pairs": 0},
    "tests": {"filtered_pct": 27.73, "blocks": 5, "near_dup_pairs": 0},
}


def normalized_lines(path: pathlib.Path) -> list[str]:
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        text = raw.strip()
        if text and not text.startswith("#"):
            lines.append(text)
    return lines


def function_bodies(path: pathlib.Path) -> list[tuple[str, frozenset[str]]]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    found: list[tuple[str, frozenset[str]]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            segment = ast.get_source_segment(source, node) or ""
            body = frozenset(
                line.strip()
                for line in segment.splitlines()[1:]
                if line.strip() and not line.strip().startswith("#")
            )
            if len(body) >= 5:
                found.append((f"{path.name}:{node.name}", body))
    return found


def measure(root: pathlib.Path) -> dict[str, float]:
    files = sorted(p for p in root.rglob("*.py") if ".git" not in p.parts)
    per_file = {p: normalized_lines(p) for p in files}
    lines = [line for file_lines in per_file.values() for line in file_lines]
    counts = collections.Counter(lines)
    raw_dup = sum(c - 1 for c in counts.values() if c > 1)
    filtered = [line for line in lines if line not in TRIVIAL and len(line) > 3]
    fcounts = collections.Counter(filtered)
    filtered_dup = sum(c - 1 for c in fcounts.values() if c > 1)

    blocks: collections.Counter[tuple[str, ...]] = collections.Counter()
    for file_lines in per_file.values():
        for i in range(len(file_lines) - 5):
            blocks[tuple(file_lines[i : i + 6])] += 1
    repeated_blocks = sum(c - 1 for c in blocks.values() if c > 1)

    funcs: list[tuple[str, frozenset[str]]] = []
    for path in files:
        funcs.extend(function_bodies(path))
    near_dup = 0
    for (_, body_a), (_, body_b) in itertools.combinations(funcs, 2):
        union = body_a | body_b
        if union and len(body_a & body_b) / len(union) >= 0.80:
            near_dup += 1

    return {
        "files": len(files),
        "lines": len(lines),
        "raw_pct": 100 * raw_dup / len(lines) if lines else 0.0,
        "filtered_pct": 100 * filtered_dup / len(filtered) if filtered else 0.0,
        "blocks": repeated_blocks,
        "functions": len(funcs),
        "near_dup_pairs": near_dup,
    }


def main(argv: list[str]) -> int:
    roots = argv or ["src", "tests"]
    failures: list[str] = []
    for root_name in roots:
        result = measure(pathlib.Path(root_name))
        print(
            f"{root_name}: {int(result['files'])} files, "
            f"{int(result['lines'])} non-blank non-comment lines, "
            f"raw duplicate {result['raw_pct']:.2f}%, "
            f"filtered duplicate {result['filtered_pct']:.2f}%, "
            f"repeated 6-line blocks {int(result['blocks'])}, "
            f"near-duplicate pairs {int(result['near_dup_pairs'])} "
            f"({int(result['functions'])} functions)"
        )
        ceilings = CEILINGS.get(root_name)
        if ceilings is None:
            continue
        for metric, ceiling in ceilings.items():
            value = result[metric]
            status = "ok" if value <= ceiling else "OVER"
            print(f"  {metric}: {value:.2f} <= ceiling {ceiling:.2f} [{status}]")
            if value > ceiling:
                failures.append(f"{root_name} {metric} {value:.2f} exceeds ceiling {ceiling:.2f}")
    if failures:
        for failure in failures:
            print(f"duplication gate FAILED: {failure}", file=sys.stderr)
        return 1
    print("duplication gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
