#!/usr/bin/env python3
"""Zero-loss, idempotent migration tool: legacy story_cards JSON + Chronicle -> data/rpg_rag.db.

Usage:
  python3 migrate_rpg_rag.py --dry-run
  python3 migrate_rpg_rag.py --story <story_id>
  python3 migrate_rpg_rag.py --all
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import db
import rag
import chronicle
from harness import DB_PATH, DATA_DIR, Story, list_stories, load_story, save_story

RPG_RAG_DB_PATH = DATA_DIR / "rpg_rag.db"


def _load_story(story_id: str, db_path: Path | None = None) -> Story | None:
    if db_path is None or Path(db_path).resolve() == Path(DB_PATH).resolve():
        return load_story(story_id)
    data = db.load_story_row(Path(db_path), story_id)
    return Story.from_dict(data) if isinstance(data, dict) else None


def _save_story(story: Story, db_path: Path | None = None) -> None:
    if db_path is None or Path(db_path).resolve() == Path(DB_PATH).resolve():
        save_story(story)
        return
    db.save_story_row(Path(db_path), story.to_dict())


def _list_stories(db_path: Path | None = None) -> list[dict[str, Any]]:
    if db_path is None or Path(db_path).resolve() == Path(DB_PATH).resolve():
        return list_stories()
    return db.list_story_rows(Path(db_path))


def _slug(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return s or hashlib.sha1((raw or "item").encode("utf-8")).hexdigest()[:10]


def backup_sqlite_db(db_path: Path, backup_dir: Path | None = None) -> Path | None:
    """Create an atomic timestamped SQLite backup using sqlite3.Connection.backup()."""
    src_path = Path(db_path)
    if not src_path.exists():
        return None
    bdir = Path(backup_dir) if backup_dir else (src_path.parent / "backups")
    bdir.mkdir(parents=True, exist_ok=True)
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    dst_path = bdir / f"{src_path.stem}.{ts}.db"
    src = sqlite3.connect(str(src_path), timeout=15.0)
    dst = sqlite3.connect(str(dst_path), timeout=15.0)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dst_path


def index_chronicle_state(
    rag: rag.RPGRAGIndex,
    story: Story,
    *,
    origin_seg_id: str = "",
    record_history: bool = False,
) -> dict[str, int]:
    """Sync Chronicle NPCs/places/facts/obligations into rpg_rag.db with structured relations."""
    counts = {"npcs": 0, "places": 0, "facts": 0, "obligations": 0, "superseded": 0}
    state = (story.script_state or {}).get(chronicle.STATE_KEY) if hasattr(chronicle, "STATE_KEY") else None
    if not isinstance(state, dict):
        # Fallback to checking standard chronicle key
        state = (story.script_state or {}).get("chronicle")
    if not isinstance(state, dict):
        return counts

    clock = state.get("clock") if isinstance(state.get("clock"), dict) else {}
    cur_day = int(clock.get("day") or 1)

    # 1. Characters / NPCs
    chars = state.get("characters")
    char_items: list[tuple[str, dict[str, Any]]] = []
    if isinstance(chars, dict):
        for k, v in chars.items():
            if isinstance(v, dict):
                char_items.append((str(v.get("name") or k), v))
    elif isinstance(chars, list):
        for v in chars:
            if isinstance(v, dict):
                char_items.append((str(v.get("name") or v.get("id") or ""), v))

    seen_places: set[str] = set()
    for name, cdata in char_items:
        name = name.strip()
        if not name:
            continue
        loc = str(cdata.get("location") or "").strip()
        role = str(cdata.get("role") or cdata.get("summary") or cdata.get("notes") or "").strip()
        status = str(cdata.get("offscreen_status") or cdata.get("status") or "").strip()
        relationship = str(cdata.get("relationship") or "").strip()
        stance = str(cdata.get("stance") or "").strip()
        mood = str(cdata.get("mood") or "").strip()
        voice = str(cdata.get("voice") or "").strip()
        goal = str(cdata.get("goal") or cdata.get("want") or "").strip()
        aliases = cdata.get("aliases") if isinstance(cdata.get("aliases"), list) else []
        links = [str(x).strip() for x in (cdata.get("links") or []) if str(x).strip()] if isinstance(cdata.get("links"), list) else []
        knows = [str(x).strip() for x in (cdata.get("knows") or []) if str(x).strip()] if isinstance(cdata.get("knows"), list) else []
        raw_mems: list[str] = []
        for mfld in ("pinned_memories", "core_memories", "memories"):
            mval = cdata.get(mfld)
            if isinstance(mval, list):
                raw_mems.extend(str(m).strip() for m in mval if str(m).strip())
        memories = list(dict.fromkeys(raw_mems))[-6:]
        keys_list = [name, *(str(a).strip() for a in aliases if str(a).strip())]
        parts = [
            p for p in (
                role,
                f"Status: {status}" if status else "",
                f"Location: {loc}" if loc else "",
                f"Relationship: {relationship}" if relationship else "",
                f"Stance: {stance}" if stance else "",
                f"Mood: {mood}" if mood else "",
                f"Voice: {voice}" if voice else "",
                f"Links: {'; '.join(links[:6])}" if links else "",
                f"Knows: {'; '.join(knows[-4:])}" if knows else "",
                f"Memories: {'; '.join(memories)}" if memories else "",
            ) if p
        ]
        body = "; ".join(parts) or "Character known in the story."
        relations: list[tuple[str, str]] = []
        if loc:
            relations.append((loc, "location"))
            seen_places.add(loc)
        faction = str(cdata.get("faction") or "").strip()
        if faction:
            relations.append((faction, "faction"))
        rag.upsert_entry(
            story.id,
            f"ch_npc:{_slug(name)}",
            entry_kind="npc",
            title=name,
            keys_text=", ".join(dict.fromkeys(keys_list)),
            entry_text=body,
            description=goal,
            source_type="chronicle_delta",
            is_manual=False,
            story_day_from=cur_day,
            origin_seg_id=origin_seg_id,
            relations=relations,
            record_history=record_history,
        )
        counts["npcs"] += 1

    # 2. Locations (explicit list + places discovered on characters/clock)
    locs_raw = state.get("locations")
    loc_names: list[tuple[str, str]] = []
    if isinstance(locs_raw, dict):
        for k, v in locs_raw.items():
            if isinstance(v, dict):
                loc_names.append((str(v.get("name") or k), str(v.get("summary") or v.get("description") or "")))
            elif isinstance(v, str):
                loc_names.append((str(k), v))
    elif isinstance(locs_raw, list):
        for v in locs_raw:
            if isinstance(v, dict):
                loc_names.append((str(v.get("name") or ""), str(v.get("summary") or v.get("description") or "")))
            elif isinstance(v, str):
                loc_names.append((v, ""))
    cur_loc = str(clock.get("location") or state.get("location") or "").strip()
    if cur_loc:
        seen_places.add(cur_loc)
    known_loc_keys = {_slug(n) for n, _ in loc_names if n.strip()}
    for p in seen_places:
        if _slug(p) not in known_loc_keys:
            loc_names.append((p, ""))
            known_loc_keys.add(_slug(p))

    for lname, ldesc in loc_names:
        lname = lname.strip()
        if not lname:
            continue
        rag.upsert_entry(
            story.id,
            f"ch_place:{_slug(lname)}",
            entry_kind="location",
            title=lname,
            keys_text=lname,
            entry_text=ldesc.strip() or f"Location visited or referenced in the story.",
            source_type="chronicle_delta",
            is_manual=False,
            story_day_from=cur_day,
            origin_seg_id=origin_seg_id,
            record_history=record_history,
        )
        counts["places"] += 1

    # 3. Facts
    facts = state.get("facts")
    if isinstance(facts, list):
        for idx, f in enumerate(facts):
            if isinstance(f, dict):
                fid = str(f.get("id") or _slug(str(f.get("text") or f.get("fact") or idx)))
                ftext = str(f.get("text") or f.get("fact") or f.get("summary") or "").strip()
                ftitle = str(f.get("title") or f.get("subject") or "").strip()
                fday = f.get("day") if isinstance(f.get("day"), int) else cur_day
                f_sup = str(f.get("superseded_by") or "").strip() or None
            else:
                ftext = str(f or "").strip()
                fid = _slug(ftext[:48] or str(idx))
                ftitle = ""
                fday = cur_day
                f_sup = None
            if not ftext:
                continue
            ekey = f"ch_fact:{fid}"
            rag.upsert_entry(
                story.id,
                ekey,
                entry_kind="fact",
                title=ftitle,
                keys_text=ftitle,
                entry_text=ftext,
                source_type="chronicle_delta",
                is_manual=False,
                story_day_from=fday,
                story_day_invalid=cur_day if f_sup else None,
                superseded_by=f_sup,
                origin_seg_id=origin_seg_id,
                record_history=record_history,
            )
            counts["facts"] += 1
            if f_sup:
                counts["superseded"] += 1

    # 4. Obligations
    obs = state.get("obligations")
    if isinstance(obs, list):
        for o in obs:
            if not isinstance(o, dict):
                continue
            oid = str(o.get("id") or _slug(str(o.get("title") or "")))
            otitle = str(o.get("title") or "").strip()
            if not otitle:
                continue
            ostatus = str(o.get("status") or "upcoming").strip().lower()
            inactive = ostatus in ("done", "cancelled")
            onote = str(o.get("note") or "").strip()
            odue = str(o.get("due_label") or f"Day {o.get('due_day', cur_day)}")
            obody = f"{otitle} ({ostatus}, {odue})" + (f" — {onote}" if onote else "")
            rag.upsert_entry(
                story.id,
                f"ch_ob:{oid}",
                entry_kind="obligation",
                title=otitle,
                keys_text=otitle,
                entry_text=obody,
                source_type="chronicle_delta",
                is_muted=inactive,
                is_manual=False,
                story_day_from=int(o.get("due_day") or cur_day),
                story_day_invalid=cur_day if inactive else None,
                superseded_by=f"status:{ostatus}" if inactive else None,
                origin_seg_id=origin_seg_id,
                record_history=record_history,
            )
            counts["obligations"] += 1
            if inactive:
                counts["superseded"] += 1

    return counts


def migrate_story_to_rag(
    story_id: str,
    rag: rag.RPGRAGIndex,
    *,
    dry_run: bool = False,
    create_backup: bool = True,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Migrate a single RPG story's legacy JSON story_cards + Chronicle state into rpg_rag.db."""
    t0 = time.perf_counter()
    story = _load_story(story_id, db_path)
    if story is None:
        raise ValueError(f"Story not found: {story_id}")
    if getattr(story, "mode", "rpg") == "chat":
        return {"story_id": story_id, "skipped": True, "reason": "chat_mode"}

    backup_path: str | None = None
    rag_backup_path: str | None = None
    if create_backup and not dry_run:
        bp = backup_sqlite_db(db_path or DB_PATH)
        backup_path = str(bp) if bp else None
        rbp = backup_sqlite_db(rag.db_path)
        rag_backup_path = str(rbp) if rbp else None

    raw_cards = story.story_cards or []
    seen_sigs: set[tuple[str, str]] = set()
    unique_cards = 0
    deduped = 0
    empty_skipped = 0
    for c in raw_cards:
        if not (c.entry or "").strip():
            empty_skipped += 1
            continue
        sig = ((c.keys or "").strip().lower(), (c.entry or "").strip())
        if sig in seen_sigs:
            deduped += 1
            continue
        seen_sigs.add(sig)
        unique_cards += 1

    report: dict[str, Any] = {
        "story_id": story_id,
        "title": story.title,
        "dry_run": dry_run,
        "backup_path": backup_path,
        "rag_backup_path": rag_backup_path,
        "cards_total": len(raw_cards),
        "cards_indexed": unique_cards,
        "cards_deduped": deduped,
        "cards_empty_skipped": empty_skipped,
        "chronicle": {"npcs": 0, "places": 0, "facts": 0, "obligations": 0, "superseded": 0},
        "entity_links": 0,
        "lore_backend": "rag" if not dry_run else getattr(story, "lore_backend", "legacy"),
        "duration_ms": 0.0,
    }
    if dry_run:
        report["duration_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return report

    prev_backend = getattr(story, "lore_backend", "legacy")
    report["cards_indexed"] = rag.sync_story_cards_legacy(story_id, raw_cards, prune_missing_cards=False)
    report["chronicle"] = index_chronicle_state(rag, story)
    report["entity_links"] = rag.rebuild_entity_graph(story_id)
    story.lore_backend = "rag"
    try:
        _save_story(story, db_path)
    except Exception:
        story.lore_backend = prev_backend
        if prev_backend != "rag":
            rag.delete_story(story_id)
        raise
    report["duration_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy RPG story_cards + Chronicle into rpg_rag.db")
    parser.add_argument("--dry-run", action="store_true", help="Inspect without writing")
    parser.add_argument("--story", default="", help="Migrate a single story ID")
    parser.add_argument("--all", action="store_true", help="Migrate all RPG stories")
    parser.add_argument("--db", default=str(DB_PATH), help="Path to ai_dungeon.db")
    parser.add_argument("--rag-db", default=str(RPG_RAG_DB_PATH), help="Path to rpg_rag.db")
    args = parser.parse_args(argv)

    if not args.story and not args.all:
        parser.error("Specify --story <id> or --all")

    rag_idx = rag.RPGRAGIndex(Path(args.rag_db))
    db_p = Path(args.db)

    targets: list[str] = []
    if args.story:
        targets = [args.story]
    else:
        for meta in _list_stories(db_p):
            sid = str(meta.get("id") or "")
            if sid and str(meta.get("mode") or "rpg") != "chat":
                targets.append(sid)

    if not args.dry_run and targets:
        bp = backup_sqlite_db(db_p)
        rbp = backup_sqlite_db(rag_idx.db_path)
        print(f"Backup: {bp} (rag: {rbp})")

    for sid in targets:
        rep = migrate_story_to_rag(sid, rag_idx, dry_run=args.dry_run, create_backup=False, db_path=db_p)
        if rep.get("skipped"):
            print(f"[skip] {sid} ({rep.get('reason')})")
            continue
        ch = rep["chronicle"]
        print(
            f"[{'dry' if args.dry_run else 'ok'}] {sid} ({rep['title']}): "
            f"cards={rep['cards_indexed']}/{rep['cards_total']} (deduped={rep['cards_deduped']}), "
            f"npc={ch['npcs']} place={ch['places']} fact={ch['facts']} ob={ch['obligations']}, "
            f"links={rep['entity_links']}, {rep['duration_ms']}ms"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
