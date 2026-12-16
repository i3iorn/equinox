"""Schema reference sync: storage/schema.sql must match the migrated schema.

ROADMAP P2-7 part 1: schema.sql is a generated reference (scripts
/generate_schema_reference.py); these tests make the reference trustworthy
permanently by diffing its structure against a freshly migrated database.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from equinox.storage.database import Database

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "src" / "equinox" / "storage" / "schema.sql"

Column = tuple  # (name, type, notnull, dflt, pk)


def introspect(conn: sqlite3.Connection) -> dict[str, dict]:
    """Structural snapshot of a database (tables, columns, explicit indexes).

    Deliberately text-free: compares PRAGMA-derived structure only, so
    cosmetic DDL differences between the reference file and the live
    migration chain never false-fail, while any table/column/index drift
    does fail.
    """
    tables: dict[str, dict] = {}
    names = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    for table in names:
        columns: list[Column] = [
            (row[1], (row[2] or "").upper(), row[3], row[4], row[5])
            for row in conn.execute(f'PRAGMA table_info("{table}")')
        ]
        indexes: dict[str, tuple[tuple[str, ...], int]] = {}
        for row in conn.execute(f"PRAGMA index_list('{table}')"):
            index_name, unique = row[1], row[2]
            if index_name.startswith("sqlite_autoindex"):
                continue
            cols = tuple(r[2] for r in conn.execute(f'PRAGMA index_info("{index_name}")'))
            indexes[index_name] = (cols, unique)
        tables[table] = {"columns": columns, "indexes": indexes}
    return tables


@pytest.fixture(scope="module")
def migrated_schema(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    db_path = tmp_path_factory.mktemp("migrated") / "live.db"
    db = Database(str(db_path))
    del db
    conn = sqlite3.connect(str(db_path))
    try:
        return introspect(conn)
    finally:
        conn.close()


def _reference_schema() -> str:
    text = SCHEMA_PATH.read_text(encoding="utf-8")
    assert text.strip(), "schema.sql is empty"
    return text


def test_reference_file_includes_v23_to_v25_objects() -> None:
    text = _reference_schema()
    # Objects that had drifted out of the reference file (ROADMAP P2-7).
    assert "CREATE TABLE global_variables" in text
    assert "token_auth" in text
    assert "request_correlation_id" in text


def test_schema_reference_matches_migrated_database(
    migrated_schema: dict[str, dict],
) -> None:
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(_reference_schema())
        reference = introspect(conn)
    finally:
        conn.close()
    assert reference == migrated_schema, (
        "schema.sql drifted from the migration chain - regenerate it with "
        "python scripts/generate_schema_reference.py"
    )


def test_sync_check_detects_a_removed_column(
    migrated_schema: dict[str, dict],
) -> None:
    """The comparator must fail when a column disappears (exit criterion)."""
    text = _reference_schema()
    marker = "token_auth TEXT DEFAULT 'body',"
    assert marker in text, "expected token_auth column line in generated schema"
    drifted = text.replace(marker + "\n", "").replace(marker, "")
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(drifted)
        broken = introspect(conn)
    finally:
        conn.close()
    assert broken != migrated_schema
    assert broken["oauth_clients"]["columns"] != migrated_schema["oauth_clients"]["columns"]
