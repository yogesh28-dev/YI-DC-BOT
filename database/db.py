"""Asynchronous SQLite persistence layer for YOGESHH INDUSTRIES bot."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiosqlite


def _utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_warnings_guild_user
    ON warnings (guild_id, user_id, active);

CREATE TABLE IF NOT EXISTS moderation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    target_user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    reason TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mod_logs_guild_target
    ON moderation_logs (guild_id, target_user_id);

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, key)
);

CREATE TABLE IF NOT EXISTS exemptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    scope TEXT NOT NULL,
    created_by INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (guild_id, target_type, target_id, scope)
);

CREATE TABLE IF NOT EXISTS prohibited_words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    word TEXT NOT NULL,
    added_by INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (guild_id, word)
);
"""


class DatabaseManager:
    """Manages SQLite connections, schema initialization, and persistence queries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._conn: Optional[aiosqlite.Connection] = None

    @property
    def is_connected(self) -> bool:
        """Return True if an active database connection is open."""
        return self._conn is not None

    def _require_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("DatabaseManager is not initialized. Call initialize() first.")
        return self._conn

    async def initialize(self) -> None:
        """Create parent directories, open SQLite connection, and ensure schema exists."""
        if self._conn is not None:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self.db_path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")
        await conn.executescript(SCHEMA_SQL)
        await conn.commit()
        self._conn = conn

    async def close(self) -> None:
        """Close the database connection safely."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def health_check(self) -> bool:
        """Verify the database responds to a simple query."""
        conn = self._require_conn()
        async with conn.execute("SELECT 1;") as cursor:
            row = await cursor.fetchone()
        return row is not None and row[0] == 1

    async def list_tables(self) -> List[str]:
        """Return the names of user tables present in the database."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ) as cursor:
            rows = await cursor.fetchall()
        return [str(row["name"]) for row in rows]

    # --- Warnings ---

    async def add_warning(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int,
        reason: str,
    ) -> int:
        """Insert a warning record and return its primary key ID."""
        conn = self._require_conn()
        created_at = _utc_now_iso()
        cursor = await conn.execute(
            """
            INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at, active)
            VALUES (?, ?, ?, ?, ?, 1);
            """,
            (guild_id, user_id, moderator_id, reason, created_at),
        )
        await conn.commit()
        return int(cursor.lastrowid)

    async def get_warnings(
        self,
        guild_id: int,
        user_id: int,
        active_only: bool = True,
    ) -> List[Dict[str, Any]]:
        """Retrieve warnings for a user in a guild ordered newest-first."""
        conn = self._require_conn()
        query = """
            SELECT id, guild_id, user_id, moderator_id, reason, created_at, active
            FROM warnings
            WHERE guild_id = ? AND user_id = ?
        """
        params: List[Any] = [guild_id, user_id]
        if active_only:
            query += " AND active = 1"
        query += " ORDER BY id DESC;"

        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def count_active_warnings(self, guild_id: int, user_id: int) -> int:
        """Count active warnings for a member."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT COUNT(*) AS cnt FROM warnings WHERE guild_id = ? AND user_id = ? AND active = 1;",
            (guild_id, user_id),
        ) as cursor:
            row = await cursor.fetchone()
        return int(row["cnt"]) if row is not None else 0

    async def clear_warnings(self, guild_id: int, user_id: int) -> int:
        """Deactivate all active warnings for a member and return count updated."""
        conn = self._require_conn()
        cursor = await conn.execute(
            "UPDATE warnings SET active = 0 WHERE guild_id = ? AND user_id = ? AND active = 1;",
            (guild_id, user_id),
        )
        await conn.commit()
        return int(cursor.rowcount)

    # --- Moderation Audit Records ---

    async def record_mod_action(
        self,
        guild_id: int,
        target_user_id: int,
        moderator_id: int,
        action: str,
        reason: str,
        details: Optional[str] = None,
    ) -> int:
        """Persist a moderation action record and return its ID."""
        conn = self._require_conn()
        created_at = _utc_now_iso()
        cursor = await conn.execute(
            """
            INSERT INTO moderation_logs (guild_id, target_user_id, moderator_id, action, reason, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (guild_id, target_user_id, moderator_id, action, reason, details, created_at),
        )
        await conn.commit()
        return int(cursor.lastrowid)

    async def get_recent_mod_actions(
        self,
        guild_id: int,
        target_user_id: Optional[int] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        """Fetch recent moderation actions for a guild or specific member."""
        conn = self._require_conn()
        if target_user_id is not None:
            query = """
                SELECT id, guild_id, target_user_id, moderator_id, action, reason, details, created_at
                FROM moderation_logs
                WHERE guild_id = ? AND target_user_id = ?
                ORDER BY id DESC LIMIT ?;
            """
            params: tuple[Any, ...] = (guild_id, target_user_id, limit)
        else:
            query = """
                SELECT id, guild_id, target_user_id, moderator_id, action, reason, details, created_at
                FROM moderation_logs
                WHERE guild_id = ?
                ORDER BY id DESC LIMIT ?;
            """
            params = (guild_id, limit)

        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    # --- Guild Settings ---

    async def set_setting(self, guild_id: int, key: str, value: str) -> None:
        """Upsert a persistent guild configuration key/value pair."""
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO guild_settings (guild_id, key, value, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at;
            """,
            (guild_id, key, value, _utc_now_iso()),
        )
        await conn.commit()

    async def get_setting(self, guild_id: int, key: str, default: Optional[str] = None) -> Optional[str]:
        """Fetch a persistent guild setting or return default."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND key = ?;",
            (guild_id, key),
        ) as cursor:
            row = await cursor.fetchone()
        return str(row["value"]) if row is not None else default

    # --- Moderation Exemptions & Prohibited Words ---

    async def add_exemption(
        self,
        guild_id: int,
        target_type: str,
        target_id: int,
        scope: str,
        created_by: int,
    ) -> None:
        """Register a moderation exemption (e.g., channel/role/user for antilink/filter)."""
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT OR IGNORE INTO exemptions (guild_id, target_type, target_id, scope, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (guild_id, target_type, target_id, scope, created_by, _utc_now_iso()),
        )
        await conn.commit()

    async def remove_exemption(
        self,
        guild_id: int,
        target_type: str,
        target_id: int,
        scope: str,
    ) -> int:
        """Remove a moderation exemption and return rows deleted."""
        conn = self._require_conn()
        cursor = await conn.execute(
            """
            DELETE FROM exemptions
            WHERE guild_id = ? AND target_type = ? AND target_id = ? AND scope = ?;
            """,
            (guild_id, target_type, target_id, scope),
        )
        await conn.commit()
        return int(cursor.rowcount)

    async def list_exemptions(self, guild_id: int, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        """List moderation exemptions for a guild."""
        conn = self._require_conn()
        if scope is not None:
            query = "SELECT * FROM exemptions WHERE guild_id = ? AND scope = ? ORDER BY id ASC;"
            params: tuple[Any, ...] = (guild_id, scope)
        else:
            query = "SELECT * FROM exemptions WHERE guild_id = ? ORDER BY id ASC;"
            params = (guild_id,)
        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def is_exempt(
        self,
        guild_id: int,
        scope: str,
        *,
        channel_id: Optional[int] = None,
        user_id: Optional[int] = None,
        role_ids: Optional[List[int]] = None,
    ) -> bool:
        """Check whether a channel, user, or any role is exempted for the given scope."""
        exemptions = await self.list_exemptions(guild_id, scope=scope)
        role_set = set(role_ids or [])
        for row in exemptions:
            t_type = row["target_type"]
            t_id = int(row["target_id"])
            if t_type == "channel" and channel_id is not None and t_id == channel_id:
                return True
            if t_type == "user" and user_id is not None and t_id == user_id:
                return True
            if t_type == "role" and t_id in role_set:
                return True
        return False

    async def add_prohibited_word(self, guild_id: int, word: str, added_by: int) -> bool:
        """Add a normalized prohibited word for content filtering. Returns True if newly added."""
        normalized = word.strip().lower()
        if not normalized:
            return False
        conn = self._require_conn()
        cursor = await conn.execute(
            """
            INSERT OR IGNORE INTO prohibited_words (guild_id, word, added_by, created_at)
            VALUES (?, ?, ?, ?);
            """,
            (guild_id, normalized, added_by, _utc_now_iso()),
        )
        await conn.commit()
        return int(cursor.rowcount) > 0

    async def remove_prohibited_word(self, guild_id: int, word: str) -> int:
        """Remove a prohibited word and return number of rows removed."""
        normalized = word.strip().lower()
        conn = self._require_conn()
        cursor = await conn.execute(
            "DELETE FROM prohibited_words WHERE guild_id = ? AND word = ?;",
            (guild_id, normalized),
        )
        await conn.commit()
        return int(cursor.rowcount)

    async def list_prohibited_words(self, guild_id: int) -> List[str]:
        """Return sorted list of configured prohibited words for a guild."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT word FROM prohibited_words WHERE guild_id = ? ORDER BY word ASC;",
            (guild_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [str(row["word"]) for row in rows]

