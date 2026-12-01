"""Przechowywanie szablonów zestawów pól w SQLite."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from .config import settings


@contextmanager
def connect():
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.data_dir / "app.db")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                config TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")


def _row(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "name": r["name"], "config": json.loads(r["config"]),
            "created_at": r["created_at"], "updated_at": r["updated_at"]}


def list_templates() -> list[dict]:
    with connect() as conn:
        return [_row(r) for r in conn.execute("SELECT * FROM templates ORDER BY name COLLATE NOCASE")]


def save_template(name: str, config: dict) -> dict:
    """Tworzy szablon albo nadpisuje istniejący o tej samej nazwie."""
    now = datetime.now().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute("""
            INSERT INTO templates (name, config, created_at, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET config = excluded.config, updated_at = excluded.updated_at""",
                     (name, json.dumps(config, ensure_ascii=False), now, now))
        return _row(conn.execute("SELECT * FROM templates WHERE name = ?", (name,)).fetchone())


def delete_template(template_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM templates WHERE id = ?", (template_id,)).rowcount > 0
