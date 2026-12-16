#!/usr/bin/env python3
"""Fail when known-stale documentation claims reappear (ROADMAP P2-7 part 2).

The docs drift in recurring ways (old commands, old coverage floor, wrong
shortcut bindings, version-pinned changelog links). Each pattern below names
the drift and the correct replacement; CI and pre-commit run this over the
four developer-facing docs.

Exit 0 when clean, 1 when any stale claim is found.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

DOCS = [
    "README.md",
    "CONTRIBUTING.md",
    "WORKFLOW.md",
    "DEVELOPMENT.md",
]

# (compiled pattern, explanation of what to write instead)
PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\bmypy src tests\b"),
        "CI runs `mypy src` (strict via pyproject.toml), not `mypy src tests`",
    ),
    (re.compile(r"\b87\s*%"), "coverage floor is 74% (pyproject fail_under, --cov-fail-under=74)"),
    (re.compile(r"Ctrl\+\d"), "sidebar shortcuts are Alt+1..Alt+6 (v0.4.3+), not Ctrl+N"),
    (re.compile(r"`Ctrl\+R`"), "send request is Ctrl+Enter, not Ctrl+R"),
    (re.compile(r"`Ctrl\+/`"), "command palette is Ctrl+K, not Ctrl+/"),
    (re.compile(r"ruff check \."), "lint scope is `ruff check src/ tests/`, not `ruff check .`"),
    (
        re.compile(r"CHANGELOG_v\d+\.\d+\.\d+\.md"),
        "link the changelog/ directory, not a version-pinned file (goes stale every release)",
    ),
    (re.compile(r"3\.10/3\.11/3\.12(?![0-9/.])"), "test matrix is Python 3.10-3.14"),
]


def main() -> int:
    findings: list[str] = []
    root = Path(".")
    for name in DOCS:
        path = root / name
        if not path.exists():
            findings.append(f"{name}: missing entirely")
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for pattern, fix in PATTERNS:
                if pattern.search(line):
                    findings.append(f"{name}:{lineno}: {fix}\n    {line.strip()[:140]}")

    if findings:
        print(f"check_docs_claims: {len(findings)} stale claim(s)")
        for finding in findings:
            print(f"  - {finding}")
        return 1
    print("check_docs_claims: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
