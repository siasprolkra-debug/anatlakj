import sqlite3
from contextlib import contextmanager
from pathlib import Path


DB_PATH = Path("bot.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS subscribers (
                chat_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                text TEXT NOT NULL,
                delay_seconds REAL NOT NULL DEFAULT 1.0,
                limit_per_run INTEGER NOT NULL DEFAULT 100,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                preset_id INTEGER,
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                finished_at TIMESTAMP,
                sent_count INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'running',
                FOREIGN KEY (preset_id) REFERENCES presets(id)
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                api_id TEXT,
                api_hash TEXT,
                phone TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )


def upsert_subscriber(chat_id: int, username: str | None, first_name: str | None) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO subscribers (chat_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
              username=excluded.username,
              first_name=excluded.first_name
            """,
            (chat_id, username, first_name),
        )


def get_subscribers(limit: int | None = None) -> list[sqlite3.Row]:
    with get_conn() as conn:
        if limit is None:
            rows = conn.execute("SELECT * FROM subscribers ORDER BY created_at").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM subscribers ORDER BY created_at LIMIT ?", (limit,)
            ).fetchall()
    return rows


def add_preset(name: str, text: str, delay_seconds: float, limit_per_run: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO presets (name, text, delay_seconds, limit_per_run) VALUES (?, ?, ?, ?)",
            (name, text, delay_seconds, limit_per_run),
        )


def list_presets() -> list[sqlite3.Row]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM presets ORDER BY id DESC").fetchall()
    return rows


def get_preset(preset_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM presets WHERE id = ?", (preset_id,)).fetchone()
    return row


def delete_preset(preset_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM presets WHERE id = ?", (preset_id,))


def create_stat(preset_id: int) -> int:
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO stats (preset_id) VALUES (?)", (preset_id,))
        return cur.lastrowid


def finish_stat(stat_id: int, sent_count: int, error_count: int, status: str) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE stats
            SET finished_at=CURRENT_TIMESTAMP,
                sent_count=?,
                error_count=?,
                status=?
            WHERE id=?
            """,
            (sent_count, error_count, status, stat_id),
        )


def get_last_stats(limit: int = 5) -> list[sqlite3.Row]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM stats ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return rows


def add_account(title: str, api_id: str, api_hash: str, phone: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO accounts (title, api_id, api_hash, phone) VALUES (?, ?, ?, ?)",
            (title, api_id, api_hash, phone),
        )


def list_accounts() -> list[sqlite3.Row]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM accounts ORDER BY id DESC").fetchall()
    return rows


def delete_account(account_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))


def set_account_active(account_id: int, is_active: bool) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE accounts SET is_active=? WHERE id=?",
            (1 if is_active else 0, account_id),
        )


def get_account(account_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return row


def set_setting(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO app_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_setting(key: str, default: str) -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default
