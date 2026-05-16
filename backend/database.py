"""SQLite database initialisation and connection management."""

import sqlite3
from config import Config


def get_connection() -> sqlite3.Connection:
    """Return a new SQLite connection with row_factory set to Row."""
    conn = sqlite3.connect(Config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    """Create all tables and apply any missing column migrations."""
    ddl = """
    CREATE TABLE IF NOT EXISTS assets (
        id            INTEGER  PRIMARY KEY AUTOINCREMENT,
        ticker        TEXT     NOT NULL UNIQUE,
        name          TEXT     NOT NULL,
        quantity      REAL     NOT NULL CHECK(quantity > 0),
        avg_cost      REAL     NOT NULL CHECK(avg_cost > 0),
        currency      TEXT     NOT NULL DEFAULT 'USD',
        asset_type    TEXT     NOT NULL DEFAULT 'stock'
                               CHECK(asset_type IN ('stock', 'etf', 'crypto')),
        input_mode    TEXT     NOT NULL DEFAULT 'units'
                               CHECK(input_mode IN ('units', 'amount')),
        amount_invested REAL   NOT NULL DEFAULT 0,
        purchase_date DATE,
        notes         TEXT,
        created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """
    with get_connection() as conn:
        conn.executescript(ddl)
        _migrate(conn)


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after the initial schema without losing existing data."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(assets)").fetchall()}
    migrations = [
        ("input_mode",       "ALTER TABLE assets ADD COLUMN input_mode TEXT NOT NULL DEFAULT 'units'"),
        ("amount_invested",  "ALTER TABLE assets ADD COLUMN amount_invested REAL NOT NULL DEFAULT 0"),
        ("purchase_date",    "ALTER TABLE assets ADD COLUMN purchase_date DATE"),
        ("notes",            "ALTER TABLE assets ADD COLUMN notes TEXT"),
    ]
    for col, sql in migrations:
        if col not in existing:
            conn.execute(sql)
    conn.commit()
