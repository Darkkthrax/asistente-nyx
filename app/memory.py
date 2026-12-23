import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "memory.db"


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS messages ("
        "id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL)"
    )
    return conn


def save_exchange(user: str, reply: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.executemany(
            "INSERT INTO messages (role, content) VALUES (?, ?)",
            [("user", user), ("assistant", reply)],
        )


def load_recent(limit: int = 20) -> list[dict[str, str]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [{"role": role, "content": content} for role, content in reversed(rows)]
