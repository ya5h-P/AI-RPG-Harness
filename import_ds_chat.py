#!/usr/bin/env python3
"""Import a DeepSeek chat export JSON into an isolated DATA_DIR as a chat-mode Story + FTS5 RAG index."""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import mimetypes
import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any

# Default to isolated data_chat unless caller overrides DATA_DIR
ROOT = Path(__file__).resolve().parent
os.environ.setdefault("DATA_DIR", str(ROOT / "data_chat"))

import rag  # noqa: E402
import db  # noqa: E402
import harness  # noqa: E402


def _parse_iso_ts(raw: str | None) -> float:
    if not raw:
        return time.time()
    try:
        s = str(raw).replace("Z", "+00:00")
        return _dt.datetime.fromisoformat(s).timestamp()
    except Exception:
        return time.time()


def _find_files_dir(json_path: Path) -> Path | None:
    cand = json_path.with_name(json_path.stem + "_files")
    if cand.is_dir():
        return cand
    return None


def _build_disk_file_index(files_dir: Path | None) -> dict[str, Path]:
    if not files_dir or files_dir.is_symlink() or not files_dir.is_dir():
        return {}
    idx: dict[str, Path] = {}
    for p in files_dir.iterdir():
        if p.is_symlink() or not p.is_file():
            continue
        prefix = p.name.split("_", 1)[0]
        idx.setdefault(prefix, p)
    return idx


MAX_IMPORT_BYTES = 100 * 1024 * 1024
_ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".avif"}


def import_deepseek_chat(
    json_path: Path,
    *,
    story_id: str = "ds_general_chat",
    title: str | None = None,
    include_think: bool = True,
    copy_images: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    if json_path.stat().st_size > MAX_IMPORT_BYTES:
        raise ValueError(f"Export file exceeds {MAX_IMPORT_BYTES // (1024 * 1024)} MB limit")
    existing = db.load_story_row(harness.DB_PATH, story_id)
    if existing is not None and not force:
        raise FileExistsError(f"Story '{story_id}' already exists; pass --force to overwrite")
    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    msgs = data.get("messages") or []
    by_id = {m["id"]: m for m in msgs if isinstance(m, dict) and "id" in m}
    cur_id = data.get("current_message_id")
    branch: list[dict[str, Any]] = []
    seen: set[Any] = set()
    while cur_id is not None and cur_id in by_id and cur_id not in seen:
        seen.add(cur_id)
        branch.append(by_id[cur_id])
        cur_id = by_id[cur_id].get("parent_id")
    branch.reverse()

    files_dir = _find_files_dir(json_path)
    disk_files = _build_disk_file_index(files_dir)
    uploads_dir = harness.UPLOADS_DIR
    uploads_dir.mkdir(parents=True, exist_ok=True)

    segments: list[harness.Segment] = []
    compaction_summary = ""
    copied_imgs = 0
    missing_docs = 0

    rag_idx = rag.ChatRAGIndex(harness.RAG_DB_PATH)
    rag_chunks_indexed = 0

    for m in branch:
        msg_id = m.get("id")
        role_raw = str(m.get("role") or "").upper()
        is_user = role_raw == "USER"
        seg_kind = "say" if is_user else "ai"
        role_str = "user" if is_user else "assistant"
        ts = _parse_iso_ts(m.get("inserted_at"))

        text_parts: list[str] = []
        think_parts: list[str] = []
        attachments: list[dict[str, Any]] = []
        search_queries: list[str] = []
        sources: list[dict[str, str]] = []

        for fr in (m.get("fragments") or []):
            ftype = str(fr.get("type") or "").upper()
            if ftype == "REQUEST" and is_user:
                c = str(fr.get("content") or "").strip()
                if c:
                    text_parts.append(c)
            elif ftype in ("RESPONSE", "TEMPLATE_RESPONSE") and not is_user:
                c = str(fr.get("content") or "").strip()
                if c:
                    text_parts.append(c)
            elif ftype == "THINK" and include_think:
                c = str(fr.get("content") or "").strip()
                if c:
                    think_parts.append(c)
            elif ftype == "TOOL_SEARCH":
                for q in (fr.get("queries") or []):
                    qs = str(q).strip()
                    if qs and qs not in search_queries:
                        search_queries.append(qs)
                for r in (fr.get("results") or []):
                    if isinstance(r, dict) and r.get("url"):
                        clean_url = rag.sanitize_http_url(str(r.get("url") or ""))
                        if not clean_url:
                            continue
                        sources.append({
                            "title": str(r.get("title") or "").strip(),
                            "url": clean_url,
                            "snippet": str(r.get("snippet") or "").strip()[:300],
                        })
            elif ftype == "FILE":
                for fi in (fr.get("files") or []):
                    if not isinstance(fi, dict):
                        continue
                    fid = str(fi.get("id") or "")
                    fname = str(fi.get("file_name") or "file").strip()
                    is_img = bool(fi.get("is_image"))
                    src_path = disk_files.get(fid)
                    if is_img and src_path and copy_images and not src_path.is_symlink():
                        ext = src_path.suffix.lower()
                        safe_name = f"{fid}_{src_path.name.split('_', 1)[-1]}"
                        dst = uploads_dir / safe_name
                        if (
                            ext in _ALLOWED_IMAGE_EXTS
                            and files_dir is not None
                            and src_path.resolve().is_relative_to(files_dir.resolve())
                            and dst.resolve().is_relative_to(uploads_dir.resolve())
                        ):
                            if not dst.exists():
                                shutil.copy2(src_path, dst)
                            mime = mimetypes.guess_type(dst.name)[0] or "image/webp"
                            attachments.append({
                                "id": fid or uuid.uuid4().hex[:8],
                                "name": fname,
                                "stored_name": safe_name,
                                "url": f"/api/uploads/{safe_name}",
                                "mime": mime,
                                "kind": "image",
                            })
                            copied_imgs += 1
                            continue
                        attachments.append({
                            "id": fid or uuid.uuid4().hex[:8],
                            "name": fname,
                            "kind": "image",
                            "missing": True,
                        })
                    else:
                        if not is_img:
                            missing_docs += 1
                        attachments.append({
                            "id": fid or uuid.uuid4().hex[:8],
                            "name": fname,
                            "kind": "missing_doc" if not is_img else "image",
                            "missing": True,
                        })

        body_text = "\n\n".join(text_parts).strip()
        if not body_text and attachments:
            body_text = " ".join(f"[Attachment: {a['name']}]" for a in attachments)
        if not body_text:
            continue

        if not is_user and "**context compacted.**" in body_text.lower():
            compaction_summary = body_text

        seg_id = f"ds_{msg_id}"
        meta: dict[str, Any] = {"ds_msg_id": msg_id}
        if search_queries:
            meta["search_queries"] = search_queries[:6]
        if sources:
            meta["sources"] = sources[:12]

        seg = harness.Segment(
            id=seg_id,
            kind=seg_kind,
            text=body_text,
            raw_input=body_text if is_user else "",
            created_at=ts,
            reasoning="\n\n".join(think_parts),
            attachments=attachments,
            meta=meta,
        )
        segments.append(seg)

        rag_chunks_indexed += rag_idx.upsert_segment(
            story_id=story_id,
            segment_id=seg_id,
            role=role_str,
            text=body_text,
            created_at=ts,
            source_type=("user_chat" if is_user else "assistant_chat"),
            msg_ref=f"#{msg_id}",
            attachments=attachments,
        )

    settings = harness.StorySettings(
        temperature=0.7,
        top_p=0.95,
        max_tokens=1536,
        context_length=16384,
        reasoning_effort="medium",
        enable_thinking=True,
        raw_model_output=True,
        follow_latest_text=True,
    )

    story = harness.Story(
        id=story_id,
        title=title or str(data.get("title") or "DeepSeek Chat"),
        mode="chat",
        description="Imported DeepSeek general conversation with FTS5 RAG memory, web search, and file attachments.",
        ai_instructions=harness.DEFAULT_CHAT_INSTRUCTIONS,
        story_summary=compaction_summary,
        segments=segments,
        settings=settings,
        created_at=_parse_iso_ts(data.get("inserted_at")),
        updated_at=_parse_iso_ts(data.get("updated_at")),
    )

    harness.DATA_DIR.mkdir(parents=True, exist_ok=True)
    db.save_story_row(harness.DB_PATH, story.to_dict())
    if db.get_kv(harness.DB_PATH, "scenarios_seeded") is None:
        db.set_kv(harness.DB_PATH, "scenarios_seeded", "1")
    if hasattr(rag_idx, "sync_story_segments"):
        rag_idx.sync_story_segments(story_id, segments)

    return {
        "data_dir": str(harness.DATA_DIR),
        "db_path": str(harness.DB_PATH),
        "rag_db_path": str(harness.RAG_DB_PATH),
        "story_id": story_id,
        "title": story.title,
        "active_branch_msgs": len(branch),
        "imported_segments": len(segments),
        "branched_out_skipped": len(msgs) - len(branch),
        "rag_chunks_indexed": rag_chunks_indexed,
        "images_copied": copied_imgs,
        "missing_doc_refs": missing_docs,
        "seeded_summary_chars": len(compaction_summary),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Import DeepSeek JSON chat into isolated data_chat DB.")
    parser.add_argument(
        "json_path",
        nargs="?",
        default=str(ROOT / "ds_chat" / "0e0c356e-0366-494e-829a-0e4c20867ab1.json"),
        help="Path to DeepSeek chat JSON export.",
    )
    parser.add_argument("--story-id", default="ds_general_chat")
    parser.add_argument("--title", default=None)
    parser.add_argument("--no-think", action="store_true", help="Drop THINK blocks during import.")
    parser.add_argument("--no-images", action="store_true", help="Skip copying exported images.")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing story with the same ID.")
    args = parser.parse_args()

    res = import_deepseek_chat(
        Path(args.json_path),
        story_id=args.story_id,
        title=args.title,
        include_think=not args.no_think,
        copy_images=not args.no_images,
        force=args.force,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
