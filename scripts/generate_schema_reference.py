#!/usr/bin/env python3
"""Regenerate src/equinox/storage/schema.sql from the cumulative migrations.

`schema.sql` is a REFERENCE ONLY artifact (see AGENTS.md): the authoritative
schema is whatever the migration chain in storage/migrations.py produces. The
file had drifted out of existence in practice (missing global_variables from
v23, oauth_clients.token_auth/verify_ssl from v24, history
.request_correlation_id from v25), so it is now machine-generated and locked
in by tests/storage/test_schema_reference_sync.py.

How it works:
  1. Build a throwaway database and run the real migration chain through
     the production Database class (no hand-copied DDL).
  2. Dump each object's CREATE statement verbatim from sqlite_master,
     ordered: tables (sorted), then indexes (sorted).
  3. Write the file, or with --check, diff it against the on-disk file and
     exit 1 on drift (CI-usable).

Usage:
  python scripts/generate_schema_reference.py            # regenerate
  python scripts/generate_schema_reference.py --check    # verify only
"""

from __future__ import annotations

import argparse
import gc
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

SCHEMA_PATH = Path("src/equinox/storage/schema.sql")

HEADER = """\
-- Equinox schema reference - GENERATED FILE, DO NOT EDIT.
--
-- The authoritative schema is the cumulative result of the migrations in
-- src/equinox/storage/migrations.py (Database.__init__ runs them). This
-- file mirrors that end state for humans and tooling:
--
--   regenerate : python scripts/generate_schema_reference.py
--   verify     : python scripts/generate_schema_reference.py --check
--   enforced by: tests/storage/test_schema_reference_sync.py
--
-- Baseline version: v25 (see MIGRATIONS).
"""


def build_migrated_db(db_path: str) -> None:
    """Create a database and run the full migration chain via Database."""
    from equinox.storage.database import Database

    db = Database(db_path)
    # Ensure any pooled connection is released before introspection opens a
    # second connection to the same file.
    del db
    gc.collect()


def normalize_create_table(sql: str) -> str:
    """Pretty-print a CREATE TABLE statement, one column/constraint per line.

    ALTER TABLE ADD COLUMN rewrites the stored sqlite_master sql with the new
    column spliced inline, often collapsing the whole statement onto one
    line. Re-emit it in the standard layout (comma-split at paren depth 0)
    without altering any definition text.
    """
    open_paren = sql.index("(")
    close_paren = sql.rindex(")")
    head = sql[: open_paren + 1].strip()
    # Strip inline "--" comments first: they would otherwise swallow the
    # separator comma when the statement is reflowed onto new lines. These
    # DDL strings contain no "--" inside literals (defaults are '', '[]',
    # '{}', 'client_credentials', '/').
    body = re.sub(r"--[^\n]*", "", sql[open_paren + 1 : close_paren])
    tail = sql[close_paren:].strip()

    fragments: list[str] = []
    depth = 0
    current: list[str] = []
    for char in body:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            fragments.append("".join(current))
            current = []
        else:
            current.append(char)
    if current:
        fragments.append("".join(current))

    lines = [head]
    cleaned = [" ".join(fragment.split()) for fragment in fragments if fragment.strip()]
    for i, fragment in enumerate(cleaned):
        suffix = "," if i < len(cleaned) - 1 else ""
        lines.append(f"    {fragment}{suffix}")
    lines.append(tail)
    return "\n".join(lines)


def dump_schema(db_path: str) -> str:
    """Return the normalized schema text for the migrated database."""
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()

        def objects(obj_type: str) -> list[tuple[str, str]]:
            rows = cur.execute(
                "SELECT name, sql FROM sqlite_master "
                "WHERE type = ? AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL "
                "ORDER BY name",
                (obj_type,),
            ).fetchall()
            return [(name, sql.strip().rstrip(";")) for name, sql in rows]

        tables = [(name, normalize_create_table(sql)) for name, sql in objects("table")]
        indexes = objects("index")

        parts = [HEADER, ""]
        for name, sql in tables:
            parts.append(f"-- {name}")
            parts.append(sql + ";")
            parts.append("")
        if indexes:
            parts.append("-- indexes")
            for name, sql in indexes:
                parts.append(f"-- {name}")
                parts.append(sql + ";")
                parts.append("")
        return "\n".join(parts).rstrip("\n") + "\n"
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="verify on-disk file instead of writing"
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="equinox-schema-") as tmp:
        db_path = str(Path(tmp) / "schema.db")
        build_migrated_db(db_path)
        generated = dump_schema(db_path)

    if args.check:
        if not SCHEMA_PATH.exists():
            print(
                f"generate_schema_reference: {SCHEMA_PATH} is missing - run without --check to generate it"
            )
            return 1
        current = SCHEMA_PATH.read_text(encoding="utf-8")
        if current != generated:
            import difflib

            diff = difflib.unified_diff(
                current.splitlines(),
                generated.splitlines(),
                fromfile=str(SCHEMA_PATH),
                tofile="generated",
                lineterm="",
            )
            print("generate_schema_reference: schema.sql is out of date")
            print("\n".join(list(diff)[:60]))
            return 1
        print("generate_schema_reference: schema.sql is in sync")
        return 0

    SCHEMA_PATH.write_text(generated, encoding="utf-8")
    tables = generated.count("CREATE TABLE")
    print(f"generate_schema_reference: wrote {SCHEMA_PATH} ({tables} tables)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
