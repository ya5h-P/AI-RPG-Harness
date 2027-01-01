"""Lightweight stdlib SQLite storage layer for scenarios, stories, tags, and settings."""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import sys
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
    summary TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scenarios_updated_at ON scenarios(updated_at DESC);

CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT 'Untitled Adventure',
    segment_count INTEGER NOT NULL DEFAULT 0,
    preview TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL DEFAULT 0,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_stories_updated_at ON stories(updated_at DESC);

CREATE TABLE IF NOT EXISTS story_history (
    story_id TEXT PRIMARY KEY,
    undo_stack TEXT NOT NULL DEFAULT '[]',
    redo_stack TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_SUMMARY_DESC_LIMIT = 300
_SUMMARY_OPENING_LIMIT = 240
_SUMMARY_CHOICE_LIMIT = 12
_SUMMARY_CHOICE_LABEL_LIMIT = 60


def build_scenario_summary(data: dict[str, Any]) -> dict[str, Any]:
    raw_desc = str(data.get("description") or "")
    raw_opening = str(data.get("opening") or "")
    raw_choices = data.get("choices") if isinstance(data.get("choices"), list) else []
    raw_cards = data.get("story_cards") if isinstance(data.get("story_cards"), list) else []
    raw_tags = data.get("tags") if isinstance(data.get("tags"), list) else []
    choices_preview: list[dict[str, str]] = []
    for ch in raw_choices[:_SUMMARY_CHOICE_LIMIT]:
        if isinstance(ch, dict):
            label = str(ch.get("label") or "")[:_SUMMARY_CHOICE_LABEL_LIMIT]
            if label:
                choices_preview.append({"label": label})
    return {
        "id": str(data.get("id") or ""),
        "name": str(data.get("name") or ""),
        "scenario_type": str(data.get("scenario_type") or "story"),
        "description": raw_desc[:_SUMMARY_DESC_LIMIT],
        "opening": raw_opening[:_SUMMARY_OPENING_LIMIT],
        "tags": [str(t) for t in raw_tags if t],
        "story_card_count": len(raw_cards),
        "choice_count": len(raw_choices),
        "choices": choices_preview,
        "created_at": float(data.get("created_at") or 0.0),
        "updated_at": float(data.get("updated_at") or 0.0),
        "summary_only": True,
    }


def _migrate_db(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(scenarios)").fetchall()}
    if "summary" not in cols:
        conn.execute("ALTER TABLE scenarios ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
    pending_sc = conn.execute(
        "SELECT id, data FROM scenarios WHERE summary = ''"
    ).fetchall()
    sc_updates: list[tuple[str, str]] = []
    for row in pending_sc:
        try:
            parsed = json.loads(row["data"])
            if isinstance(parsed, dict):
                sc_updates.append(
                    (json.dumps(build_scenario_summary(parsed), ensure_ascii=False), row["id"])
                )
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
    if sc_updates:
        conn.executemany("UPDATE scenarios SET summary = ? WHERE id = ?", sc_updates)

    st_cols = {r[1] for r in conn.execute("PRAGMA table_info(stories)").fetchall()}
    if "scenario_id" not in st_cols:
        conn.execute("ALTER TABLE stories ADD COLUMN scenario_id TEXT NOT NULL DEFAULT ''")
        all_st = conn.execute("SELECT id, data FROM stories").fetchall()
        sc_id_updates: list[tuple[str, str]] = []
        for row in all_st:
            try:
                parsed = json.loads(row["data"])
                if isinstance(parsed, dict):
                    sid = str(parsed.get("scenario_id") or "")
                    if sid:
                        sc_id_updates.append((sid, row["id"]))
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
        if sc_id_updates:
            conn.executemany("UPDATE stories SET scenario_id = ? WHERE id = ?", sc_id_updates)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_stories_scenario_updated ON stories(scenario_id, updated_at DESC)"
    )

    pending_st = conn.execute(
        "SELECT s.id, s.data FROM stories s "
        "LEFT JOIN story_history h ON h.story_id = s.id "
        "WHERE h.story_id IS NULL"
    ).fetchall()
    st_history_inserts: list[tuple[str, str, str]] = []
    st_data_updates: list[tuple[str, str]] = []
    for row in pending_st:
        try:
            parsed = json.loads(row["data"])
            if not isinstance(parsed, dict):
                continue
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        undo = parsed.pop("undo_stack", None)
        redo = parsed.pop("redo_stack", None)
        undo_list = undo if isinstance(undo, list) else []
        redo_list = redo if isinstance(redo, list) else []
        st_history_inserts.append(
            (
                row["id"],
                json.dumps(undo_list, ensure_ascii=False),
                json.dumps(redo_list, ensure_ascii=False),
            )
        )
        if undo is not None or redo is not None:
            st_data_updates.append((json.dumps(parsed, ensure_ascii=False), row["id"]))
    if st_history_inserts:
        conn.executemany(
            "INSERT OR IGNORE INTO story_history (story_id, undo_stack, redo_stack) VALUES (?, ?, ?)",
            st_history_inserts,
        )
    if st_data_updates:
        conn.executemany("UPDATE stories SET data = ? WHERE id = ?", st_data_updates)


def _reject_if_symlink(path: Path) -> None:
    if path.is_symlink():
        raise RuntimeError(f"Refusing to use symlinked database path: {path}")


def _chmod_if_needed(path: Path, mode: int) -> None:
    try:
        st = os.lstat(path)
    except OSError:
        return
    if stat.S_ISLNK(st.st_mode):
        raise RuntimeError(f"Refusing to use symlinked database path: {path}")
    if stat.S_IMODE(st.st_mode) != mode:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def _harden_db_permissions(db_path: Path) -> None:
    if os.name != "posix":
        return
    _chmod_if_needed(db_path.parent, 0o700)
    for suffix in ("", "-wal", "-shm"):
        p = db_path.with_name(db_path.name + suffix)
        _chmod_if_needed(p, 0o600)


def _ensure_db_file(db_path: Path) -> None:
    _reject_if_symlink(db_path.parent)
    db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _reject_if_symlink(db_path)
    if os.name == "posix" and not db_path.exists():
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(str(db_path), flags, 0o600)
            os.close(fd)
        except FileExistsError:
            _reject_if_symlink(db_path)
    if os.name == "posix":
        _harden_db_permissions(db_path)


def _connect(db_path: Path) -> sqlite3.Connection:
    _ensure_db_file(db_path)
    key = str(db_path.resolve())
    conn = sqlite3.connect(key, timeout=10.0)
    try:
        conn.row_factory = sqlite3.Row
        if key not in _INITIALIZED:
            with _INIT_LOCK:
                if key not in _INITIALIZED:
                    conn.execute("PRAGMA journal_mode = WAL")
                    conn.executescript(_SCHEMA_SQL)
                    _migrate_db(conn)
                    conn.commit()
                    _harden_db_permissions(db_path)
                    _INITIALIZED.add(key)
        return conn
    except Exception:
        conn.close()
        raise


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
    summary_json = json.dumps(build_scenario_summary(data), ensure_ascii=False)
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO scenarios (id, name, scenario_type, created_at, updated_at, summary, data) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "name = excluded.name, "
            "scenario_type = excluded.scenario_type, "
            "created_at = excluded.created_at, "
            "updated_at = excluded.updated_at, "
            "summary = excluded.summary, "
            "data = excluded.data",
            (
                str(data["id"]),
                str(data.get("name") or ""),
                str(data.get("scenario_type") or "story"),
                float(data.get("created_at") or 0.0),
                float(data.get("updated_at") or 0.0),
                summary_json,
                json.dumps(data, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _load_json_row(
    db_path: Path,
    table: str,
    row_id: str,
    *,
    strict: bool = False,
) -> dict[str, Any] | None:
    if table not in ("scenarios", "stories"):
        raise ValueError(f"Unsupported table: {table}")
    conn = _connect(db_path)
    try:
        row = conn.execute(f"SELECT data FROM {table} WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            return None
        parsed = json.loads(row["data"])
        if not isinstance(parsed, dict):
            if strict:
                raise ValueError(f"Corrupt {table} JSON for {row_id}: expected object")
            return None
        if table == "stories":
            hist = conn.execute(
                "SELECT undo_stack, redo_stack FROM story_history WHERE story_id = ?",
                (row_id,),
            ).fetchone()
            if hist is not None:
                try:
                    parsed["undo_stack"] = json.loads(hist["undo_stack"])
                except (json.JSONDecodeError, TypeError):
                    parsed["undo_stack"] = []
                try:
                    parsed["redo_stack"] = json.loads(hist["redo_stack"])
                except (json.JSONDecodeError, TypeError):
                    parsed["redo_stack"] = []
        return parsed
    except (json.JSONDecodeError, TypeError) as e:
        print(f"[db] corrupt {table} JSON for {row_id}: {e}", file=sys.stderr)
        if strict:
            raise ValueError(f"Corrupt {table} JSON for {row_id}") from e
        return None
    except sqlite3.Error as e:
        print(f"[db] sqlite error loading {table} {row_id}: {e}", file=sys.stderr)
        raise
    finally:
        conn.close()


def _delete_row(db_path: Path, table: str, row_id: str) -> bool:
    if table not in ("scenarios", "stories"):
        raise ValueError(f"Unsupported table: {table}")
    conn = _connect(db_path)
    try:
        if table == "stories":
            conn.execute("DELETE FROM story_history WHERE story_id = ?", (row_id,))
        cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def load_scenario_row(db_path: Path, scenario_id: str) -> dict[str, Any] | None:
    return _load_json_row(db_path, "scenarios", scenario_id)


def delete_scenario_row(db_path: Path, scenario_id: str) -> bool:
    return _delete_row(db_path, "scenarios", scenario_id)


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


def list_scenario_summaries(db_path: Path) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT 
                s.id, 
                s.summary, 
                CASE WHEN s.summary = '' THEN s.data ELSE NULL END AS raw_data,
                MAX(st.updated_at) AS last_played_at
            FROM scenarios s
            LEFT JOIN stories st ON st.scenario_id = s.id AND st.scenario_id != ''
            GROUP BY s.id
            ORDER BY s.updated_at DESC
            """
        ).fetchall()
        out: list[dict[str, Any]] = []
        backfill: list[tuple[str, str]] = []
        for row in rows:
            last_played_at = row["last_played_at"]
            raw_summary = row["summary"]
            
            if raw_summary:
                try:
                    parsed = json.loads(raw_summary)
                    if isinstance(parsed, dict):
                        parsed["last_played_at"] = last_played_at
                        out.append(parsed)
                        continue
                except (json.JSONDecodeError, TypeError):
                    pass
            
            raw_data = row["raw_data"]
            if raw_summary and raw_data is None:
                print(
                    f"[db] warning: corrupt scenario summary for {row['id']}, rebuilding from data",
                    file=sys.stderr,
                )
                fallback_row = conn.execute(
                    "SELECT data FROM scenarios WHERE id = ?",
                    (row["id"],),
                ).fetchone()
                raw_data = fallback_row["data"] if fallback_row is not None else None
            if raw_data is None:
                continue
                
            try:
                parsed = json.loads(raw_data)
                if isinstance(parsed, dict):
                    summary = build_scenario_summary(parsed)
                    backfill.append((json.dumps(summary, ensure_ascii=False), row["id"]))
                    summary["last_played_at"] = last_played_at
                    out.append(summary)
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
                
        if backfill:
            conn.executemany("UPDATE scenarios SET summary = ? WHERE id = ?", backfill)
            conn.commit()
        return out
    finally:
        conn.close()


def save_story_row(db_path: Path, data: dict[str, Any]) -> None:
    segments = data.get("segments") or []
    preview = str(segments[-1].get("text", ""))[:120] if segments and isinstance(segments[-1], dict) else ""
    payload = dict(data)
    undo_stack = payload.pop("undo_stack", None)
    redo_stack = payload.pop("redo_stack", None)
    undo_list = undo_stack if isinstance(undo_stack, list) else []
    redo_list = redo_stack if isinstance(redo_stack, list) else []
    story_id = str(payload["id"])
    scenario_id = str(payload.get("scenario_id") or "")
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO stories (id, scenario_id, title, segment_count, preview, updated_at, data) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "scenario_id = excluded.scenario_id, "
            "title = excluded.title, "
            "segment_count = excluded.segment_count, "
            "preview = excluded.preview, "
            "updated_at = excluded.updated_at, "
            "data = excluded.data",
            (
                story_id,
                scenario_id,
                str(payload.get("title") or "Untitled Adventure"),
                len(segments),
                preview,
                float(payload.get("updated_at") or 0.0),
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        conn.execute(
            "INSERT INTO story_history (story_id, undo_stack, redo_stack) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(story_id) DO UPDATE SET "
            "undo_stack = excluded.undo_stack, "
            "redo_stack = excluded.redo_stack",
            (
                story_id,
                json.dumps(undo_list, ensure_ascii=False),
                json.dumps(redo_list, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_story_row(db_path: Path, story_id: str, *, strict: bool = False) -> dict[str, Any] | None:
    return _load_json_row(db_path, "stories", story_id, strict=strict)


def delete_story_row(db_path: Path, story_id: str) -> bool:
    return _delete_row(db_path, "stories", story_id)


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
