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
  email TEXT,
  is_admin INTEGER NOT NULL DEFAULT 0,
  beta_enabled INTEGER NOT NULL DEFAULT 0,
  is_banned INTEGER NOT NULL DEFAULT 0,
  is_active INTEGER NOT NULL DEFAULT 1,
  is_guest INTEGER NOT NULL DEFAULT 0,
  high_daily_limit INTEGER NOT NULL DEFAULT 20,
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
  archived_at TEXT,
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
CREATE TABLE IF NOT EXISTS model_configs (
  tier TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL DEFAULT 1,
  api_key TEXT,
  base_url TEXT,
  model TEXT,
  input_cost_per_million REAL NOT NULL DEFAULT 0,
  output_cost_per_million REAL NOT NULL DEFAULT 0,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS model_usage_events (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  tier TEXT NOT NULL,
  model TEXT NOT NULL,
  request_type TEXT NOT NULL,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  total_tokens INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS future_letters (
  id TEXT PRIMARY KEY,
  life_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  created_turn_id TEXT NOT NULL,
  created_year INTEGER NOT NULL,
  created_age INTEGER NOT NULL,
  deliver_year INTEGER NOT NULL,
  deliver_age INTEGER NOT NULL,
  title TEXT NOT NULL,
  teaser TEXT NOT NULL,
  sealed_body TEXT NOT NULL,
  is_delivered INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  delivered_at TEXT,
  UNIQUE(life_id, created_year, deliver_year),
  FOREIGN KEY(life_id) REFERENCES lives(id),
  FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS activation_tokens (
  token TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS captcha_challenges (
  id TEXT PRIMARY KEY,
  answer TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS site_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS rooms (
  id TEXT PRIMARY KEY,
  creator_id TEXT NOT NULL REFERENCES users(id),
  mode TEXT NOT NULL DEFAULT 'identical',
  status TEXT NOT NULL DEFAULT 'waiting',
  life_create_data TEXT,
  invite_token TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS room_members (
  room_id TEXT NOT NULL REFERENCES rooms(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  life_id TEXT REFERENCES lives(id),
  character_name TEXT,
  is_ready INTEGER NOT NULL DEFAULT 0,
  joined_at TEXT NOT NULL,
  PRIMARY KEY (room_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_room_members_room ON room_members(room_id);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        live_columns = {row["name"] for row in conn.execute("PRAGMA table_info(lives)").fetchall()}
        if "user_id" not in live_columns:
            conn.execute("ALTER TABLE lives ADD COLUMN user_id TEXT")
        if "archived_at" not in live_columns:
            conn.execute("ALTER TABLE lives ADD COLUMN archived_at TEXT")
        user_columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "is_admin" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        if "beta_enabled" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN beta_enabled INTEGER NOT NULL DEFAULT 0")
        if "is_banned" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0")
        if "high_daily_limit" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN high_daily_limit INTEGER NOT NULL DEFAULT 20")
        if "email" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "is_active" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
        if "is_guest" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN is_guest INTEGER NOT NULL DEFAULT 0")
        model_config_columns = {row["name"] for row in conn.execute("PRAGMA table_info(model_configs)").fetchall()}
        if "input_cost_per_million" not in model_config_columns:
            conn.execute("ALTER TABLE model_configs ADD COLUMN input_cost_per_million REAL NOT NULL DEFAULT 0")
        if "output_cost_per_million" not in model_config_columns:
            conn.execute("ALTER TABLE model_configs ADD COLUMN output_cost_per_million REAL NOT NULL DEFAULT 0")
        room_member_columns = {row["name"] for row in conn.execute("PRAGMA table_info(room_members)").fetchall()}
        if "life_create_override_json" not in room_member_columns:
            conn.execute("ALTER TABLE room_members ADD COLUMN life_create_override_json TEXT")
        event_columns = {row["name"] for row in conn.execute("PRAGMA table_info(model_usage_events)").fetchall()}
        if "life_id" not in event_columns:
            conn.execute("ALTER TABLE model_usage_events ADD COLUMN life_id TEXT")
        if "duration_ms" not in event_columns:
            conn.execute("ALTER TABLE model_usage_events ADD COLUMN duration_ms INTEGER")
        if "ttfb_ms" not in event_columns:
            conn.execute("ALTER TABLE model_usage_events ADD COLUMN ttfb_ms INTEGER")
        admin_count = conn.execute("SELECT COUNT(*) AS count FROM users WHERE is_admin = 1").fetchone()["count"]
        if admin_count == 0:
            first_user = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
            if first_user:
                conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (first_user["id"],))


def create_user(user: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO users (id, username, password_hash, email, is_active, is_guest) VALUES (?, ?, ?, ?, ?, ?)",
            (
                user["id"],
                user["username"],
                user["password_hash"],
                user.get("email"),
                1 if user.get("is_active", True) else 0,
                1 if user.get("is_guest", False) else 0,
            ),
        )


def get_user(user_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def get_user_by_username(username: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username,)).fetchone()
    return dict(row) if row else None


def get_user_by_email(email: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()
    return dict(row) if row else None


def set_user_active(user_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE users SET is_active = 1 WHERE id = ?", (user_id,))


def set_user_inactive(user_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE users SET is_active = 0 WHERE id = ?", (user_id,))


def set_user_email(user_id: str, email: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE users SET email = ? WHERE id = ?", (email, user_id))


def set_user_username(user_id: str, username: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE users SET username = ? WHERE id = ?", (username, user_id))


def count_user_lives(user_id: str) -> int:
    with connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM lives WHERE user_id = ? AND archived_at IS NULL", (user_id,)).fetchone()
    return int(row["cnt"]) if row else 0


def reassign_lives(from_user_id: str, to_user_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE lives SET user_id = ? WHERE user_id = ?", (to_user_id, from_user_id))
        conn.execute("UPDATE life_shares SET user_id = ? WHERE user_id = ?", (to_user_id, from_user_id))
        conn.execute("UPDATE future_letters SET user_id = ? WHERE user_id = ?", (to_user_id, from_user_id))


def delete_guest_user(user_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM model_preferences WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM model_usage WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM model_usage_events WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ? AND is_guest = 1", (user_id,))


def create_activation_token(token: str, user_id: str, expires_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO activation_tokens (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires_at),
        )


def get_activation_token(token: str, now: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM activation_tokens WHERE token = ? AND expires_at > ?",
            (token, now),
        ).fetchone()
    return dict(row) if row else None


def delete_activation_tokens_for_user(user_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM activation_tokens WHERE user_id = ?", (user_id,))


def create_captcha(captcha_id: str, answer: str, expires_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO captcha_challenges (id, answer, expires_at) VALUES (?, ?, ?)",
            (captcha_id, answer, expires_at),
        )


def verify_captcha(captcha_id: str, answer: str, now: str) -> bool:
    with connect() as conn:
        row = conn.execute(
            "SELECT answer FROM captcha_challenges WHERE id = ? AND expires_at > ?",
            (captcha_id, now),
        ).fetchone()
        conn.execute("DELETE FROM captcha_challenges WHERE id = ?", (captcha_id,))
        if not row:
            return False
        return row["answer"].lower() == answer.strip().lower()


def cleanup_expired_captchas(now: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM captcha_challenges WHERE expires_at <= ?", (now,))


def get_site_settings() -> dict[str, str]:
    with connect() as conn:
        rows = conn.execute("SELECT key, value FROM site_settings").fetchall()
    return {row["key"]: row["value"] for row in rows}


def set_site_settings(updates: dict[str, str]) -> dict[str, str]:
    with connect() as conn:
        for key, value in updates.items():
            conn.execute(
                """
                INSERT INTO site_settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                """,
                (key, value),
            )
        rows = conn.execute("SELECT key, value FROM site_settings").fetchall()
    return {row["key"]: row["value"] for row in rows}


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
        existing = conn.execute("SELECT user_id, archived_at FROM lives WHERE id = ?", (life["id"],)).fetchone()
        if existing:
            if user_id is None:
                user_id = existing["user_id"]
            conn.execute(
                "UPDATE lives SET user_id = ?, data = ?, archived_at = ? WHERE id = ?",
                (user_id, json.dumps(life, ensure_ascii=False), existing["archived_at"], life["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO lives (id, user_id, data) VALUES (?, ?, ?)",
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
            "SELECT id, data, created_at FROM lives WHERE user_id = ? AND archived_at IS NULL ORDER BY created_at DESC",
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


def list_admin_life_summaries(user_id: str | None = None, include_archived: bool = True) -> list[dict[str, Any]]:
    query = """
        SELECT lives.id, lives.user_id, lives.data, lives.archived_at, lives.created_at, users.username
        FROM lives
        LEFT JOIN users ON users.id = lives.user_id
    """
    filters = []
    values: list[Any] = []
    if user_id:
        filters.append("lives.user_id = ?")
        values.append(user_id)
    if not include_archived:
        filters.append("lives.archived_at IS NULL")
    if filters:
        query += f" WHERE {' AND '.join(filters)}"
    query += " ORDER BY lives.created_at DESC"
    with connect() as conn:
        rows = conn.execute(query, tuple(values)).fetchall()
    summaries = []
    for row in rows:
        life = json.loads(row["data"])
        profile = life["profile"]
        summaries.append(
            {
                "id": row["id"],
                "name": profile["name"],
                "user_id": row["user_id"],
                "username": row["username"],
                "birth_year": profile["birth_year"],
                "current_year": life["current_year"],
                "age": life["age"],
                "is_alive": life["is_alive"],
                "archived_at": row["archived_at"],
                "created_at": row["created_at"],
            }
        )
    return summaries


def admin_life_summary(life_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT lives.id, lives.user_id, lives.data, lives.archived_at, lives.created_at, users.username
            FROM lives
            LEFT JOIN users ON users.id = lives.user_id
            WHERE lives.id = ?
            """,
            (life_id,),
        ).fetchone()
    if not row:
        return None
    life = json.loads(row["data"])
    profile = life["profile"]
    return {
        "id": row["id"],
        "name": profile["name"],
        "user_id": row["user_id"],
        "username": row["username"],
        "birth_year": profile["birth_year"],
        "current_year": life["current_year"],
        "age": life["age"],
        "is_alive": life["is_alive"],
        "archived_at": row["archived_at"],
        "created_at": row["created_at"],
    }


def set_life_archived(life_id: str, archived: bool) -> bool:
    with connect() as conn:
        row = conn.execute("SELECT id FROM lives WHERE id = ?", (life_id,)).fetchone()
        if not row:
            return False
        if archived:
            conn.execute("UPDATE lives SET archived_at = CURRENT_TIMESTAMP WHERE id = ?", (life_id,))
        else:
            conn.execute("UPDATE lives SET archived_at = NULL WHERE id = ?", (life_id,))
    return True


def delete_report(life_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM reports WHERE life_id = ?", (life_id,))


def list_admin_users(usage_date: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT users.id, users.username, users.created_at, users.is_admin, users.beta_enabled, users.is_banned, users.is_guest, users.high_daily_limit, COALESCE(model_usage.high_count, 0) AS high_used_today, COUNT(lives.id) AS lives_count
            FROM users
            LEFT JOIN lives ON lives.user_id = users.id
            LEFT JOIN model_usage ON model_usage.user_id = users.id AND model_usage.usage_date = ?
            GROUP BY users.id, users.username, users.created_at, users.is_admin, users.beta_enabled, users.is_banned, users.is_guest, users.high_daily_limit, model_usage.high_count
            ORDER BY users.created_at DESC
            """,
            (usage_date,),
        ).fetchall()
    return [_coerce_admin_user(row) for row in rows]


def admin_create_user(user: dict[str, Any], usage_date: str) -> dict[str, Any] | None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO users (id, username, password_hash, is_admin, beta_enabled, is_banned, high_daily_limit)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                user["username"],
                user["password_hash"],
                1 if user.get("is_admin") else 0,
                1 if user.get("beta_enabled") else 0,
                1 if user.get("is_banned") else 0,
                int(user.get("high_daily_limit", 20)),
            ),
        )
        row = _admin_user_row(conn, user["id"], usage_date)
    return _coerce_admin_user(row)


def admin_update_user(user_id: str, updates: dict[str, Any], usage_date: str) -> dict[str, Any] | None:
    allowed = {"username", "password_hash", "is_admin", "beta_enabled", "is_banned", "high_daily_limit"}
    assignments = []
    values: list[Any] = []
    for key, value in updates.items():
        if key not in allowed:
            continue
        assignments.append(f"{key} = ?")
        if key in {"is_admin", "beta_enabled", "is_banned"}:
            values.append(1 if value else 0)
        else:
            values.append(value)
    with connect() as conn:
        if assignments:
            values.append(user_id)
            conn.execute(f"UPDATE users SET {', '.join(assignments)} WHERE id = ?", tuple(values))
            if updates.get("is_banned"):
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            if updates.get("beta_enabled") is False:
                conn.execute("UPDATE model_preferences SET tier = 'mid', updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND tier IN ('diffusion', 'ultra', 'router')", (user_id,))
        if "high_used_today" in updates:
            conn.execute(
                """
                INSERT INTO model_usage (user_id, usage_date, high_count) VALUES (?, ?, ?)
                ON CONFLICT(user_id, usage_date) DO UPDATE SET high_count = excluded.high_count
                """,
                (user_id, usage_date, updates["high_used_today"]),
            )
        row = _admin_user_row(conn, user_id, usage_date)
    return _coerce_admin_user(row)


def admin_delete_user(user_id: str) -> bool:
    with connect() as conn:
        row = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return False
        life_rows = conn.execute("SELECT id FROM lives WHERE user_id = ?", (user_id,)).fetchall()
        for life_row in life_rows:
            delete_life(life_row["id"], conn=conn)
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM activation_tokens WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM model_preferences WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM model_usage WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM model_usage_events WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM future_letters WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM life_shares WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return True


def admin_count_users(is_admin: bool | None = None) -> int:
    with connect() as conn:
        if is_admin is None:
            row = conn.execute("SELECT COUNT(*) AS count FROM users").fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) AS count FROM users WHERE is_admin = ?", (1 if is_admin else 0,)).fetchone()
    return int(row["count"])


def set_user_admin(user_id: str, is_admin: bool, usage_date: str) -> dict[str, Any] | None:
    return admin_update_user(user_id, {"is_admin": is_admin}, usage_date)


def set_user_beta(user_id: str, beta_enabled: bool, usage_date: str) -> dict[str, Any] | None:
    return admin_update_user(user_id, {"beta_enabled": beta_enabled}, usage_date)


def delete_life(life_id: str, conn: sqlite3.Connection | None = None) -> bool:
    if conn is not None:
        return _delete_life_impl(life_id, conn)
    with connect() as owned_conn:
        return _delete_life_impl(life_id, owned_conn)


def _delete_life_impl(life_id: str, conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT id FROM lives WHERE id = ?", (life_id,)).fetchone()
    if not row:
        return False
    conn.execute("DELETE FROM turns WHERE life_id = ?", (life_id,))
    conn.execute("DELETE FROM reports WHERE life_id = ?", (life_id,))
    conn.execute("DELETE FROM future_letters WHERE life_id = ?", (life_id,))
    conn.execute("DELETE FROM life_shares WHERE life_id = ?", (life_id,))
    conn.execute("UPDATE room_members SET life_id = NULL WHERE life_id = ?", (life_id,))
    conn.execute("DELETE FROM lives WHERE id = ?", (life_id,))
    return True


def _admin_user_row(conn: sqlite3.Connection, user_id: str, usage_date: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT users.id, users.username, users.created_at, users.is_admin, users.beta_enabled, users.is_banned, users.is_guest, users.high_daily_limit, COALESCE(model_usage.high_count, 0) AS high_used_today, COUNT(lives.id) AS lives_count
        FROM users
        LEFT JOIN lives ON lives.user_id = users.id
        LEFT JOIN model_usage ON model_usage.user_id = users.id AND model_usage.usage_date = ?
        WHERE users.id = ?
        GROUP BY users.id, users.username, users.created_at, users.is_admin, users.beta_enabled, users.is_banned, users.is_guest, users.high_daily_limit, model_usage.high_count
        """,
        (usage_date, user_id),
    ).fetchone()


def _coerce_admin_user(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if not row:
        return None
    user = dict(row)
    user["is_admin"] = bool(user["is_admin"])
    user["beta_enabled"] = bool(user["beta_enabled"])
    user["is_banned"] = bool(user["is_banned"])
    user["is_guest"] = bool(user.get("is_guest", 0))
    user["lives_count"] = int(user["lives_count"])
    user["high_daily_limit"] = int(user["high_daily_limit"])
    user["high_used_today"] = int(user["high_used_today"])
    return user


def list_model_configs(tiers: tuple[str, ...]) -> list[dict[str, Any]]:
    if not tiers:
        return []
    with connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM model_configs WHERE tier IN ({','.join('?' for _ in tiers)})",
            tiers,
        ).fetchall()
    by_tier = {row["tier"]: dict(row) for row in rows}
    return [_coerce_model_config(by_tier.get(tier), tier) for tier in tiers]


def get_model_config_override(tier: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM model_configs WHERE tier = ?", (tier,)).fetchone()
    if not row:
        return None
    return _coerce_model_config(row, tier)


def upsert_model_config(tier: str, updates: dict[str, Any]) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM model_configs WHERE tier = ?", (tier,)).fetchone()
        current = _coerce_model_config(row, tier) if row else {
            "tier": tier,
            "enabled": True,
            "api_key": None,
            "base_url": None,
            "model": None,
            "input_cost_per_million": 0,
            "output_cost_per_million": 0,
        }
        merged = current | {key: value for key, value in updates.items() if key != "api_key" or value is not None}
        conn.execute(
            """
            INSERT INTO model_configs (tier, enabled, api_key, base_url, model, input_cost_per_million, output_cost_per_million, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(tier) DO UPDATE SET
              enabled = excluded.enabled,
              api_key = excluded.api_key,
              base_url = excluded.base_url,
              model = excluded.model,
              input_cost_per_million = excluded.input_cost_per_million,
              output_cost_per_million = excluded.output_cost_per_million,
              updated_at = CURRENT_TIMESTAMP
            """,
            (
                tier,
                1 if merged.get("enabled") else 0,
                merged.get("api_key"),
                merged.get("base_url"),
                merged.get("model"),
                float(merged.get("input_cost_per_million") or 0),
                float(merged.get("output_cost_per_million") or 0),
            ),
        )
        result_row = conn.execute("SELECT * FROM model_configs WHERE tier = ?", (tier,)).fetchone()
    return _coerce_model_config(result_row, tier)


def _coerce_model_config(row: sqlite3.Row | dict[str, Any] | None, tier: str) -> dict[str, Any]:
    if not row:
        return {"tier": tier, "enabled": True, "api_key": None, "base_url": None, "model": None, "input_cost_per_million": 0, "output_cost_per_million": 0, "updated_at": None}
    config = dict(row)
    config["tier"] = tier
    config["enabled"] = bool(config.get("enabled"))
    config["input_cost_per_million"] = float(config.get("input_cost_per_million") or 0)
    config["output_cost_per_million"] = float(config.get("output_cost_per_million") or 0)
    return config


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


def record_model_usage_event(event: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO model_usage_events (
              id, user_id, tier, model, request_type, input_tokens, output_tokens, total_tokens,
              life_id, duration_ms, ttfb_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["id"],
                event["user_id"],
                event["tier"],
                event["model"],
                event["request_type"],
                int(event.get("input_tokens") or 0),
                int(event.get("output_tokens") or 0),
                int(event.get("total_tokens") or 0),
                event.get("life_id"),
                event.get("duration_ms"),
                event.get("ttfb_ms"),
            ),
        )


def get_model_usage_summary() -> dict[str, Any]:
    with connect() as conn:
        totals = conn.execute(
            """
            SELECT
              COALESCE(SUM(input_tokens), 0) AS input_tokens,
              COALESCE(SUM(output_tokens), 0) AS output_tokens,
              COALESCE(SUM(total_tokens), 0) AS total_tokens,
              COALESCE(SUM(input_tokens * COALESCE(model_configs.input_cost_per_million, 0) / 1000000.0 + output_tokens * COALESCE(model_configs.output_cost_per_million, 0) / 1000000.0), 0) AS cost
            FROM model_usage_events
            LEFT JOIN model_configs ON model_configs.tier = model_usage_events.tier
            """
        ).fetchone()
        by_model = conn.execute(
            """
            SELECT
              model_usage_events.tier,
              model_usage_events.model,
              COUNT(*) AS requests,
              SUM(input_tokens) AS input_tokens,
              SUM(output_tokens) AS output_tokens,
              SUM(total_tokens) AS total_tokens,
              SUM(input_tokens * COALESCE(model_configs.input_cost_per_million, 0) / 1000000.0 + output_tokens * COALESCE(model_configs.output_cost_per_million, 0) / 1000000.0) AS cost
            FROM model_usage_events
            LEFT JOIN model_configs ON model_configs.tier = model_usage_events.tier
            GROUP BY model_usage_events.tier, model_usage_events.model
            ORDER BY total_tokens DESC, requests DESC
            """
        ).fetchall()
        by_user = conn.execute(
            """
            SELECT
              model_usage_events.user_id,
              users.username,
              COUNT(*) AS requests,
              SUM(input_tokens) AS input_tokens,
              SUM(output_tokens) AS output_tokens,
              SUM(total_tokens) AS total_tokens,
              SUM(input_tokens * COALESCE(model_configs.input_cost_per_million, 0) / 1000000.0 + output_tokens * COALESCE(model_configs.output_cost_per_million, 0) / 1000000.0) AS cost
            FROM model_usage_events
            LEFT JOIN users ON users.id = model_usage_events.user_id
            LEFT JOIN model_configs ON model_configs.tier = model_usage_events.tier
            GROUP BY model_usage_events.user_id, users.username
            ORDER BY total_tokens DESC, requests DESC
            """
        ).fetchall()
    return {
        "total": _coerce_usage_row(totals),
        "by_model": [_coerce_usage_row(row) for row in by_model],
        "by_user": [_coerce_usage_row(row) for row in by_user],
    }


def _coerce_usage_row(row: sqlite3.Row | None) -> dict[str, Any]:
    data = dict(row) if row else {}
    for key in ("requests", "input_tokens", "output_tokens", "total_tokens"):
        data[key] = int(data.get(key) or 0)
    data["cost"] = float(data.get("cost") or 0)
    return data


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


def increment_high_model_usage_if_under(user_id: str, usage_date: str, limit: int) -> tuple[int, bool]:
    with connect() as conn:
        row = conn.execute(
            "SELECT high_count FROM model_usage WHERE user_id = ? AND usage_date = ?",
            (user_id, usage_date),
        ).fetchone()
        current = int(row["high_count"]) if row else 0
        if current >= limit:
            return current, False
        conn.execute(
            """
            INSERT INTO model_usage (user_id, usage_date, high_count) VALUES (?, ?, 1)
            ON CONFLICT(user_id, usage_date) DO UPDATE SET high_count = high_count + 1
            """,
            (user_id, usage_date),
        )
        new_row = conn.execute(
            "SELECT high_count FROM model_usage WHERE user_id = ? AND usage_date = ?",
            (user_id, usage_date),
        ).fetchone()
    return int(new_row["high_count"]), True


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


def create_future_letter(letter: dict[str, Any], user_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO future_letters (
              id, life_id, user_id, created_turn_id, created_year, created_age,
              deliver_year, deliver_age, title, teaser, sealed_body
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                letter["id"],
                letter["life_id"],
                user_id,
                letter["created_turn_id"],
                letter["created_year"],
                letter["created_age"],
                letter["deliver_year"],
                letter["deliver_age"],
                letter["title"],
                letter["teaser"],
                letter["sealed_body"],
            ),
        )
        row = conn.execute("SELECT * FROM future_letters WHERE id = ?", (letter["id"],)).fetchone()
    return _future_letter_row(row) if row else None


def find_future_letter(life_id: str, created_year: int, deliver_year: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM future_letters WHERE life_id = ? AND created_year = ? AND deliver_year = ?",
            (life_id, created_year, deliver_year),
        ).fetchone()
    return _future_letter_row(row) if row else None


def list_due_letters(life_id: str, current_year: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM future_letters
            WHERE life_id = ? AND deliver_year <= ? AND is_delivered = 0
            ORDER BY deliver_year ASC, created_year ASC
            """,
            (life_id, current_year),
        ).fetchall()
    return [_future_letter_row(row) for row in rows]


def mark_letters_delivered(letter_ids: list[str]) -> None:
    if not letter_ids:
        return
    placeholders = ",".join("?" for _ in letter_ids)
    with connect() as conn:
        conn.execute(
            f"UPDATE future_letters SET is_delivered = 1, delivered_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
            tuple(letter_ids),
        )


def _future_letter_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["is_delivered"] = bool(data["is_delivered"])
    return data


# ── Rooms ──────────────────────────────────────────────────────────────────


def create_room(
    room_id: str,
    creator_id: str,
    mode: str,
    life_create_data_json: str | None,
    invite_token: str,
    created_at: str,
) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO rooms (id, creator_id, mode, status, life_create_data, invite_token, created_at) VALUES (?, ?, ?, 'waiting', ?, ?, ?)",
            (room_id, creator_id, mode, life_create_data_json, invite_token, created_at),
        )
        conn.execute(
            "INSERT INTO room_members (room_id, user_id, is_ready, joined_at) VALUES (?, ?, 0, ?)",
            (room_id, creator_id, created_at),
        )


def get_room(room_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    return dict(row) if row else None


def get_room_by_invite(invite_token: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM rooms WHERE invite_token = ?", (invite_token,)).fetchone()
    return dict(row) if row else None


def get_room_members(room_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT rm.room_id, rm.user_id, u.username, rm.life_id, rm.character_name,
                   rm.is_ready, rm.joined_at, rm.life_create_override_json
            FROM room_members rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.room_id = ?
            ORDER BY rm.joined_at ASC
            """,
            (room_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_room_member(room_id: str, user_id: str, joined_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO room_members (room_id, user_id, is_ready, joined_at) VALUES (?, ?, 0, ?)",
            (room_id, user_id, joined_at),
        )


def set_room_member_ready(
    room_id: str, user_id: str, life_id: str | None, character_name: str | None, life_create_override_json: str | None = None
) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE room_members SET is_ready = 1, life_id = ?, character_name = ?, life_create_override_json = ? WHERE room_id = ? AND user_id = ?",
            (life_id, character_name, life_create_override_json, room_id, user_id),
        )


def set_room_status(room_id: str, status: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE rooms SET status = ? WHERE id = ?", (status, room_id))


def set_room_member_life(room_id: str, user_id: str, life_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE room_members SET life_id = ? WHERE room_id = ? AND user_id = ?",
            (life_id, room_id, user_id),
        )


def remove_room_member(room_id: str, user_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "DELETE FROM room_members WHERE room_id = ? AND user_id = ?",
            (room_id, user_id),
        )


def reset_room_member_ready(room_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE room_members SET is_ready = 0 WHERE room_id = ?", (room_id,))


def get_user_active_room(user_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT r.* FROM rooms r
            JOIN room_members rm ON rm.room_id = r.id
            WHERE rm.user_id = ? AND r.status != 'finished'
            ORDER BY r.created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    return dict(row) if row else None


def list_request_logs(
    page: int = 1,
    page_size: int = 20,
    user_id: str | None = None,
    life_id: str | None = None,
    model: str | None = None,
    request_type: str | None = None,
) -> dict[str, Any]:
    filters = []
    params: list[Any] = []
    if user_id:
        filters.append("e.user_id = ?")
        params.append(user_id)
    if life_id:
        filters.append("e.life_id = ?")
        params.append(life_id)
    if model:
        filters.append("e.model LIKE ?")
        params.append(f"%{model}%")
    if request_type:
        filters.append("e.request_type = ?")
        params.append(request_type)
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    with connect() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM model_usage_events e {where}", params
        ).fetchone()["cnt"]
        offset = (page - 1) * page_size
        rows = conn.execute(
            f"""
            SELECT e.id, e.user_id, u.username, e.life_id, e.tier, e.model,
                   e.request_type, e.input_tokens, e.output_tokens, e.total_tokens,
                   e.duration_ms, e.ttfb_ms, e.created_at,
                   mc.input_cost_per_million, mc.output_cost_per_million
            FROM model_usage_events e
            LEFT JOIN users u ON u.id = e.user_id
            LEFT JOIN model_configs mc ON mc.tier = e.tier
            {where}
            ORDER BY e.created_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()
    items = []
    for row in rows:
        r = dict(row)
        inp_cost = float(r.get("input_cost_per_million") or 0)
        out_cost = float(r.get("output_cost_per_million") or 0)
        cost = r["input_tokens"] * inp_cost / 1_000_000 + r["output_tokens"] * out_cost / 1_000_000
        items.append({
            "id": r["id"],
            "created_at": r["created_at"],
            "user_id": r["user_id"],
            "username": r["username"],
            "life_id": r["life_id"],
            "tier": r["tier"],
            "model": r["model"],
            "request_type": r["request_type"],
            "input_tokens": r["input_tokens"],
            "output_tokens": r["output_tokens"],
            "total_tokens": r["total_tokens"],
            "duration_ms": r["duration_ms"],
            "ttfb_ms": r["ttfb_ms"],
            "cost": round(cost, 6),
        })
    return {"total": total, "page": page, "page_size": page_size, "items": items}
