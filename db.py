"""Shared database connection and schema initialization."""

import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prizepicks.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS picks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    date            TEXT NOT NULL,
    projection_id   TEXT NOT NULL,
    player_name     TEXT NOT NULL,
    stat_type       TEXT NOT NULL,
    line_score      REAL NOT NULL,
    trending_count  INTEGER NOT NULL,
    popularity_rank INTEGER NOT NULL,
    game_start_time TEXT,
    actual_stat     REAL,
    hit             INTEGER,
    resolved_date   TEXT,
    UNIQUE(date, projection_id)
);
"""


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_connection()
    conn.executescript(SCHEMA)
    conn.close()
