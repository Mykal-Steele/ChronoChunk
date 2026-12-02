"""
The bot's one database: a SQLite file next to the other state that has to survive a
restart. SQLite runs inside the bot, so there is no server to run or pay for.
"""
import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator, List, Optional

import sqlite_vec

from config.config import Config

logger = logging.getLogger(__name__)

DATABASE_FILE = "chronochunk.db"

# Each entry takes the schema one version further. Add new entries at the end and never
# edit one that has shipped: a database remembers how many of them it has run.
MIGRATIONS = [
    """
    CREATE TABLE users (
        user_id          TEXT PRIMARY KEY,
        username         TEXT,
        created_at       TEXT NOT NULL,
        last_interaction TEXT NOT NULL
    );
    CREATE TABLE facts (
        id             INTEGER PRIMARY KEY,
        user_id        TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        content        TEXT NOT NULL,
        extracted_from TEXT,
        created_at     TEXT NOT NULL
    );
    CREATE INDEX facts_by_user ON facts(user_id);
    CREATE TABLE topics (
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        topic   TEXT NOT NULL,
        PRIMARY KEY (user_id, topic)
    );
    CREATE TABLE conversations (
        id           INTEGER PRIMARY KEY,
        user_id      TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        user_message TEXT NOT NULL,
        bot_response TEXT NOT NULL,
        created_at   TEXT NOT NULL
    );
    CREATE INDEX conversations_by_user ON conversations(user_id, id);
    CREATE TABLE channel_settings (
        channel_id        TEXT PRIMARY KEY,
        read_recent_posts INTEGER NOT NULL DEFAULT 1
    );
    -- One row per day, user, feature and model, added to on every model call.
    -- user_id and feature are '' for calls made before those were recorded.
    CREATE TABLE usage_daily (
        day           TEXT NOT NULL,
        user_id       TEXT NOT NULL DEFAULT '',
        feature       TEXT NOT NULL DEFAULT '',
        model         TEXT NOT NULL DEFAULT '',
        requests      INTEGER NOT NULL DEFAULT 0,
        input_tokens  INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        cost          REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (day, user_id, feature, model)
    );
    CREATE INDEX usage_by_user ON usage_daily(user_id, day);
    CREATE TABLE rate_events (
        user_id TEXT NOT NULL,
        action  TEXT NOT NULL,
        at      REAL NOT NULL
    );
    CREATE INDEX rate_events_lookup ON rate_events(user_id, action, at);
    CREATE TABLE meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    -- What the pages of a PDF show, keyed by the file's hash and the reading mode.
    -- No filename and no user is stored with it.
    CREATE TABLE page_notes (
        sha256       TEXT NOT NULL,
        mode         TEXT NOT NULL,
        notes        TEXT NOT NULL,
        created_at   REAL NOT NULL,
        last_used_at REAL NOT NULL,
        PRIMARY KEY (sha256, mode)
    );
    CREATE INDEX page_notes_by_use ON page_notes(last_used_at);
    """,
    """
    -- What each custom emoji shows, written once from its picture
    CREATE TABLE emoji_notes (
        emoji_id   TEXT PRIMARY KEY,
        name       TEXT NOT NULL,
        note       TEXT NOT NULL,
        created_at REAL NOT NULL
    );
    """,
    """
    -- Whether the bot may answer a message nobody addressed to it in this channel
    ALTER TABLE channel_settings ADD COLUMN join_in INTEGER NOT NULL DEFAULT 1;
    """,
    """
    -- What people taught the bot, shared by every server it is in (memory plan, layer 1)
    CREATE TABLE memories (
        id           INTEGER PRIMARY KEY,
        content      TEXT NOT NULL,
        about        TEXT NOT NULL DEFAULT '',
        kind         TEXT NOT NULL,          -- 'self': about the person who said it. 'claim': anything else
        source_id    TEXT NOT NULL,
        source_name  TEXT NOT NULL,
        guild_id     TEXT NOT NULL DEFAULT '',
        guild_name   TEXT NOT NULL DEFAULT '',
        channel_id   TEXT NOT NULL DEFAULT '',
        channel_name TEXT NOT NULL DEFAULT '',
        created_at   TEXT NOT NULL,
        replaced_by  INTEGER,                -- the memory that corrected this one
        confirmed_by TEXT NOT NULL DEFAULT '[]'  -- JSON list of [user id, name] who said the same
    );
    CREATE INDEX memories_live ON memories(replaced_by);
    CREATE INDEX memories_source ON memories(source_id);
    """,
    """
    -- The meaning of each memory, so recall can find it without shared words (memory plan, layer 2).
    -- The model is kept with it because vectors from two models cannot be compared.
    ALTER TABLE memories ADD COLUMN embedding BLOB;
    ALTER TABLE memories ADD COLUMN embedding_model TEXT;
    """,
    """
    -- Memory plan, layer 3. Every message said in a server channel, kept CHANNEL_LOG_KEEP_DAYS
    CREATE TABLE channel_messages (
        message_id   TEXT PRIMARY KEY,
        guild_id     TEXT NOT NULL,
        guild_name   TEXT NOT NULL DEFAULT '',
        channel_id   TEXT NOT NULL,
        channel_name TEXT NOT NULL DEFAULT '',
        author_id    TEXT NOT NULL,
        author_name  TEXT NOT NULL,
        content      TEXT NOT NULL,
        created_at   TEXT NOT NULL,          -- UTC
        day          TEXT NOT NULL,          -- the Bangkok day it was sent, YYYY-MM-DD
        is_bot       INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX channel_messages_day ON channel_messages(channel_id, day);
    CREATE INDEX channel_messages_author ON channel_messages(author_id);
    -- A summary of one channel's day, written at night
    CREATE TABLE episodes (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id        TEXT NOT NULL,
        guild_name      TEXT NOT NULL DEFAULT '',
        channel_id      TEXT NOT NULL,
        channel_name    TEXT NOT NULL DEFAULT '',
        day             TEXT NOT NULL,
        summary         TEXT NOT NULL,
        people          TEXT NOT NULL DEFAULT '[]',  -- JSON list of the user ids who spoke that day
        created_at      TEXT NOT NULL,
        embedding       BLOB,
        embedding_model TEXT,
        UNIQUE (channel_id, day)
    );
    CREATE INDEX episodes_guild ON episodes(guild_id);
    -- Pairs of memories the night already judged, so it does not ask about them again
    CREATE TABLE memory_pairs_checked (
        first  INTEGER NOT NULL,
        second INTEGER NOT NULL,
        PRIMARY KEY (first, second)
    );
    -- When recall last showed a memory. A memory nobody uses fades in the ranking
    ALTER TABLE memories ADD COLUMN last_used_at TEXT;
    """,
    """
    -- Memory plan, layer 4. How people want the bot to act, for one person or a whole server
    CREATE TABLE lessons (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        scope       TEXT NOT NULL,           -- 'person': how to act with target_id. 'server': in guild target_id
        target_id   TEXT NOT NULL,
        lesson      TEXT NOT NULL,
        source_id   TEXT NOT NULL,           -- who asked for it
        source_name TEXT NOT NULL,
        guild_id    TEXT NOT NULL DEFAULT '',
        guild_name  TEXT NOT NULL DEFAULT '',
        created_at  TEXT NOT NULL
    );
    CREATE INDEX lessons_target ON lessons(scope, target_id);
    -- Reactions on the bot's own messages, such as "👎 Mint", for the night to learn from
    ALTER TABLE channel_messages ADD COLUMN feedback TEXT NOT NULL DEFAULT '';
    """,
    """
    -- A note only the person who saved it gets back. The bot asks public or private when it saves one
    ALTER TABLE memories ADD COLUMN private INTEGER NOT NULL DEFAULT 0;
    -- The user id of who a memory is about, when that is known for sure, so /memory can let them delete it
    ALTER TABLE memories ADD COLUMN about_id TEXT NOT NULL DEFAULT '';
    """,
    """
    -- Each person's Uniloom sign-in (docs/uniloom-plan.md). secrets holds the access and refresh
    -- tokens, encrypted with state/uniloom.key. The rest is what refreshing and revoking need
    CREATE TABLE uniloom_accounts (
        user_id             TEXT PRIMARY KEY,
        subject             TEXT NOT NULL,
        name                TEXT NOT NULL DEFAULT '',
        issuer              TEXT NOT NULL,
        client_id           TEXT NOT NULL,
        token_endpoint      TEXT NOT NULL,
        revocation_endpoint TEXT NOT NULL DEFAULT '',
        resource            TEXT NOT NULL,
        secrets             TEXT NOT NULL,
        scope               TEXT NOT NULL DEFAULT '',
        expires_at          TEXT NOT NULL,
        connected_at        TEXT NOT NULL,
        used_at             TEXT NOT NULL
    );
    """,
    """
    -- The message a channel message answered, so the night can tell who was talking to the bot
    ALTER TABLE channel_messages ADD COLUMN reply_to TEXT NOT NULL DEFAULT '';
    -- Whether the night finished the lessons of a written-down day. Days from before count as done
    ALTER TABLE episodes ADD COLUMN lessons_done INTEGER NOT NULL DEFAULT 1;
    """,
]


class Database:
    """
    One SQLite connection shared by the whole bot. Calls are short and run under a
    lock, so they are safe from the event loop and from worker threads alike.
    """

    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._lock = threading.RLock()
        # isolation_level=None leaves transactions to us, see transaction()
        self._connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        # Readers do not block the writer, and a crash cannot leave a half-written file
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=NORMAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        # vec_distance_cosine, for recall by meaning
        self._connection.enable_load_extension(True)
        sqlite_vec.load(self._connection)
        self._connection.enable_load_extension(False)
        self._migrate()

    def _migrate(self) -> None:
        version = self._connection.execute("PRAGMA user_version").fetchone()[0]
        for number in range(version, len(MIGRATIONS)):
            with self.transaction() as connection:
                for statement in _statements(MIGRATIONS[number]):
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {number + 1}")
            logger.info(f"Database at {self.path} moved to schema version {number + 1}")

    def query(self, sql: str, parameters: tuple = ()) -> List[sqlite3.Row]:
        """Run one statement and return its rows."""
        with self._lock:
            return self._connection.execute(sql, parameters).fetchall()

    def execute(self, sql: str, parameters: tuple = ()) -> int:
        """Run one statement that changes data. Returns the number of rows it changed."""
        with self._lock:
            return self._connection.execute(sql, parameters).rowcount

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Several statements that happen together or not at all."""
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")

    def get_meta(self, key: str) -> Optional[str]:
        rows = self.query("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        self.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (key, value))

    def backup(self, path: str) -> None:
        """Write a complete copy of the database to path. Safe while the bot is using it."""
        target = sqlite3.connect(path)
        try:
            with self._lock:
                self._connection.backup(target)
        finally:
            target.close()

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def _statements(script: str) -> List[str]:
    """Split a migration into its statements. Comments are dropped first, so a ';' in one cannot split it."""
    lines = [line.split("--")[0] for line in script.splitlines()]
    return [statement.strip() for statement in "\n".join(lines).split(";") if statement.strip()]


_shared: Optional[Database] = None


def get_database() -> Database:
    """The database the whole bot shares. Opened, and filled from the old JSON files, on first use."""
    global _shared
    if _shared is None:
        _shared = Database(os.path.join(Config.STATE_DIR, DATABASE_FILE))
        from src.legacy_import import import_legacy_data
        import_legacy_data(_shared)
    return _shared


def set_database(database: Optional[Database]) -> None:
    """Swap the shared database, for tests. None makes the next get_database() open the real one."""
    global _shared
    _shared = database
