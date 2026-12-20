"""Lightweight stdlib SQLite storage layer for scenarios, stories, tags, and settings."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

_INIT_LOCK = threading.Lock()
_INITIALIZED: set[str] = set()

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS scenarios (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    scenario_type TEXT NOT NULL DEFAULT 'story',
    created_at REAL NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scenarios_updated_at ON scenarios(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_scenarios_name_lower ON scenarios(LOWER(name));

CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT 'Untitled Adventure',
    segment_count INTEGER NOT NULL DEFAULT 0,
    preview TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL DEFAULT 0,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_stories_updated_at ON stories(updated_at DESC);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    key = str(db_path.resolve())
    conn = sqlite3.connect(key, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    if key not in _INITIALIZED or not db_path.exists():
        with _INIT_LOCK:
            conn.executescript(_SCHEMA_SQL)
            conn.commit()
            _INITIALIZED.add(key)
    return conn


def reset_init_cache(db_path: Path | None = None) -> None:
    with _INIT_LOCK:
        if db_path is None:
            _INITIALIZED.clear()
        else:
            _INITIALIZED.discard(str(db_path.resolve()))


def get_kv(db_path: Path, key: str) -> str | None:
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row is not None else None
    finally:
        conn.close()


def set_kv(db_path: Path, key: str, value: str) -> None:
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()


def save_scenario_row(db_path: Path, data: dict[str, Any]) -> None:
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO scenarios (id, name, scenario_type, created_at, updated_at, data) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "name = excluded.name, "
            "scenario_type = excluded.scenario_type, "
            "created_at = excluded.created_at, "
            "updated_at = excluded.updated_at, "
            "data = excluded.data",
            (
                str(data["id"]),
                str(data.get("name") or ""),
                str(data.get("scenario_type") or "story"),
                float(data.get("created_at") or 0.0),
                float(data.get("updated_at") or 0.0),
                json.dumps(data, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_scenario_row(db_path: Path, scenario_id: str) -> dict[str, Any] | None:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT data FROM scenarios WHERE id = ?",
            (scenario_id,),
        ).fetchone()
        if row is None:
            return None
        parsed = json.loads(row["data"])
        return parsed if isinstance(parsed, dict) else None
    except (sqlite3.Error, json.JSONDecodeError, TypeError):
        return None
    finally:
        conn.close()


def delete_scenario_row(db_path: Path, scenario_id: str) -> bool:
    conn = _connect(db_path)
    try:
        cur = conn.execute("DELETE FROM scenarios WHERE id = ?", (scenario_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def list_scenario_rows(db_path: Path) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT data FROM scenarios ORDER BY updated_at DESC"
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                parsed = json.loads(row["data"])
                if isinstance(parsed, dict):
                    out.append(parsed)
            except (json.JSONDecodeError, TypeError):
                continue
        return out
    finally:
        conn.close()


def save_story_row(db_path: Path, data: dict[str, Any]) -> None:
    segments = data.get("segments") or []
    preview = str(segments[-1].get("text", ""))[:120] if segments and isinstance(segments[-1], dict) else ""
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "title = excluded.title, "
            "segment_count = excluded.segment_count, "
            "preview = excluded.preview, "
            "updated_at = excluded.updated_at, "
            "data = excluded.data",
            (
                str(data["id"]),
                str(data.get("title") or "Untitled Adventure"),
                len(segments),
                preview,
                float(data.get("updated_at") or 0.0),
                json.dumps(data, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_story_row(db_path: Path, story_id: str) -> dict[str, Any] | None:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT data FROM stories WHERE id = ?",
            (story_id,),
        ).fetchone()
        if row is None:
            return None
        parsed = json.loads(row["data"])
        return parsed if isinstance(parsed, dict) else None
    except (sqlite3.Error, json.JSONDecodeError, TypeError):
        return None
    finally:
        conn.close()


def delete_story_row(db_path: Path, story_id: str) -> bool:
    conn = _connect(db_path)
    try:
        cur = conn.execute("DELETE FROM stories WHERE id = ?", (story_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def list_story_rows(db_path: Path) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        try:
            rows = conn.execute(
                "SELECT id, title, segment_count, preview, updated_at "
                "FROM stories "
                "WHERE CASE WHEN json_valid(data) THEN json_type(data) END = 'object' "
                "ORDER BY updated_at DESC"
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such function" not in str(exc).lower():
                raise
            raw_rows = conn.execute(
                "SELECT id, title, segment_count, preview, updated_at, data "
                "FROM stories ORDER BY updated_at DESC"
            ).fetchall()
            rows = []
            for row in raw_rows:
                try:
                    parsed = json.loads(row["data"])
                    if isinstance(parsed, dict):
                        rows.append(row)
                except (json.JSONDecodeError, TypeError):
                    continue
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "segment_count": row["segment_count"],
                "preview": row["preview"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()
