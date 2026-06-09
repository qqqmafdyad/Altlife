from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).with_name("altlife.sqlite3")

SCHEMA = """
CREATE TABLE IF NOT EXISTS lives (
  id TEXT PRIMARY KEY,
  data TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS turns (
  id TEXT PRIMARY KEY,
  life_id TEXT NOT NULL,
  year INTEGER NOT NULL,
  data TEXT NOT NULL,
  FOREIGN KEY(life_id) REFERENCES lives(id)
);
CREATE TABLE IF NOT EXISTS reports (
  life_id TEXT PRIMARY KEY,
  data TEXT NOT NULL,
  FOREIGN KEY(life_id) REFERENCES lives(id)
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def save_life(life: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO lives (id, data) VALUES (?, ?)",
            (life["id"], json.dumps(life, ensure_ascii=False)),
        )


def get_life(life_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT data FROM lives WHERE id = ?", (life_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def save_turn(turn: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO turns (id, life_id, year, data) VALUES (?, ?, ?, ?)",
            (turn["id"], turn["life_id"], turn["year"], json.dumps(turn, ensure_ascii=False)),
        )


def get_turn(turn_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT data FROM turns WHERE id = ?", (turn_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def list_turns(life_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT data FROM turns WHERE life_id = ? ORDER BY year ASC", (life_id,)).fetchall()
    return [json.loads(row["data"]) for row in rows]


def latest_turn(life_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT data FROM turns WHERE life_id = ? ORDER BY year DESC LIMIT 1", (life_id,),
        ).fetchone()
    return json.loads(row["data"]) if row else None


def save_report(life_id: str, report: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO reports (life_id, data) VALUES (?, ?)",
            (life_id, json.dumps(report, ensure_ascii=False)),
        )


def get_report(life_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT data FROM reports WHERE life_id = ?", (life_id,)).fetchone()
    return json.loads(row["data"]) if row else None
