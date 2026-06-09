from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).with_name("altlife.sqlite3")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS lives (
  id TEXT PRIMARY KEY,
  user_id TEXT,
  data TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(user_id) REFERENCES users(id)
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
CREATE TABLE IF NOT EXISTS life_shares (
  token TEXT PRIMARY KEY,
  life_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  revoked_at TEXT,
  last_accessed_at TEXT,
  FOREIGN KEY(life_id) REFERENCES lives(id),
  FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS model_preferences (
  user_id TEXT PRIMARY KEY,
  tier TEXT NOT NULL DEFAULT 'mid',
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS model_usage (
  user_id TEXT NOT NULL,
  usage_date TEXT NOT NULL,
  high_count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(user_id, usage_date),
  FOREIGN KEY(user_id) REFERENCES users(id)
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(lives)").fetchall()}
        if "user_id" not in columns:
            conn.execute("ALTER TABLE lives ADD COLUMN user_id TEXT")


def create_user(user: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (user["id"], user["username"], user["password_hash"]),
        )


def get_user(user_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def get_user_by_username(username: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username,)).fetchone()
    return dict(row) if row else None


def save_session(session_id: str, user_id: str, expires_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO sessions (id, user_id, expires_at) VALUES (?, ?, ?)",
            (session_id, user_id, expires_at),
        )


def get_session_user(session_id: str, now: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT users.* FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.id = ? AND sessions.expires_at > ?
            """,
            (session_id, now),
        ).fetchone()
    return dict(row) if row else None


def delete_session(session_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def delete_expired_sessions(now: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))


def save_life(life: dict[str, Any], user_id: str | None = None) -> None:
    with connect() as conn:
        if user_id is None:
            row = conn.execute("SELECT user_id FROM lives WHERE id = ?", (life["id"],)).fetchone()
            user_id = row["user_id"] if row else None
        conn.execute(
            "INSERT OR REPLACE INTO lives (id, user_id, data) VALUES (?, ?, ?)",
            (life["id"], user_id, json.dumps(life, ensure_ascii=False)),
        )


def get_life(life_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT data FROM lives WHERE id = ?", (life_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def get_life_owner(life_id: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT user_id FROM lives WHERE id = ?", (life_id,)).fetchone()
    return row["user_id"] if row else None


def list_life_summaries(user_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, data, created_at FROM lives WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    summaries = []
    for row in rows:
        life = json.loads(row["data"])
        profile = life["profile"]
        summaries.append(
            {
                "id": row["id"],
                "name": profile["name"],
                "birth_year": profile["birth_year"],
                "current_year": life["current_year"],
                "age": life["age"],
                "is_alive": life["is_alive"],
                "created_at": row["created_at"],
            }
        )
    return summaries


def get_model_preference(user_id: str) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT tier FROM model_preferences WHERE user_id = ?", (user_id,)).fetchone()
    return row["tier"] if row else None


def set_model_preference(user_id: str, tier: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO model_preferences (user_id, tier, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET tier = excluded.tier, updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, tier),
        )


def get_high_model_usage(user_id: str, usage_date: str) -> int:
    with connect() as conn:
        row = conn.execute(
            "SELECT high_count FROM model_usage WHERE user_id = ? AND usage_date = ?",
            (user_id, usage_date),
        ).fetchone()
    return int(row["high_count"]) if row else 0


def increment_high_model_usage(user_id: str, usage_date: str) -> int:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO model_usage (user_id, usage_date, high_count) VALUES (?, ?, 1)
            ON CONFLICT(user_id, usage_date) DO UPDATE SET high_count = high_count + 1
            """,
            (user_id, usage_date),
        )
        row = conn.execute(
            "SELECT high_count FROM model_usage WHERE user_id = ? AND usage_date = ?",
            (user_id, usage_date),
        ).fetchone()
    return int(row["high_count"])


def get_life_share(user_id: str, life_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM life_shares
            WHERE user_id = ? AND life_id = ? AND revoked_at IS NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id, life_id),
        ).fetchone()
    return dict(row) if row else None


def create_life_share(token: str, user_id: str, life_id: str) -> dict[str, Any]:
    with connect() as conn:
        conn.execute(
            "UPDATE life_shares SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = ? AND life_id = ? AND revoked_at IS NULL",
            (user_id, life_id),
        )
        conn.execute(
            "INSERT INTO life_shares (token, life_id, user_id) VALUES (?, ?, ?)",
            (token, life_id, user_id),
        )
        row = conn.execute("SELECT * FROM life_shares WHERE token = ?", (token,)).fetchone()
    return dict(row)


def get_share_by_token(token: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM life_shares WHERE token = ? AND revoked_at IS NULL",
            (token,),
        ).fetchone()
    return dict(row) if row else None


def revoke_life_share(user_id: str, life_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE life_shares SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = ? AND life_id = ? AND revoked_at IS NULL",
            (user_id, life_id),
        )


def touch_life_share(token: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE life_shares SET last_accessed_at = CURRENT_TIMESTAMP WHERE token = ?", (token,))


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
