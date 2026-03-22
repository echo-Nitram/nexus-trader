"""
Nexus AI Trader 2026 - Database Manager
Handles SQLite migrations and LanceDB initialization.
"""

import sqlite3
from pathlib import Path

from config import DATA_DIR, MIGRATIONS_DIR
from logger import get_logger

log = get_logger("database")

DB_PATH = DATA_DIR / "nexus.db"


def get_connection() -> sqlite3.Connection:
    """Get a SQLite connection with optimized settings."""
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _ensure_schema_version_table(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_version (
            version     INTEGER PRIMARY KEY,
            filename    TEXT NOT NULL,
            applied_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()


def _get_applied_versions(conn: sqlite3.Connection) -> set[int]:
    cursor = conn.execute("SELECT version FROM schema_version ORDER BY version")
    return {row[0] for row in cursor.fetchall()}


def run_migrations():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    _ensure_schema_version_table(conn)
    applied = _get_applied_versions(conn)
    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    pending_count = 0
    for filepath in migration_files:
        version = int(filepath.stem.split("_")[0])
        if version in applied: continue
        log.info(f"Applying migration {filepath.name}...")
        sql = filepath.read_text(encoding="utf-8")
        try:
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_version (version, filename) VALUES (?, ?)", (version, filepath.name))
            conn.commit()
            pending_count += 1
        except Exception as e:
            conn.rollback()
            log.error(f"Migration {filepath.name} failed: {e}")
            raise
    conn.close()
    if pending_count == 0:
        log.info("Database is up to date (no pending migrations)")
    else:
        log.info(f"Applied {pending_count} migration(s)")


def init_lancedb():
    lance_dir = DATA_DIR / "lancedb"
    lance_dir.mkdir(parents=True, exist_ok=True)
    log.info(f"LanceDB directory ready: {lance_dir}")
    return lance_dir
