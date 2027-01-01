from __future__ import annotations

import base64
import collections
import copy
import errno
import gzip
import hashlib
import hmac
import http.client
import http.cookies
import ipaddress
import json
import logging
import mimetypes
import os
import re
import signal
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import chronicle
import rag
import migrate_rpg_rag
from harness import (
    DATA_DIR,
    DEFAULT_AI_INSTRUCTIONS,
    RAG_DB_PATH,
    THINKING_HEADROOM,
    UPLOADS_DIR,
    MemoryItem,
    Scenario,
    Segment,
    Story,
    StoryCard,
    StorySettings,
    _MESSAGE_FRAMING_TOKENS,
    _SETTINGS_LOCK,
    _effective_plot_essentials,
    _normalize_builtin_script,
    _normalize_choices_tree,
    _restore_story_snapshot,
    _token_quarters,
    build_context_plan,
    compute_thinking_headroom,
    CorruptStoryError,
    create_scenario,
    create_script,
    create_story_from_scenario,
    cycle_retry_variant,
    delete_scenario,
    delete_segment_by_id,
    delete_story,
    detect_attached_scripts,
    ensure_community_script,
    ensure_scenarios_dir,
    erase_last_segment,
    erase_to_here,
    rewind_to_cursor,
    estimate_tokens,
    export_adventure_zip,
    export_story_cards_aidungeon,
    fetch_aidungeon_url_payload,
    format_player_text,
    _KeyedLockHandle,
    get_scenario_lock,
    get_script_lock,
    import_aidungeon_json,
    import_story_cards_aidungeon,
    inspect_story_context,
    list_scenario_summaries,
    list_scenarios,
    list_scripts,
    list_stories,
    load_default_settings,
    load_endpoint_config,
    load_scenario,
    load_script,
    load_story,
    load_tag_library,
    merge_story_settings,
    normalize_scenario_tags,
    public_endpoint_config,
    push_undo_snapshot,
    reconcile_community_scripts,
    redo_story,
    register_tags_in_library,
    remove_repeated_leading_sentences,
    resolve_context_limit,
    resolve_safe_llm_ips,
    run_story_scripts,
    save_default_settings,
    save_endpoint_config,
    save_scenario,
    save_script,
    save_story,
    trim_incomplete_sentence,
    undo_story,
    url_origin,
    validate_llm_url,
)
from script_runner import run_js_hook
import chronicle

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
LOGS_DIR = BASE_DIR / "data" / "logs"

_logger = logging.getLogger("ai_rpg_harness")
_SECURITY_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "object-src 'none'"
)
REQUEST_BODY_TIMEOUT_SECONDS = max(
    1.0, float(os.environ.get("REQUEST_BODY_TIMEOUT_SECONDS", "15") or 15)
)


def _log_server_error(context: str, exc: BaseException) -> None:
    _logger.warning("%s: %s: %s", context, type(exc).__name__, exc)

APP_VERSION = "0x01"
LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8080").rstrip("/")
_BOOT_LLM_URL = LLM_URL
CHAT_MODE = os.environ.get("CHAT_MODE", "").strip().lower() in ("1", "true", "yes")
_RAG_INSTANCE_LOCK = threading.Lock()
_RPG_RAG_INSTANCE_LOCK = threading.Lock()
_RAG_INSTANCE: rag.ChatRAGIndex | None = None
_RPG_RAG_INSTANCE: rag.RPGRAGIndex | None = None
_RPG_RAG_SETTINGS_PATH = DATA_DIR / "rpg_rag_settings.json"
_STATIC_CACHE_LOCK = threading.Lock()
_STATIC_CACHE: dict[tuple[str, int, int], tuple[bytes, bytes | None, str, str]] = {}
_STATIC_CACHE_MAX = 64


def _get_rag_index() -> rag.ChatRAGIndex:
    global _RAG_INSTANCE
    with _RAG_INSTANCE_LOCK:
        if _RAG_INSTANCE is None or _RAG_INSTANCE.db_path != RAG_DB_PATH:
            _RAG_INSTANCE = rag.ChatRAGIndex(RAG_DB_PATH)
        return _RAG_INSTANCE


def _get_rpg_rag_index() -> rag.RPGRAGIndex:
    global _RPG_RAG_INSTANCE
    target = migrate_rpg_rag.RPG_RAG_DB_PATH
    with _RPG_RAG_INSTANCE_LOCK:
        if _RPG_RAG_INSTANCE is None or _RPG_RAG_INSTANCE.db_path != target:
            _RPG_RAG_INSTANCE = rag.RPGRAGIndex(target)
        return _RPG_RAG_INSTANCE


def _default_rpg_rag_settings() -> dict[str, Any]:
    return {
        "rpg_rag_mode": "hybrid",
        "rpg_rag_scene_archive": False,
        "embedding_enabled": False,
        "embedding_url": "",
        "embedding_model": "",
        "embedding_api_key": "",
    }


def _load_rpg_rag_settings() -> dict[str, Any]:
    cfg = _default_rpg_rag_settings()
    try:
        if _RPG_RAG_SETTINGS_PATH.is_file():
            raw = json.loads(_RPG_RAG_SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                mode = str(raw.get("rpg_rag_mode") or "hybrid").strip().lower()
                cfg["rpg_rag_mode"] = mode if mode in ("hybrid", "legacy") else "hybrid"
                cfg["rpg_rag_scene_archive"] = bool(raw.get("rpg_rag_scene_archive", False))
                cfg["embedding_enabled"] = bool(raw.get("embedding_enabled", False))
                cfg["embedding_url"] = str(raw.get("embedding_url") or "").strip()
                cfg["embedding_model"] = str(raw.get("embedding_model") or "").strip()
                cfg["embedding_api_key"] = str(raw.get("embedding_api_key") or "").strip()
    except Exception:
        pass
    return cfg


def _save_rpg_rag_settings(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = _load_rpg_rag_settings()
    old_origin = url_origin(cfg.get("embedding_url", ""))
    if "rpg_rag_mode" in patch:
        mode = str(patch.get("rpg_rag_mode") or "hybrid").strip().lower()
        cfg["rpg_rag_mode"] = mode if mode in ("hybrid", "legacy") else "hybrid"
    if "rpg_rag_scene_archive" in patch:
        cfg["rpg_rag_scene_archive"] = bool(patch.get("rpg_rag_scene_archive"))
    if "embedding_enabled" in patch:
        cfg["embedding_enabled"] = bool(patch.get("embedding_enabled"))
    url_changed_origin = False
    if "embedding_url" in patch:
        new_url = str(patch.get("embedding_url") or "").strip()
        if new_url:
            new_url = validate_llm_url(new_url)
        cfg["embedding_url"] = new_url
        url_changed_origin = url_origin(new_url) != old_origin
    if "embedding_model" in patch:
        cfg["embedding_model"] = str(patch.get("embedding_model") or "").strip()
    supplied_new_key = False
    if "embedding_api_key" in patch:
        new_key = str(patch.get("embedding_api_key") or "").strip()
        if new_key and not new_key.startswith("••••"):
            cfg["embedding_api_key"] = new_key
            supplied_new_key = True
        elif new_key == "":
            cfg["embedding_api_key"] = ""
    if url_changed_origin and not supplied_new_key:
        cfg["embedding_api_key"] = ""
    _RPG_RAG_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    _RPG_RAG_SETTINGS_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    try:
        os.chmod(_RPG_RAG_SETTINGS_PATH, 0o600)
    except OSError:
        pass
    return cfg


def _public_rpg_rag_settings(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    c = dict(cfg or _load_rpg_rag_settings())
    key = c.pop("embedding_api_key", "")
    c["embedding_api_key_set"] = bool(key)
    c["embedding_api_key"] = ("••••" + key[-4:]) if len(key) >= 4 else ("••••" if key else "")
    return c


def _resolve_rpg_embedding_cfg(story: Story, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    c = cfg or _load_rpg_rag_settings()
    override = str(getattr(story.settings, "embedding_override", "inherit") or "inherit").lower()
    if override == "off":
        return None
    enabled = (override == "on") or bool(c.get("embedding_enabled"))
    url = str(c.get("embedding_url") or "").strip()
    if not enabled or not url:
        return None
    return {
        "enabled": True,
        "base_url": url,
        "model": str(c.get("embedding_model") or "").strip(),
        "api_key": str(c.get("embedding_api_key") or "").strip(),
    }


def _sync_rpg_chronicle(story: Story, origin_seg_id: str = "", *, record_history: bool = True) -> None:
    if getattr(story, "mode", "rpg") == "chat":
        return
    try:
        migrate_rpg_rag.index_chronicle_state(
            _get_rpg_rag_index(),
            story,
            origin_seg_id=origin_seg_id,
            record_history=record_history,
        )
    except Exception as exc:
        print(f"[rpg_rag] chronicle sync error for {story.id}: {exc}", file=sys.stderr)


def _sync_rag_story(story_id: str) -> None:
    try:
        story = load_story(story_id)
        if story is None or getattr(story, "mode", "rpg") != "chat":
            return
        _get_rag_index().sync_story_segments(story_id, story.segments)
    except Exception as exc:
        print(f"[rag] sync error for {story_id}: {exc}", file=sys.stderr)


def _rewrite_rag_query(
    cfg: dict[str, Any],
    model_name: str | None,
    recent_turns: str,
    user_text: str,
) -> str:
    """Resolve pronouns & references from recent turns into concrete retrieval terms (SimpleMem pattern)."""
    fallback = re.sub(r"\s+", " ", user_text or "").strip()
    if not fallback:
        return ""
    prompt = (
        "Rewrite the user's latest message into a concise memory-search query (keywords, entity names, "
        "aliases, and topics—resolve pronouns like 'it', 'that', 'she', 'the model' using the recent turns). "
        "Return ONLY the rewritten search query string, max 25 words.\n\n"
        f"Recent turns:\n{recent_turns[:900]}\n\n"
        f"Latest message: {fallback[:500]}"
    )
    try:
        rewritten = _call_llm_messages_oneshot(
            [
                {"role": "system", "content": "Output only a short keyword/entity search query string."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=80,
            temperature=0.1,
            timeout=15,
            max_retries=0,
            endpoint_cfg=cfg,
        ).strip().strip('"').strip("'")
        if rewritten and len(rewritten) >= 3:
            return f"{fallback} {rewritten}"
    except Exception:
        pass
    return fallback


def _plan_search_queries(
    cfg: dict[str, Any],
    model_name: str | None,
    user_text: str,
) -> list[str]:
    q_fallback = [re.sub(r"\s+", " ", user_text or "").strip()[:160]]
    q_fallback = [q for q in q_fallback if q]
    if not q_fallback:
        return []
    prompt = (
        "Generate 1 to 3 concise, high-signal web search queries to answer the user's message accurately. "
        "Include key names, versions, or years when helpful. "
        "Return ONLY a JSON array of strings, nothing else.\n\n"
        f"User message: {user_text[:800]}"
    )
    try:
        content = _call_llm_messages_oneshot(
            [
                {"role": "system", "content": "You output only a JSON array of 1-3 web search query strings."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=120,
            temperature=0.2,
            timeout=15,
            max_retries=0,
            endpoint_cfg=cfg,
        ).strip()
        m = re.search(r"\[.*\]", content, re.S)
        if m:
            arr = json.loads(m.group(0))
            if isinstance(arr, list):
                cleaned = [str(x).strip() for x in arr if isinstance(x, str) and str(x).strip()]
                if cleaned:
                    return cleaned[:3]
    except Exception:
        pass
    return q_fallback


def _attach_images_to_messages(
    messages: list[dict[str, Any]],
    attachments: list[dict[str, Any]],
) -> None:
    if not messages or not attachments:
        return
    last_user_idx = next(
        (i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"),
        None,
    )
    if last_user_idx is None:
        return
    target = messages[last_user_idx]
    base_text = str(target.get("content") or "")
    doc_notes: list[str] = []
    img_parts: list[dict[str, Any]] = []

    for att in attachments:
        if not isinstance(att, dict):
            continue
        kind = str(att.get("kind") or "")
        name = str(att.get("name") or "attachment")
        if kind == "image":
            stored = str(att.get("stored_name") or "")
            if not stored or "/" in stored or ".." in stored:
                continue
            p = UPLOADS_DIR / stored
            if not p.is_file():
                continue
            try:
                b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                mime = str(att.get("mime") or mimetypes.guess_type(p.name)[0] or "image/png")
                img_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{b64}"},
                })
            except Exception:
                continue
        else:
            ext_txt = str(att.get("extracted_text") or "").strip()
            if ext_txt:
                doc_notes.append(f'<<ATTACHED_FILE name="{name}">>\n{ext_txt}\n<</ATTACHED_FILE>>')
            else:
                doc_notes.append(f"[Attached file: {name}]")

    full_text = base_text
    if doc_notes:
        full_text = (
            full_text + "\n\n" + "\n\n".join(doc_notes)
            if full_text
            else "\n\n".join(doc_notes)
        )
    if img_parts:
        target["content"] = [{"type": "text", "text": full_text}, *img_parts]
    else:
        target["content"] = full_text
_llm_cache_lock = threading.Lock()
_detected_llama_urls: set[str] = set()
_discovered_models_cache: dict[str, list[str]] = {}
_discovered_max_ctx_cache: dict[str, int] = {}
_discovered_model_max_ctx: dict[str, dict[str, int]] = {}
_discovered_thinking_levels_cache: dict[str, list[str]] = {}
_discovered_model_thinking_cache: dict[str, dict[str, str]] = {}
_llama_slot_count_cache: dict[str, tuple[int, float]] = {}
_chronicle_schema_support: dict[tuple[str, str], Any] = {}
_CHRONICLE_SCHEMA_DISABLE_TTL = 300.0
_CHRONICLE_SCHEMA_FAIL_THRESHOLD = 2
_LLAMA_SLOT_CACHE_TTL = 60.0


def _clear_llm_caches(url: str | None = None) -> None:
    """Clear cached LLM discovery state for a specific URL, or all URLs when None."""
    with _llm_cache_lock:
        if url is None:
            _detected_llama_urls.clear()
            _discovered_models_cache.clear()
            _discovered_max_ctx_cache.clear()
            _discovered_model_max_ctx.clear()
            _discovered_thinking_levels_cache.clear()
            _discovered_model_thinking_cache.clear()
            _llama_slot_count_cache.clear()
            _chronicle_schema_support.clear()
        else:
            base = url.rstrip("/")
            _detected_llama_urls.discard(base)
            _discovered_models_cache.pop(base, None)
            _discovered_max_ctx_cache.pop(base, None)
            _discovered_model_max_ctx.pop(base, None)
            _discovered_thinking_levels_cache.pop(base, None)
            _discovered_model_thinking_cache.pop(base, None)
            _llama_slot_count_cache.pop(base, None)
            for k in [key for key in _chronicle_schema_support if key[0] == base]:
                _chronicle_schema_support.pop(k, None)


def _active_endpoint() -> dict[str, Any]:
    # Respect direct runtime overrides of server.LLM_URL (e.g., inside unit tests).
    if LLM_URL != _BOOT_LLM_URL:
        return {
            "llm_url": LLM_URL.rstrip("/"),
            "api_key": "",
            "model": os.environ.get("LLM_MODEL", "").strip(),
            "provider_type": "auto",
            "presets": [],
        }
    return load_endpoint_config()


def _chronicle_endpoint() -> dict[str, Any]:
    """Return auxiliary Chronicle endpoint if configured, otherwise inherit main endpoint."""
    cfg = _active_endpoint()
    ch_url = str(cfg.get("chronicle_llm_url") or "").strip().rstrip("/")
    ch_model = str(cfg.get("chronicle_model") or "").strip()
    if ch_url:
        return {
            "llm_url": ch_url,
            "api_key": str(cfg.get("chronicle_api_key") or "").strip(),
            "model": ch_model,
            "provider_type": str(cfg.get("chronicle_provider_type") or "auto").strip() or "auto",
            "presets": [],
        }
    if ch_model:
        out = dict(cfg)
        out["model"] = ch_model
        return out
    return cfg


def _probe_llama_slot_count(cfg: dict[str, Any], *, timeout: float = 1.5) -> int:
    """Return llama-server /slots count (>=2 enables story=slot0 / Chronicle=slot1 KV pinning).

    Safe for -np 1 (returns 1, leaving payloads untouched without id_slot).
    """
    if not _is_llama_cpp(cfg):
        return 1
    base = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
    root = _llama_root_url(base)
    now = time.monotonic()
    with _llm_cache_lock:
        cached = _llama_slot_count_cache.get(base)
        if cached is not None and (now - cached[1]) < _LLAMA_SLOT_CACHE_TTL:
            return cached[0]
    count = 1
    try:
        req = urllib.request.Request(
            f"{root}/slots",
            headers=_llm_headers(str(cfg.get("api_key") or "")),
            method="GET",
        )
        with _safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(_read_bounded_bytes(resp).decode("utf-8", errors="replace"))
        if isinstance(data, list) and len(data) >= 1:
            count = len(data)
    except Exception:
        count = 1
    with _llm_cache_lock:
        _llama_slot_count_cache[base] = (count, now)
    return count


def _record_chronicle_schema_failure(url: str, model_id: str) -> None:
    key = (str(url or "").rstrip("/"), str(model_id or "").strip().lower())
    now = time.monotonic()
    with _llm_cache_lock:
        prev = _chronicle_schema_support.get(key)
        count = 1
        if isinstance(prev, tuple) and len(prev) == 2:
            prev_count, prev_ts = prev
            if (now - float(prev_ts)) < _CHRONICLE_SCHEMA_DISABLE_TTL:
                count = int(prev_count) + 1
        _chronicle_schema_support[key] = (count, now)


def _record_chronicle_schema_success(url: str, model_id: str) -> None:
    key = (str(url or "").rstrip("/"), str(model_id or "").strip().lower())
    with _llm_cache_lock:
        _chronicle_schema_support.pop(key, None)


def _should_use_json_schema(cfg: dict[str, Any], model_id: str) -> bool:
    """Decide Tier 1 (json_schema GBNF/structured output) vs Tier 2 ('{' prefill) for Chronicle."""
    url = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
    mid = str(model_id or "").strip()
    key = (url, mid.lower())
    now = time.monotonic()
    with _llm_cache_lock:
        cached = _chronicle_schema_support.get(key)
        if isinstance(cached, tuple) and len(cached) == 2:
            fail_count, fail_ts = cached
            if (now - float(fail_ts)) >= _CHRONICLE_SCHEMA_DISABLE_TTL:
                _chronicle_schema_support.pop(key, None)
                cached = None
            elif int(fail_count) >= _CHRONICLE_SCHEMA_FAIL_THRESHOLD:
                return False
            else:
                cached = None
    if isinstance(cached, bool):
        return cached
    mid_l = mid.lower()
    # Soft-only thinking models like Inkling need '{' assistant prefill to suppress CoT reliably.
    if "inkling" in mid_l:
        return False
    # Cloud endpoints (OpenAI, OpenRouter, etc.) support structured json_schema natively.
    if not _is_llama_cpp(cfg):
        return bool(mid_l or _is_openai_api(cfg) or _is_openrouter(cfg))
    # On llama.cpp, enable Tier 1 GBNF json_schema only when model identity is discovered & non-Inkling.
    return bool(mid_l and mid_l != "local")


def _llama_root_url(base_url: str) -> str:
    """Strip a trailing `/v1` segment before appending llama.cpp native paths (`/slots`, `/props`, `/tokenize`)."""
    clean = str(base_url or "").rstrip("/")
    if clean.endswith("/v1"):
        clean = clean[:-3].rstrip("/")
    return clean


def _v1_url(base_url: str, endpoint: str) -> str:
    """Join an OpenAI-compatible base URL with `/models` or `/chat/completions` cleanly."""
    clean = base_url.rstrip("/")
    suffix = "/" + endpoint.lstrip("/")
    if clean.endswith("/v1"):
        return f"{clean}{suffix}"
    return f"{clean}/v1{suffix}"


def _llm_headers(api_key: str = "") -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _connect_pinned_host(host: str, port: int, timeout: Any, source_address: Any, create_conn: Any):
    try:
        ips = resolve_safe_llm_ips(host)
    except ValueError as e:
        raise urllib.error.URLError(str(e)) from e
    if not ips:
        raise OSError(f"Could not resolve host: {host}")
    last_err: OSError | None = None
    for ip_str in ips:
        try:
            return create_conn((ip_str, port), timeout, source_address)
        except OSError as e:
            last_err = e
    assert last_err is not None
    raise last_err


_thread_generation_job = threading.local()


def _register_thread_job_socket(sock: Any) -> None:
    active_job = getattr(_thread_generation_job, "job", None)
    if active_job is not None:
        active_job.register_socket(sock)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = _connect_pinned_host(
            self.host,
            self.port,
            self.timeout,
            self.source_address,
            self._create_connection,
        )
        _register_thread_job_socket(self.sock)
        if self._tunnel_host:
            self._tunnel()


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        self.sock = _connect_pinned_host(
            self.host,
            self.port,
            self.timeout,
            self.source_address,
            self._create_connection,
        )
        _register_thread_job_socket(self.sock)
        if self._tunnel_host:
            server_hostname = self._tunnel_host
            self._tunnel()
        else:
            server_hostname = self.host
        self.sock = self._context.wrap_socket(self.sock, server_hostname=server_hostname)
        _register_thread_job_socket(self.sock)


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_PinnedHTTPConnection, req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PinnedHTTPSConnection, req, context=self._context)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            validate_llm_url(newurl, require_dns=True)
        except ValueError as e:
            raise urllib.error.URLError(str(e)) from e
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and url_origin(newurl) != url_origin(req.full_url):
            redirected.remove_header("Authorization")
        return redirected


_SAFE_URL_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _PinnedHTTPHandler,
    _PinnedHTTPSHandler,
    _SafeRedirectHandler,
)

_MAX_UPSTREAM_JSON_BYTES = 4 * 1024 * 1024
_MAX_UPSTREAM_ERROR_BYTES = 64 * 1024
_MAX_SSE_LINE_BYTES = 1 * 1024 * 1024


def _read_bounded_bytes(resp: Any, max_bytes: int = _MAX_UPSTREAM_JSON_BYTES) -> bytes:
    data = resp.read(max_bytes + 1)
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("Upstream response returned non-bytes data")
    if len(data) > max_bytes:
        raise ValueError("Upstream response exceeded size limit")
    return bytes(data)


def _extract_upstream_error_detail(raw_bytes: bytes, max_chars: int = 200) -> str:
    """Extract a short, sanitized error message from an upstream 4xx response body."""
    if not raw_bytes:
        return ""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    msg = ""
    try:
        parsed = json.loads(text)
    except Exception:
        parsed = None
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict):
            msg = str(err.get("message") or err.get("detail") or err.get("type") or "")
        elif err is not None:
            msg = str(err)
        if not msg:
            msg = str(parsed.get("message") or parsed.get("detail") or "")
    elif not text.lower().startswith(("<!doctype", "<html")):
        msg = text.splitlines()[0]
    msg = re.sub(r"[\x00-\x1f\x7f]+", " ", msg)
    msg = re.sub(r"\s+", " ", msg).strip()
    return msg[:max_chars]


def _safe_urlopen(req: urllib.request.Request, timeout: float = 3.0):
    validate_llm_url(req.full_url, require_dns=True)
    return _SAFE_URL_OPENER.open(req, timeout=timeout)


def _is_llama_cpp(cfg: dict[str, Any]) -> bool:
    ptype = str(cfg.get("provider_type") or "auto")
    if ptype == "llama_cpp":
        return True
    if ptype == "openai_compat":
        return False
    url = str(cfg.get("llm_url") or "").rstrip("/")
    with _llm_cache_lock:
        if url in _detected_llama_urls:
            return True
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" or cfg.get("api_key"):
        return False
    if parsed.port in (11434, 1234) or parsed.path.rstrip("/").endswith("/v1"):
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def _is_openrouter(cfg: dict[str, Any]) -> bool:
    host = (urllib.parse.urlparse(str(cfg.get("llm_url") or "")).hostname or "").lower()
    return host == "openrouter.ai" or host.endswith(".openrouter.ai")


def _is_openai_api(cfg: dict[str, Any]) -> bool:
    host = (urllib.parse.urlparse(str(cfg.get("llm_url") or "")).hostname or "").lower()
    return host == "api.openai.com" or host.endswith(".openai.com")


_OPENAI_REASONING_MODEL_RE = re.compile(r"(?:^|[/:_-])(?:o1|o3|o4|gpt-5)(?:$|[._:-])")


def _is_openai_reasoning_model(cfg: dict[str, Any], model_id: str) -> bool:
    if not _is_openai_api(cfg):
        return False
    mid = str(model_id or "").strip().lower()
    return bool(_OPENAI_REASONING_MODEL_RE.search(mid))


def _fetch_and_cache_models(active_url: str, api_key: str, *, timeout: float = 3.0) -> list[str]:
    req = urllib.request.Request(
        _v1_url(active_url, "/models"),
        headers=_llm_headers(api_key),
        method="GET",
    )
    with _safe_urlopen(req, timeout=timeout) as resp:
        mdata = json.loads(_read_bounded_bytes(resp).decode("utf-8", errors="replace"))
    return _cache_models_payload(active_url, mdata)


def _resolve_model_name(cfg: dict[str, Any]) -> str:
    chosen = str(cfg.get("model") or "").strip()
    if chosen:
        return chosen
    url = str(cfg.get("llm_url") or "").rstrip("/")
    with _llm_cache_lock:
        cached = list(_discovered_models_cache.get(url) or [])
    if cached:
        return cached[0]
    try:
        ids = _fetch_and_cache_models(url, str(cfg.get("api_key") or ""), timeout=2.0)
        if ids:
            return ids[0]
    except urllib.error.HTTPError as e:
        e.close()
    except Exception:
        pass
    return "default"


def _normalize_effort(effort: Any, enable_thinking: bool) -> str:
    norm = (str(effort or "") or ("medium" if enable_thinking else "off")).strip().lower()
    if norm not in _VALID_EFFORT_LEVELS:
        norm = "medium" if enable_thinking else "off"
    return norm


def _resolve_story_reasoning_effort(
    settings: StorySettings,
    cfg: dict[str, Any],
    *,
    model_id: str | None = None,
) -> tuple[str, bool]:
    active_url = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
    eff = _normalize_effort(settings.reasoning_effort, settings.enable_thinking)
    resolved_model = model_id if model_id is not None else _resolve_model_name(cfg)
    eff = _resolve_supported_effort(eff, active_url, model_id=resolved_model)
    return eff, eff != "off"


_DEFAULT_EFFORT_LEVELS: list[str] = ["off", "low", "medium", "high", "xhigh"]
_CANONICAL_EFFORT_ORDER: list[str] = ["off", "minimal", "low", "medium", "high", "xhigh", "max"]
_VALID_EFFORT_LEVELS: set[str] = set(_CANONICAL_EFFORT_ORDER) | {"on"}

_THINKING_HEADROOM: dict[str, int] = THINKING_HEADROOM


def _resolve_supported_effort(
    effort: str,
    active_url: str,
    model_id: str | None = None,
) -> str:
    """Coerce an effort level to the closest supported level cached for active_url or inferred from model_id."""
    if effort == "off":
        return "off"
    with _llm_cache_lock:
        levels = _discovered_thinking_levels_cache.get(active_url.rstrip("/"))
        levels = list(levels) if levels else None
    if not levels and model_id:
        inferred_mode = _infer_thinking_mode_from_model(model_id)
        levels = _infer_thinking_levels_from_model(model_id, inferred_mode)
    if not levels or effort in levels:
        return effort
    non_off = [lvl for lvl in levels if lvl != "off"]
    if not non_off:
        return "off"
    order_idx = {lvl: i for i, lvl in enumerate(_CANONICAL_EFFORT_ORDER)}
    target_idx = order_idx.get(effort, order_idx["medium"])
    return min(non_off, key=lambda lvl: (abs(order_idx.get(lvl, target_idx) - target_idx), order_idx.get(lvl, 999)))


def _effective_upstream_max_tokens(
    max_tokens: int,
    effort: str,
    *,
    available_context_tokens: int | None = None,
    thinking_max_tokens: int | None = None,
    ctx_limit: int | None = None,
) -> int:
    """Reserve extra upstream max_tokens for thinking so reasoning does not eat output budget."""
    eff = (effort or "off").strip().lower()
    if eff == "off":
        return max_tokens
    headroom = compute_thinking_headroom(
        max_tokens,
        eff,
        thinking_max_tokens=thinking_max_tokens,
        ctx_limit=ctx_limit,
    )
    upstream = max_tokens + headroom
    if available_context_tokens is not None:
        upstream = min(upstream, max(max_tokens, available_context_tokens))
    return upstream


def _build_chat_payload(
    cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    *,
    stream: bool,
    temperature: float = 0.85,
    max_tokens: int | None = 320,
    top_p: float | None = None,
    top_k: int | None = None,
    repeat_penalty: float | None = None,
    presence_penalty: float | None = None,
    frequency_penalty: float | None = None,
    enable_thinking: bool = False,
    reasoning_effort: str = "off",
    available_context_tokens: int | None = None,
    exact_max_tokens: bool = False,
    reasoning_budget_tokens: int | None = None,
    allow_assistant_prefill: bool = True,
    response_format: dict[str, Any] | None = None,
    id_slot: int | None = None,
) -> dict[str, Any]:
    effort = _normalize_effort(reasoning_effort, enable_thinking)
    thinking_on = effort != "off"
    model_id = _resolve_model_name(cfg)
    openai_reasoning = _is_openai_reasoning_model(cfg, model_id)
    payload: dict[str, Any] = {
        "model": model_id,
        "messages": messages,
        "stream": stream,
    }
    if response_format is not None:
        payload["response_format"] = response_format
    if not openai_reasoning:
        payload["temperature"] = temperature
    if max_tokens is not None:
        effective_max = (
            max_tokens
            if exact_max_tokens
            else _effective_upstream_max_tokens(
                max_tokens,
                effort,
                available_context_tokens=available_context_tokens,
            )
        )
        if openai_reasoning:
            payload["max_completion_tokens"] = effective_max
        else:
            payload["max_tokens"] = effective_max
    if not openai_reasoning:
        if top_p is not None:
            payload["top_p"] = top_p
        if presence_penalty is not None:
            payload["presence_penalty"] = presence_penalty
        if frequency_penalty is not None:
            payload["frequency_penalty"] = frequency_penalty
    if _is_llama_cpp(cfg):
        payload["cache_prompt"] = True
        if id_slot is not None and id_slot >= 0:
            payload["id_slot"] = int(id_slot)
        if top_k is not None:
            payload["top_k"] = top_k
        if repeat_penalty is not None:
            payload["repeat_penalty"] = repeat_penalty
        payload["chat_template_kwargs"] = {"enable_thinking": thinking_on}
        if thinking_on:
            if effort != "on":
                payload["reasoning_effort"] = effort
            payload["reasoning_budget_tokens"] = (
                reasoning_budget_tokens if reasoning_budget_tokens is not None else -1
            )
        else:
            payload["reasoning_effort"] = "none"
    elif thinking_on:
        if _is_openrouter(cfg):
            if reasoning_budget_tokens is not None:
                payload["reasoning"] = {"max_tokens": reasoning_budget_tokens}
            elif effort == "on":
                payload["reasoning"] = {"enabled": True}
            else:
                payload["reasoning"] = {"effort": effort}
        else:
            if effort == "on":
                payload["enable_thinking"] = True
            else:
                payload["reasoning_effort"] = effort
    elif _is_openrouter(cfg):
        payload["reasoning"] = {"enabled": False}
    elif openai_reasoning:
        payload["reasoning_effort"] = "none"
    return payload


APP_HOST = os.environ.get("HOST", "127.0.0.1")
APP_PORT = int(os.environ.get("PORT", "7860"))

_story_locks: dict[str, list[Any]] = {}
_story_locks_guard = threading.Lock()
_maintenance_lock = threading.Lock()
_maintenance_inflight: set[str] = set()
_maintenance_pending: set[str] = set()
_url_import_semaphore = threading.BoundedSemaphore(
    max(1, int(os.environ.get("MAX_CONCURRENT_URL_IMPORTS", "2") or 2))
)
_auto_tag_semaphore = threading.BoundedSemaphore(2)
_upload_semaphore = threading.BoundedSemaphore(
    max(1, int(os.environ.get("MAX_CONCURRENT_UPLOADS", "4") or 4))
)
_chronicle_wait_sem = threading.BoundedSemaphore(
    max(2, int(os.environ.get("MAX_CONCURRENT_CHRONICLE_WAITS", "8") or 8))
)
_CHRONICLE_WAIT_MAX_SECONDS = 5.0
_embed_semaphore = threading.BoundedSemaphore(
    max(1, int(os.environ.get("MAX_CONCURRENT_EMBEDS", "4") or 4))
)
MAX_CONCURRENT_GENERATIONS = max(2, int(os.environ.get("MAX_CONCURRENT_GENERATIONS", "16") or 16))
_generation_jobs_sem = threading.BoundedSemaphore(MAX_CONCURRENT_GENERATIONS)
_upload_quota_lock = threading.Lock()
MAX_JSON_BODY_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_JSON_BODY_BYTES = 21 * 1024 * 1024
MAX_UPLOADS_TOTAL_BYTES = max(
    1024 * 1024,
    int(os.environ.get("MAX_UPLOADS_TOTAL_BYTES", str(500 * 1024 * 1024)) or (500 * 1024 * 1024)),
)
MIN_AUTH_TOKEN_LEN = 24
_MAX_GENERATION_JOB_EVENTS = max(
    100, int(os.environ.get("MAX_GENERATION_JOB_EVENTS", "10000") or 10000)
)


class _SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window rate limiter with bounded key table."""

    def __init__(self, max_events: int, window_seconds: float, max_keys: int = 2048) -> None:
        self.max_events = max(1, int(max_events))
        self.window_seconds = max(1.0, float(window_seconds))
        self.max_keys = max(64, int(max_keys))
        self._lock = threading.Lock()
        self._buckets: dict[str, collections.deque[float]] = {}

    def _prune_locked(self, now: float) -> None:
        cutoff = now - self.window_seconds
        stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
        for k in stale:
            self._buckets.pop(k, None)
        while len(self._buckets) > self.max_keys:
            oldest_key = next(iter(self._buckets))
            self._buckets.pop(oldest_key, None)

    def is_limited(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._buckets.get(key)
            if not dq:
                return False
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                self._buckets.pop(key, None)
                return False
            return len(dq) >= self.max_events

    def record(self, key: str) -> bool:
        """Record an event and return True if the key is now rate-limited."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._buckets) >= self.max_keys and key not in self._buckets:
                self._prune_locked(now)
            dq = self._buckets.get(key)
            if dq is None:
                dq = collections.deque()
                self._buckets[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            dq.append(now)
            return len(dq) > self.max_events

    def allow(self, key: str) -> bool:
        """Consume one slot if within limit; return False when rate-limited."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._buckets) >= self.max_keys and key not in self._buckets:
                self._prune_locked(now)
            dq = self._buckets.get(key)
            if dq is None:
                dq = collections.deque()
                self._buckets[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_events:
                return False
            dq.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_auth_fail_limiter = _SlidingWindowRateLimiter(max_events=20, window_seconds=60.0)
_script_test_limiter = _SlidingWindowRateLimiter(max_events=30, window_seconds=60.0)
STREAM_TOTAL_DEADLINE_SECONDS = max(
    30.0, float(os.environ.get("LLM_STREAM_DEADLINE_SECONDS", "600") or 600)
)
_ONESHOT_RETRY_STATUSES: frozenset[int] = frozenset({429, 502, 503, 504})
_ONESHOT_MAX_RETRIES: int = 2
_ONESHOT_RETRY_BASE_DELAY: float = 0.5

_GENERATION_JOB_TTL_SECONDS = 120.0


class _GenerationJob:
    """In-memory event buffer for a single background story generation."""

    def __init__(self, story_id: str) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.story_id = story_id
        self.cond = threading.Condition()
        self.events: list[tuple[str, dict[str, Any]]] = []
        self._event_offset: int = 0
        self.done = False
        self.cancel_event = threading.Event()
        self._active_sock_lock = threading.Lock()
        self._active_sock: Any = None
        self.finished_at: float | None = None
        self._sem_acquired: bool = False

    def register_socket(self, sock: Any) -> None:
        with self._active_sock_lock:
            if self.cancel_event.is_set():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass
                raise OSError("Generation cancelled")
            self._active_sock = sock

    def clear_socket(self) -> None:
        with self._active_sock_lock:
            self._active_sock = None

    def cancel(self) -> None:
        self.cancel_event.set()
        with self._active_sock_lock:
            sock = self._active_sock
            self._active_sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def emit(self, event_name: str, payload: dict[str, Any]) -> None:
        with self.cond:
            self.events.append((event_name, payload))
            if len(self.events) > _MAX_GENERATION_JOB_EVENTS:
                drop = len(self.events) - _MAX_GENERATION_JOB_EVENTS
                del self.events[:drop]
                self._event_offset += drop
            self.cond.notify_all()

    def slice_events(self, cursor: int) -> tuple[list[tuple[str, dict[str, Any]]], int]:
        start = max(0, cursor - self._event_offset)
        batch = list(self.events[start:])
        return batch, self._event_offset + len(self.events)

    def finish(self) -> None:
        release_sem = False
        with self.cond:
            if not self.done:
                self.done = True
                self.finished_at = time.time()
            if self._sem_acquired:
                self._sem_acquired = False
                release_sem = True
            self.cond.notify_all()
        if release_sem:
            _generation_jobs_sem.release()


class _ChronicleCancelHandle:
    """Thread-local socket cancellation handle for in-flight Chronicle LLM calls."""

    def __init__(self) -> None:
        self.cancel_event = threading.Event()
        self._lock = threading.Lock()
        self._active_sock: Any = None

    def register_socket(self, sock: Any) -> None:
        with self._lock:
            if self.cancel_event.is_set():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass
                raise OSError("Chronicle update cancelled")
            self._active_sock = sock

    def clear_socket(self) -> None:
        with self._lock:
            self._active_sock = None

    def cancel(self) -> None:
        self.cancel_event.set()
        with self._lock:
            sock = self._active_sock
            self._active_sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


_generation_jobs_lock = threading.Lock()
_generation_jobs: dict[str, _GenerationJob] = {}


def _prune_generation_jobs_locked(now: float) -> None:
    expired = [
        sid
        for sid, job in _generation_jobs.items()
        if job.done and job.finished_at is not None and (now - job.finished_at) >= _GENERATION_JOB_TTL_SECONDS
    ]
    for sid in expired:
        _generation_jobs.pop(sid, None)


def _get_generation_job(story_id: str, include_recent_finished: bool = False) -> _GenerationJob | None:
    now = time.time()
    with _generation_jobs_lock:
        _prune_generation_jobs_locked(now)
        job = _generation_jobs.get(story_id)
        if job is None:
            return None
        if not job.done:
            return job
        if (
            include_recent_finished
            and job.finished_at is not None
            and (now - job.finished_at) < _GENERATION_JOB_TTL_SECONDS
        ):
            return job
        return None


def _is_story_generating(story_id: str) -> bool:
    return _get_generation_job(story_id, include_recent_finished=False) is not None


def _reserve_generation_job(story_id: str) -> _GenerationJob | None:
    now = time.time()
    with _generation_jobs_lock:
        _prune_generation_jobs_locked(now)
        existing = _generation_jobs.get(story_id)
        if existing is not None and not existing.done:
            return None
        job = _GenerationJob(story_id)
        _generation_jobs[story_id] = job
        return job


def _can_run_chronicle_concurrently() -> bool:
    """True when Chronicle uses a separate endpoint or llama-server has >= 2 parallel slots."""
    main_cfg = _active_endpoint()
    ch_cfg = _chronicle_endpoint()
    main_url = str(main_cfg.get("llm_url") or LLM_URL).rstrip("/")
    ch_url = str(ch_cfg.get("llm_url") or LLM_URL).rstrip("/")
    if ch_url and ch_url != main_url:
        return True
    return _is_llama_cpp(main_cfg) and _probe_llama_slot_count(main_cfg) >= 2


def _reserve_generation_job_for_stream(story_id: str) -> tuple[_GenerationJob | None, str]:
    allow_concurrent: bool | None = None
    while True:
        with _chronicle_lock:
            ch_busy = story_id in _chronicle_inflight
        if ch_busy and allow_concurrent is None:
            allow_concurrent = _can_run_chronicle_concurrently()
        now = time.time()
        with _generation_jobs_lock:
            with _chronicle_lock:
                if story_id in _chronicle_inflight:
                    if allow_concurrent is None:
                        need_eval = True
                    elif not allow_concurrent:
                        return None, "chronicle"
                    else:
                        need_eval = False
                else:
                    need_eval = False
                if not need_eval:
                    _prune_generation_jobs_locked(now)
                    existing = _generation_jobs.get(story_id)
                    if existing is not None and not existing.done:
                        return None, "generating"
                    if not _generation_jobs_sem.acquire(blocking=False):
                        return None, "capacity"
                    job = _GenerationJob(story_id)
                    job._sem_acquired = True
                    _generation_jobs[story_id] = job
                    return job, ""
        allow_concurrent = _can_run_chronicle_concurrently()


def _preceding_user_text(story: Story, ai_seg_id: str) -> str:
    segs = story.segments or []
    idx = next((i for i in range(len(segs) - 1, -1, -1) if segs[i].id == ai_seg_id), -1)
    if idx <= 0:
        return ""
    for j in range(idx - 1, -1, -1):
        seg = segs[j]
        if seg.kind == "ai":
            break
        if seg.kind in ("do", "say", "story") and seg.text.strip():
            return seg.text
    return ""


def _release_generation_job(story_id: str, job: _GenerationJob) -> None:
    job.finish()
    with _generation_jobs_lock:
        if _generation_jobs.get(story_id) is job:
            _generation_jobs.pop(story_id, None)


def get_story_lock(story_id: str) -> _KeyedLockHandle:
    return _KeyedLockHandle(
        _story_locks,
        _story_locks_guard,
        story_id,
        lock_factory=threading.Lock,
    )


def _infer_thinking_mode_from_model(
    model_id: str | None,
    supported_params: list[str] | None = None,
) -> str:
    """Classify a model's reasoning control: 'effort' (stepped), 'toggle' (on/off), or 'none'."""
    if supported_params:
        params_lower = {str(p).lower() for p in supported_params}
        if "reasoning_effort" in params_lower or "reasoning" in params_lower:
            return "effort"
    mid = str(model_id or "").strip().lower()
    if not mid:
        return "none"
    effort_markers = (
        "gpt-oss",
        "o1",
        "o3",
        "o4",
        "gpt-5",
        "grok-3-mini",
        "grok-4",
        "claude-3-7",
        "claude-3.7",
        "claude-4",
        "claude-sonnet-4",
        "claude-opus-4",
        "claude-haiku-4",
        "gemini-2.5",
        "gemini-3",
        "gemini-4",
        "qwen4",
        "qwen-4",
    )
    if any(m in mid for m in effort_markers):
        return "effort"
    toggle_markers = (
        "gemma-4",
        "gemma4",
        "qwen3",
        "qwen-3",
        "qwen3.5",
        "qwq",
        "deepseek-r1",
        "deepseek-reasoner",
        "smollm3",
        "glm-4",
    )
    if any(m in mid for m in toggle_markers):
        return "toggle"
    return "none"


def _infer_thinking_levels_from_model(model_id: str | None, thinking_mode: str) -> list[str]:
    """Infer supported reasoning effort levels for non-llama.cpp / cloud models."""
    if thinking_mode == "toggle":
        return ["off", "on"]
    if thinking_mode != "effort":
        return []
    mid = str(model_id or "").strip().lower()
    if "qwen4" in mid or "qwen-4" in mid:
        return ["off", "low", "high", "xhigh"]
    if any(m in mid for m in ("o1", "o3", "o4")):
        return ["off", "low", "medium", "high"]
    return list(_DEFAULT_EFFORT_LEVELS)


def _probe_llama_props(active_url: str, api_key: str) -> tuple[int | None, str | None, list[str] | None]:
    """Query llama.cpp /props (and fallback /slots) for context limit, thinking mode, and supported effort levels."""
    base = active_url.rstrip("/")
    root = _llama_root_url(base)
    headers = _llm_headers(api_key)
    found_ctx: int | None = None
    found_thinking: str | None = None
    found_levels: list[str] | None = None
    for path in ("/props", "/slots"):
        try:
            req = urllib.request.Request(f"{root}{path}", headers=headers, method="GET")
            with _safe_urlopen(req, timeout=1.5) as resp:
                data = json.loads(_read_bounded_bytes(resp).decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            e.close()
            continue
        except Exception:
            continue
        n_ctx: Any = None
        if isinstance(data, dict):
            dgs = data.get("default_generation_settings")
            if isinstance(dgs, dict):
                n_ctx = dgs.get("n_ctx")
            if n_ctx is None:
                n_ctx = data.get("n_ctx")
            if path == "/props" and found_thinking is None:
                caps = data.get("chat_template_caps")
                tmpl = str(data.get("chat_template") or "")
                if isinstance(caps, dict) and caps.get("supports_reasoning_effort"):
                    found_thinking = "effort"
                    raw_levels = caps.get("reasoning_effort_levels")
                    raw_rejected = caps.get("reasoning_effort_rejected")
                    if isinstance(raw_levels, list) and raw_levels:
                        seen: set[str] = set()
                        parsed_levels: list[str] = []
                        for item in raw_levels:
                            lvl = str(item or "").strip().lower()
                            if lvl and lvl not in ("off", "none") and lvl not in seen:
                                seen.add(lvl)
                                parsed_levels.append(lvl)
                        found_levels = ["off"] + parsed_levels if parsed_levels else list(_DEFAULT_EFFORT_LEVELS)
                    elif isinstance(raw_rejected, list):
                        rejected = {str(x or "").strip().lower() for x in raw_rejected}
                        filtered = [lvl for lvl in _DEFAULT_EFFORT_LEVELS[1:] if lvl not in rejected]
                        found_levels = ["off"] + (filtered or _DEFAULT_EFFORT_LEVELS[1:])
                    else:
                        found_levels = list(_DEFAULT_EFFORT_LEVELS)
                elif "enable_thinking" in tmpl:
                    found_thinking = "toggle"
                elif caps is not None or tmpl:
                    found_thinking = "none"
        elif isinstance(data, list) and data and isinstance(data[0], dict):
            n_ctx = data[0].get("n_ctx")
        if found_ctx is None and isinstance(n_ctx, (int, float)) and int(n_ctx) >= 1024:
            found_ctx = int(n_ctx)
            with _llm_cache_lock:
                _discovered_max_ctx_cache[base] = found_ctx
        if found_ctx is not None and (found_thinking is not None or path != "/props"):
            break
    if found_thinking is not None:
        with _llm_cache_lock:
            if found_thinking == "effort" and found_levels is not None:
                _discovered_thinking_levels_cache[base] = list(found_levels)
            else:
                _discovered_thinking_levels_cache.pop(base, None)
    return found_ctx, found_thinking, found_levels


def _should_probe_health(parsed: urllib.parse.ParseResult, cfg: dict[str, Any]) -> bool:
    return parsed.scheme != "https" and str(cfg.get("provider_type") or "auto") != "openai_compat"


def _extract_model_max_context(model_obj: dict[str, Any]) -> int | None:
    """Extract per-model max context length from an OpenAI-compat /v1/models entry."""
    if not isinstance(model_obj, dict):
        return None
    candidates: list[Any] = [
        model_obj.get("context_length"),
        model_obj.get("max_model_len"),
        model_obj.get("max_context_length"),
        model_obj.get("input_token_limit"),
        model_obj.get("context_window"),
    ]
    top_prov = model_obj.get("top_provider")
    if isinstance(top_prov, dict):
        candidates.append(top_prov.get("context_length"))
    meta = model_obj.get("meta")
    if isinstance(meta, dict):
        candidates.append(meta.get("n_ctx"))
        candidates.append(meta.get("n_ctx_train"))
    for val in candidates:
        if isinstance(val, (int, float)) and int(val) >= 1024:
            return int(val)
    return None


def _cache_models_payload(active_url: str, mdata: Any) -> list[str]:
    """Parse /v1/models JSON, caching model IDs, context lengths, and thinking modes."""
    base = active_url.rstrip("/")
    models: list[str] = []
    ctx_map: dict[str, int] = {}
    think_map: dict[str, str] = {}
    items = mdata.get("data") if isinstance(mdata, dict) else None
    if isinstance(items, list):
        for m in items:
            if not isinstance(m, dict) or not m.get("id"):
                continue
            mid = str(m["id"])
            models.append(mid)
            ctx = _extract_model_max_context(m)
            if ctx is not None:
                ctx_map[mid] = ctx
            supp = m.get("supported_parameters")
            think_map[mid] = _infer_thinking_mode_from_model(
                mid, supp if isinstance(supp, list) else None
            )
    with _llm_cache_lock:
        _discovered_models_cache[base] = list(models)
        if ctx_map:
            _discovered_model_max_ctx[base] = ctx_map
        else:
            _discovered_model_max_ctx.pop(base, None)
        if think_map:
            _discovered_model_thinking_cache[base] = think_map
        else:
            _discovered_model_thinking_cache.pop(base, None)
    return models


def get_effective_max_context() -> int | None:
    """Return the active LLM's current max context length (llama.cpp /props or /v1/models)."""
    cfg = _active_endpoint()
    active_url = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
    with _llm_cache_lock:
        cached = _discovered_max_ctx_cache.get(active_url)
    if cached is not None:
        return cached
    parsed = urllib.parse.urlparse(active_url)
    if _should_probe_health(parsed, cfg):
        llama_ctx = _probe_llama_props(active_url, str(cfg.get("api_key") or ""))[0]
        if llama_ctx is not None:
            return llama_ctx
    # Fallback to per-model context length discovered from /v1/models (OpenRouter, vLLM, etc.)
    with _llm_cache_lock:
        model_map = dict(_discovered_model_max_ctx.get(active_url) or {})
        discovered = list(_discovered_models_cache.get(active_url) or [])
    if model_map:
        chosen = str(cfg.get("model") or "").strip()
        if chosen and chosen in model_map:
            return model_map[chosen]
        if discovered and discovered[0] in model_map:
            return model_map[discovered[0]]
    return None


def check_llm_status() -> dict[str, Any]:
    cfg = _active_endpoint()
    active_url = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
    api_key = str(cfg.get("api_key") or "")
    parsed = urllib.parse.urlparse(active_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    status_info: dict[str, Any] = {
        "url": active_url,
        "state": "offline",
        "model": cfg.get("model") or None,
        "available_models": [],
        "max_context": None,
        "max_context_source": None,
        "thinking_mode": "none",
        "thinking_levels": [],
        "detail": "Server not reachable",
        "config": public_endpoint_config(cfg),
    }

    # Skip llama-server-specific /health probe for remote/explicit OpenAI-compat URLs
    probe_health = _should_probe_health(parsed, cfg)
    if probe_health:
        try:
            req = urllib.request.Request(f"{active_url}/health", method="GET")
            with _safe_urlopen(req, timeout=1.5) as resp:
                body = _read_bounded_bytes(resp, _MAX_UPSTREAM_ERROR_BYTES).decode("utf-8", errors="replace")
                data = json.loads(body) if body.strip() else {}
                if not isinstance(data, dict):
                    data = {}
                status_val = data.get("status", "ok")
                if "status" in data:
                    with _llm_cache_lock:
                        _detected_llama_urls.add(active_url)
                if resp.status == 200 and status_val == "ok":
                    status_info["state"] = "ready"
                    status_info["detail"] = "Model loaded and ready"
                elif status_val == "loading model":
                    status_info["state"] = "loading"
                    status_info["detail"] = "Loading model into VRAM/RAM..."
                else:
                    status_info["state"] = str(status_val)
                    status_info["detail"] = "Upstream returned unexpected status"
        except urllib.error.HTTPError as e:
            with e:
                _ = _read_bounded_bytes(e, _MAX_UPSTREAM_ERROR_BYTES)
            if e.code == 503:
                status_info["state"] = "loading"
                status_info["detail"] = "Loading model into VRAM/RAM..."
            elif e.code != 404:
                _log_server_error("check_llm_status /health", e)
                status_info["state"] = "error"
                status_info["detail"] = f"Upstream returned HTTP {e.code}"
                return status_info
        except Exception as e:
            reason = e.reason if isinstance(e, urllib.error.URLError) else e
            if not (isinstance(reason, ConnectionRefusedError) or getattr(reason, "errno", None) == 111):
                _log_server_error("check_llm_status /health", e)
            status_info["detail"] = "Endpoint unreachable"
            return status_info

    # Query /v1/models (works for llama-server, Ollama, LM Studio, vLLM, OpenRouter, OpenAI, etc.)
    try:
        models = _fetch_and_cache_models(active_url, api_key, timeout=3.0)
        status_info["available_models"] = models[:100]
        if status_info["state"] == "offline":
            status_info["state"] = "ready"
            status_info["detail"] = "Endpoint connected"
        if not status_info["model"] and models:
            status_info["model"] = models[0]
    except urllib.error.HTTPError as e:
        with e:
            if status_info["state"] == "offline":
                _ = _read_bounded_bytes(e, _MAX_UPSTREAM_ERROR_BYTES)
                if e.code in (401, 403):
                    status_info["state"] = "error"
                    status_info["detail"] = f"Authentication failed (HTTP {e.code})"
                elif e.code == 404 and cfg.get("model"):
                    # Some minimal OpenAI-compatible proxies omit /v1/models
                    status_info["state"] = "ready"
                    status_info["detail"] = "Configured endpoint (model list unavailable)"
                else:
                    _log_server_error("check_llm_status /v1/models", e)
                    status_info["state"] = "error"
                    status_info["detail"] = f"Upstream returned HTTP {e.code}"
    except Exception as e:
        if status_info["state"] == "offline":
            _log_server_error("check_llm_status /v1/models", e)
            status_info["detail"] = "Endpoint unreachable"

    if status_info["state"] == "ready":
        active_model = str(status_info.get("model") or "").strip()
        llama_thinking: str | None = None
        llama_levels: list[str] | None = None
        with _llm_cache_lock:
            is_detected_llama = active_url in _detected_llama_urls
        if probe_health or is_detected_llama:
            llama_ctx, llama_thinking, llama_levels = _probe_llama_props(active_url, api_key)
            if llama_ctx is not None:
                status_info["max_context"] = llama_ctx
                status_info["max_context_source"] = "llama.cpp"
        if status_info["max_context"] is None:
            with _llm_cache_lock:
                model_map = dict(_discovered_model_max_ctx.get(active_url) or {})
            if active_model and active_model in model_map:
                status_info["max_context"] = model_map[active_model]
                status_info["max_context_source"] = "model"
        if llama_thinking is not None:
            status_info["thinking_mode"] = llama_thinking
        else:
            with _llm_cache_lock:
                tmap = dict(_discovered_model_thinking_cache.get(active_url) or {})
            if active_model and active_model in tmap:
                status_info["thinking_mode"] = tmap[active_model]
            else:
                status_info["thinking_mode"] = _infer_thinking_mode_from_model(active_model)
        if status_info["thinking_mode"] == "effort":
            resolved_levels = (
                list(llama_levels)
                if llama_levels
                else _infer_thinking_levels_from_model(active_model, "effort")
            )
            status_info["thinking_levels"] = resolved_levels
            with _llm_cache_lock:
                _discovered_thinking_levels_cache[active_url] = list(resolved_levels)
        elif status_info["thinking_mode"] == "toggle":
            status_info["thinking_levels"] = ["off", "on"]
            with _llm_cache_lock:
                _discovered_thinking_levels_cache.pop(active_url, None)
        else:
            status_info["thinking_levels"] = []
            with _llm_cache_lock:
                _discovered_thinking_levels_cache.pop(active_url, None)
    else:
        _clear_llm_caches(active_url)

    return status_info


class RPGHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    allowed_hosts: set[str] | None = None
    max_concurrent_requests: int = max(8, int(os.environ.get("MAX_CONCURRENT_REQUESTS", "64") or 64))
    max_concurrent_sse: int = max(4, int(os.environ.get("MAX_CONCURRENT_SSE", "16") or 16))

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._request_sem = threading.BoundedSemaphore(self.max_concurrent_requests)
        self._sse_sem = threading.BoundedSemaphore(self.max_concurrent_sse)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._request_sem.acquire(blocking=False):
            try:
                body = b'{"error": "Server busy"}'
                resp = (
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Type: application/json; charset=utf-8\r\n"
                    b"X-Content-Type-Options: nosniff\r\n"
                    b"X-Frame-Options: DENY\r\n"
                    b"Referrer-Policy: no-referrer\r\n"
                    b"Cache-Control: no-store\r\n"
                    b"Connection: close\r\n"
                    + f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
                    + body
                )
                request.sendall(resp)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._request_sem.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_sem.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Clients disconnecting mid-request (page reloads, closed tabs, phone
        # sleeping, browser pre-connect sockets) is routine, not a server bug.
        # socketserver otherwise dumps a full traceback for every occurrence.
        exc = sys.exc_info()[1]
        if isinstance(
            exc,
            (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError),
        ):
            return
        super().handle_error(request, client_address)


class _PayloadTooLargeError(ValueError):
    pass


class _UnsupportedTransferEncodingError(ValueError):
    pass


class _RequestTimeoutError(TimeoutError):
    pass


class RPGRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # Don't keep idle keep-alive connections open forever; browsers (especially
    # mobile ones over Tailscale) open speculative sockets and drop them.
    timeout = 30

    def log_message(self, format: str, *args: Any) -> None:
        # Keep terminal output clean; log errors or API calls concisely.
        pass

    @staticmethod
    def _parse_host_header(raw_host: str) -> str | None:
        host_val = (raw_host or "").strip()
        if not host_val or any(ch in host_val for ch in " \t\r\n/@?#\\"):
            return None
        try:
            parsed = urllib.parse.urlsplit(f"http://{host_val}")
            _ = parsed.port
        except ValueError:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        if parsed.path or parsed.query or parsed.fragment:
            return None
        hostname = (parsed.hostname or "").strip().lower().rstrip(".")
        return hostname or None

    def _get_allowed_hosts(self) -> tuple[set[str], bool]:
        allowed: set[str] = {"127.0.0.1", "localhost", "::1"}
        server_allowed = getattr(self.server, "allowed_hosts", None)
        if server_allowed:
            for item in server_allowed:
                norm = str(item or "").strip().strip("[]").lower().rstrip(".")
                if norm:
                    allowed.add(norm)
        bound_host = ""
        server_addr = getattr(self.server, "server_address", None)
        if isinstance(server_addr, tuple) and server_addr:
            bound_host = str(server_addr[0] or "").strip().strip("[]").lower().rstrip(".")
            if bound_host and bound_host not in {"0.0.0.0", "::"}:
                allowed.add(bound_host)
        env_allowed_raw = os.environ.get("ALLOWED_HOSTS", "").strip()
        if env_allowed_raw:
            for entry in env_allowed_raw.split(","):
                parsed = self._parse_host_header(entry)
                if parsed:
                    allowed.add(parsed)
        allow_ip_literals = bound_host in {"0.0.0.0", "::", ""} and not env_allowed_raw
        return allowed, allow_ip_literals

    def _check_host(self) -> bool:
        raw_host = (self.headers.get("Host") or "").strip()
        hostname = self._parse_host_header(raw_host)
        if not hostname:
            self._send_error_json(403, "Host not allowed")
            return False
        allowed, allow_ip_literals = self._get_allowed_hosts()
        if hostname in allowed:
            return True
        if allow_ip_literals:
            try:
                ipaddress.ip_address(hostname.split("%", 1)[0])
                return True
            except ValueError:
                pass
        self._send_error_json(403, "Host not allowed")
        return False

    def _check_origin_and_fetch_site(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            origin_netloc = urllib.parse.urlparse(origin).netloc.lower()
            host_hdr = (self.headers.get("Host") or "").strip().lower()
            if not origin_netloc or origin_netloc != host_hdr:
                self._send_error_json(403, "Cross-origin request blocked")
                return False

        sec_fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            self._send_error_json(403, "Cross-site request blocked")
            return False
        return True

    @staticmethod
    def _auth_cookie_value(expected_token: str) -> str:
        return hmac.new(
            expected_token.encode("utf-8"),
            b"app_auth_session_v1",
            hashlib.sha256,
        ).hexdigest()

    def _has_valid_auth_cookie(self, expected_token: str) -> bool:
        raw_cookie = self.headers.get("Cookie") or ""
        if not raw_cookie:
            return False
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(raw_cookie)
        except http.cookies.CookieError:
            return False
        morsel = jar.get("app_auth")
        if morsel is None:
            return False
        expected_cookie = self._auth_cookie_value(expected_token)
        return hmac.compare_digest(morsel.value.encode("utf-8"), expected_cookie.encode("utf-8"))

    def _client_ip(self) -> str:
        addr = getattr(self, "client_address", None)
        if isinstance(addr, tuple) and addr:
            return str(addr[0])
        return "unknown"

    def _check_auth(self, path: str) -> bool:
        expected_token = os.environ.get("APP_AUTH_TOKEN", "").strip()
        if expected_token and path.startswith("/api/"):
            if self.command == "POST" and path in ("/api/auth/login", "/api/auth/logout"):
                return True
            client_ip = self._client_ip()
            if _auth_fail_limiter.is_limited(client_ip):
                self._send_error_json(429, "Too many failed authentication attempts; try again later")
                return False
            auth_hdr = (self.headers.get("Authorization") or "").strip()
            expected_hdr = f"Bearer {expected_token}"
            if hmac.compare_digest(auth_hdr.encode("utf-8"), expected_hdr.encode("utf-8")):
                return True
            if self._has_valid_auth_cookie(expected_token):
                return True
            _auth_fail_limiter.record(client_ip)
            self._send_error_json(401, "Unauthorized")
            return False
        return True

    def _check_csrf_and_auth(self) -> bool:
        if not self._check_host():
            return False

        if not self._check_origin_and_fetch_site():
            return False

        if self.headers.get("Transfer-Encoding"):
            self._send_error_json(501, "Transfer-Encoding is not supported")
            return False

        cl_headers = self.headers.get_all("Content-Length") or []
        if len(cl_headers) > 1:
            self._send_error_json(400, "Multiple Content-Length headers are not allowed")
            return False
        has_body = False
        if len(cl_headers) == 1:
            raw_len = str(cl_headers[0]).strip()
            if not re.fullmatch(r"[0-9]+", raw_len):
                self._send_error_json(400, "Invalid Content-Length header")
                return False
            has_body = int(raw_len) > 0
        if has_body:
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                self._send_error_json(415, "Content-Type must be application/json")
                return False

        parsed_path = urllib.parse.urlparse(self.path).path
        return self._check_auth(parsed_path)

    def _read_json_body(self, *, allow_list: bool = False, max_bytes: int = MAX_JSON_BODY_BYTES) -> Any:
        if self.headers.get("Transfer-Encoding"):
            raise _UnsupportedTransferEncodingError("Transfer-Encoding is not supported")
        cl_headers = self.headers.get_all("Content-Length") or []
        if len(cl_headers) > 1:
            raise ValueError("Multiple Content-Length headers are not allowed")
        if not cl_headers:
            length = 0
        else:
            raw_len = str(cl_headers[0]).strip()
            if not re.fullmatch(r"[0-9]+", raw_len):
                raise ValueError("Invalid Content-Length header")
            length = int(raw_len)
        if length > max_bytes:
            raise _PayloadTooLargeError("Request body too large")
        if length == 0:
            return {}

        chunks: list[bytes] = []
        remaining_bytes = length
        deadline = time.monotonic() + REQUEST_BODY_TIMEOUT_SECONDS
        conn = getattr(self, "connection", None)
        orig_timeout = conn.gettimeout() if (conn is not None and hasattr(conn, "gettimeout")) else None
        try:
            while remaining_bytes > 0:
                time_left = deadline - time.monotonic()
                if time_left <= 0:
                    raise _RequestTimeoutError("Request body read timed out")
                if conn is not None and hasattr(conn, "settimeout"):
                    conn.settimeout(min(time_left, 5.0))
                try:
                    chunk = self.rfile.read(min(remaining_bytes, 65536))
                except (TimeoutError, socket.timeout) as exc:
                    if time.monotonic() >= deadline:
                        raise _RequestTimeoutError("Request body read timed out") from exc
                    continue
                if not chunk:
                    raise ValueError("Incomplete request body")
                chunks.append(chunk)
                remaining_bytes -= len(chunk)
        finally:
            if conn is not None and hasattr(conn, "settimeout"):
                try:
                    conn.settimeout(orig_timeout)
                except OSError:
                    pass

        raw = b"".join(chunks)
        parsed = json.loads(raw.decode("utf-8"))
        if allow_list:
            if not isinstance(parsed, (dict, list)):
                raise ValueError("JSON body must be an object or array")
        elif not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    def _read_json_or_error(
        self,
        *,
        allow_list: bool = False,
        max_bytes: int = MAX_JSON_BODY_BYTES,
        context: str = "_read_json_body",
    ) -> tuple[Any, bool]:
        try:
            return self._read_json_body(allow_list=allow_list, max_bytes=max_bytes), True
        except _UnsupportedTransferEncodingError as e:
            self._send_error_json(501, str(e))
        except _PayloadTooLargeError as e:
            self._send_error_json(413, str(e))
        except _RequestTimeoutError:
            self._send_error_json(408, "Request body read timed out")
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_error_json(400, "Invalid JSON body")
        except ValueError as e:
            self._send_error_json(400, str(e))
        except Exception as e:
            _log_server_error(context, e)
            self._send_error_json(400, "Invalid JSON body")
        return None, False

    def _validate_api_resource_id(self, path: str) -> bool:
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 3 and parts[0] == "api" and parts[1] in ("stories", "scenarios", "scripts"):
            if not re.fullmatch(r"[A-Za-z0-9_-]+", parts[2]):
                self._send_error_json(400, "Invalid id")
                return False
        return True

    def _send_security_headers(self, *, include_csp: bool = True) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if include_csp:
            self.send_header("Content-Security-Policy", _SECURITY_CSP)

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        accept_enc = self.headers.get("Accept-Encoding", "") if getattr(self, "headers", None) else ""
        use_gzip = "gzip" in accept_enc.lower() and len(body) >= 1024
        if use_gzip:
            body = gzip.compress(body, compresslevel=5)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        try:
            target = (STATIC_DIR / rel_path).resolve()
        except (ValueError, OSError):
            body = b"Not found"
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)
            return
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            body = b"Not found"
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)
            return

        try:
            st = target.stat()
        except OSError:
            body = b"Not found"
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)
            return

        cache_key = (str(target), st.st_mtime_ns, st.st_size)
        with _STATIC_CACHE_LOCK:
            cached = _STATIC_CACHE.get(cache_key)
        if cached is None:
            raw_content = target.read_bytes()
            mime, _ = mimetypes.guess_type(str(target))
            mime = mime or "application/octet-stream"
            is_text = mime.startswith("text/") or mime in (
                "application/javascript",
                "application/json",
                "image/svg+xml",
                "application/xml",
            )
            content_type = f"{mime}; charset=utf-8" if is_text else mime
            gz_content = gzip.compress(raw_content, compresslevel=5) if (is_text and len(raw_content) >= 1024) else None
            etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
            cached = (raw_content, gz_content, content_type, etag)
            with _STATIC_CACHE_LOCK:
                if len(_STATIC_CACHE) >= _STATIC_CACHE_MAX:
                    _STATIC_CACHE.clear()
                _STATIC_CACHE[cache_key] = cached

        raw_content, gz_content, content_type, etag = cached
        cache_ctrl = "no-store" if content_type.startswith("text/html") else "no-cache"
        if_none_match = self.headers.get("If-None-Match", "") if getattr(self, "headers", None) else ""
        if if_none_match and etag in [tok.strip() for tok in if_none_match.split(",")]:
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache_ctrl)
            if gz_content is not None:
                self.send_header("Vary", "Accept-Encoding")
            self._send_security_headers()
            self.end_headers()
            return

        accept_enc = self.headers.get("Accept-Encoding", "") if getattr(self, "headers", None) else ""
        use_gzip = gz_content is not None and "gzip" in accept_enc.lower()
        content = gz_content if use_gzip and gz_content is not None else raw_content
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("ETag", etag)
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        if gz_content is not None:
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", cache_ctrl)
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def _send_sse_headers(self) -> None:
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self._send_security_headers()
        self.end_headers()

    def _send_sse_event(self, event_name: str, data: dict[str, Any]) -> None:
        msg = f"event: {event_name}\ndata: {json.dumps(data)}\n\n".encode("utf-8")
        self.wfile.write(msg)
        self.wfile.flush()

    def _stream_job_sse(self, job: _GenerationJob) -> None:
        sse_sem = getattr(self.server, "_sse_sem", None)
        if sse_sem is not None and not sse_sem.acquire(blocking=False):
            self._send_error_json(503, "Too many active stream connections")
            return
        try:
            self._send_sse_headers()

            idx = 0
            while True:
                batch: list[tuple[str, dict[str, Any]]] = []
                send_keepalive = False
                with job.cond:
                    batch, idx = job.slice_events(idx)
                    if not batch:
                        if job.done:
                            return
                        job.cond.wait(timeout=15.0)
                        batch, idx = job.slice_events(idx)
                        if not batch:
                            if job.done:
                                return
                            send_keepalive = True

                if send_keepalive:
                    try:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
                    continue

                for ev_name, ev_data in batch:
                    try:
                        self._send_sse_event(ev_name, ev_data)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
        finally:
            if sse_sem is not None:
                sse_sem.release()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if not self._check_host():
            return

        if path.startswith("/api/"):
            if not self._check_origin_and_fetch_site():
                return
            if not self._check_auth(path):
                return

        if not self._validate_api_resource_id(path):
            return

        if path == "/api/llm/status":
            self._send_json(200, check_llm_status())
            return

        if path == "/api/auth/login":
            expected_token = os.environ.get("APP_AUTH_TOKEN", "").strip()
            if not expected_token:
                self._send_json(200, {"ok": True, "auth_required": False})
                return
            client_ip = self._client_ip()
            if _auth_fail_limiter.is_limited(client_ip):
                self._send_error_json(429, "Too many failed authentication attempts; try again later")
                return
            supplied = str(body.get("token") or "").strip()
            if not hmac.compare_digest(supplied.encode("utf-8"), expected_token.encode("utf-8")):
                _auth_fail_limiter.record(client_ip)
                self._send_error_json(401, "Invalid authentication token")
                return
            cookie_val = self._auth_cookie_value(expected_token)
            is_https = (self.headers.get("X-Forwarded-Proto") or "").strip().lower() == "https"
            cookie_hdr = f"app_auth={cookie_val}; HttpOnly; SameSite=Strict; Path=/"
            if is_https:
                cookie_hdr += "; Secure"
            payload = json.dumps({"ok": True, "auth_required": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", cookie_hdr)
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/auth/logout":
            payload = json.dumps({"ok": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", "app_auth=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/llm/config":
            self._send_json(200, {"config": public_endpoint_config(_active_endpoint())})
            return

        if path == "/api/settings":
            self._send_json(200, {
                "settings": asdict(load_default_settings()),
                "chat_mode": CHAT_MODE,
                "rpg_rag": _public_rpg_rag_settings(),
            })
            return

        if path.startswith("/api/uploads/"):
            fname = urllib.parse.unquote(path[len("/api/uploads/"):])
            if not fname or "/" in fname or "\\" in fname or ".." in fname:
                self._send_error_json(400, "Invalid upload path")
                return
            fpath = (UPLOADS_DIR / fname).resolve()
            try:
                fpath.relative_to(UPLOADS_DIR.resolve())
            except ValueError:
                self._send_error_json(403, "Forbidden")
                return
            if not fpath.is_file():
                self._send_error_json(404, "Upload not found")
                return
            ctype = mimetypes.guess_type(fpath.name)[0] or "application/octet-stream"
            data = fpath.read_bytes()
            is_safe_inline_image = (
                (ctype == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n"))
                or (ctype == "image/jpeg" and data.startswith(b"\xff\xd8\xff"))
                or (ctype == "image/gif" and data[:6] in (b"GIF87a", b"GIF89a"))
                or (ctype == "image/webp" and len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            )
            self.send_response(200)
            self.send_header("Content-Type", ctype if is_safe_inline_image else "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=86400")
            if is_safe_inline_image:
                self._send_security_headers()
            else:
                safe_dl_name = re.sub(r'[^A-Za-z0-9._-]', "_", fpath.name)[:120] or "download"
                self.send_header("Content-Disposition", f'attachment; filename="{safe_dl_name}"')
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                self._send_security_headers(include_csp=False)
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/scenarios":
            self._send_json(
                200,
                {
                    "scenarios": list_scenario_summaries(),
                    "default_ai_instructions": DEFAULT_AI_INSTRUCTIONS,
                },
            )
            return

        if path.startswith("/api/scenarios/"):
            scenario_id = path[len("/api/scenarios/"):].strip("/")
            if "/" in scenario_id or not scenario_id:
                self._send_error_json(404, "Scenario not found")
                return
            scenario = load_scenario(scenario_id)
            if scenario is None:
                self._send_error_json(404, "Scenario not found")
                return
            self._send_json(200, {"scenario": scenario.to_dict()})
            return

        if path == "/api/scripts":
            self._send_json(200, {"scripts": list_scripts()})
            return

        if path.startswith("/api/scripts/"):
            script_id = path[len("/api/scripts/"):].strip("/")
            if "/" in script_id or not script_id:
                self._send_error_json(404, "Script not found")
                return
            sc = load_script(script_id)
            if sc is None:
                self._send_error_json(404, "Script not found")
                return
            self._send_json(200, {"script": sc.to_dict()})
            return

        if path == "/api/stories":
            self._send_json(200, {"stories": list_stories()})
            return

        if path.startswith("/api/stories/"):
            rest = [p for p in path[len("/api/stories/"):].split("/") if p]
            if len(rest) == 2 and rest[1] == "rag-debug":
                story = load_story(rest[0])
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                if getattr(story, "mode", "rpg") == "chat":
                    self._send_error_json(400, "RPG RAG is not available for chat-mode stories")
                    return
                lgc = story.last_generation_context or {}
                self._send_json(200, {
                    "story_id": story.id,
                    "lore_backend": getattr(story, "lore_backend", "legacy"),
                    "rag_mode": lgc.get("rag_mode", _load_rpg_rag_settings().get("rpg_rag_mode", "hybrid")),
                    "rag_latency_ms": lgc.get("rag_latency_ms", 0.0),
                    "rag_used_tokens": lgc.get("rag_used_tokens", 0),
                    "rag_budget_tokens": lgc.get("rag_budget_tokens", 0),
                    "card_reasons": lgc.get("card_reasons", []),
                    "stats": _get_rpg_rag_index().list_stats(story.id),
                })
                return
            if len(rest) == 2 and rest[1] == "rag":
                story_obj = load_story(rest[0])
                if story_obj is None:
                    self._send_error_json(404, "Story not found")
                    return
                if getattr(story_obj, "mode", "rpg") != "chat":
                    qs = urllib.parse.parse_qs(parsed.query)
                    q = str((qs.get("q") or [""])[0]).strip()
                    kind = str((qs.get("kind") or [""])[0]).strip()
                    source = str((qs.get("source") or [""])[0]).strip()
                    status = str((qs.get("status") or [""])[0]).strip()
                    try:
                        limit = max(1, min(500, int((qs.get("limit") or ["200"])[0])))
                    except (TypeError, ValueError):
                        limit = 200
                    try:
                        offset = max(0, int((qs.get("offset") or ["0"])[0]))
                    except (TypeError, ValueError):
                        offset = 0
                    res = _get_rpg_rag_index().list_entries(
                        rest[0], q=q, kind=kind, source=source, status=status, limit=limit, offset=offset
                    )
                    res["lore_backend"] = getattr(story_obj, "lore_backend", "legacy")
                    res["legacy_card_count"] = len(story_obj.story_cards or [])
                    res["rag_mode"] = _load_rpg_rag_settings().get("rpg_rag_mode", "hybrid")
                    self._send_json(200, res)
                    return
                qs = urllib.parse.parse_qs(parsed.query)
                q = str((qs.get("q") or [""])[0]).strip()
                source_type = str((qs.get("source_type") or [""])[0]).strip()
                only_muted = str((qs.get("only_muted") or [""])[0]).strip() in ("1", "true", "yes")
                only_superseded = str((qs.get("only_superseded") or [""])[0]).strip() in ("1", "true", "yes")
                try:
                    limit = max(1, min(200, int((qs.get("limit") or ["50"])[0])))
                except (TypeError, ValueError):
                    limit = 50
                try:
                    offset = max(0, int((qs.get("offset") or ["0"])[0]))
                except (TypeError, ValueError):
                    offset = 0
                rag = _get_rag_index()
                stats = rag.list_stats(rest[0])
                if q:
                    hits = rag.search(
                        rest[0],
                        q,
                        top_k=min(100, limit),
                        max_tokens=20000,
                        include_muted=True,
                        include_superseded=True,
                        min_bm25=0.0,
                    )
                    if source_type in ("user_chat", "assistant_chat", "file_upload"):
                        hits = [h for h in hits if h.get("source_type") == source_type]
                    if only_muted:
                        hits = [h for h in hits if h.get("muted")]
                    if only_superseded:
                        hits = [h for h in hits if h.get("superseded_by")]
                else:
                    hits = rag.list_chunks(
                        rest[0],
                        source_type=source_type,
                        only_muted=only_muted,
                        only_superseded=only_superseded,
                        limit=limit,
                        offset=offset,
                    )
                self._send_json(200, {"stats": stats, "hits": hits, "offset": offset, "limit": limit})
                return
            if len(rest) == 2 and rest[1] == "context":
                story = load_story(rest[0])
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                self._send_json(200, self._build_context_report(story))
                return
            if len(rest) == 2 and rest[1] == "export":
                story = load_story(rest[0])
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                zip_bytes = export_adventure_zip(story)
                safe_title = re.sub(r"[^A-Za-z0-9_-]+", "_", story.title).strip("_")[:80] or "adventure"
                utf8_title = re.sub(r'[\x00-\x1f\x7f"\\/;]+', "_", story.title).strip()[:80] or "adventure"
                disp = f'attachment; filename="{safe_title}.zip"'
                if utf8_title != safe_title:
                    disp += f"; filename*=UTF-8''{urllib.parse.quote(utf8_title, safe='')}.zip"
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", disp)
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(zip_bytes)
                return
            if len(rest) == 3 and rest[1] == "cards" and rest[2] == "export":
                story = load_story(rest[0])
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                if getattr(story, "lore_backend", "legacy") == "rag":
                    self._send_json(200, {"cards": _get_rpg_rag_index().export_cards_json(story.id)})
                else:
                    self._send_json(200, {"cards": export_story_cards_aidungeon(story)})
                return
            if len(rest) == 3 and rest[1] == "generate" and rest[2] == "stream":
                story_id = rest[0]
                job = _get_generation_job(story_id, include_recent_finished=True)
                if job is not None:
                    self._stream_job_sse(job)
                    return
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                sse_sem = getattr(self.server, "_sse_sem", None)
                if sse_sem is not None and not sse_sem.acquire(blocking=False):
                    self._send_error_json(503, "Too many active stream connections")
                    return
                try:
                    self._send_sse_headers()
                    self._send_sse_event("done", {"segment": None, "reasoning": "", "story": story.to_client_dict()})
                finally:
                    if sse_sem is not None:
                        sse_sem.release()
                return
            if len(rest) == 2 and rest[1] == "chronicle":
                story_id = rest[0]
                qs = urllib.parse.parse_qs(parsed.query)
                want_wait = qs.get("wait", ["0"])[0] in ("1", "true", "yes")
                raw_spoilers = qs.get("spoilers", [None])[0]
                include_spoilers = None if raw_spoilers is None else (raw_spoilers in ("1", "true", "yes"))
                if want_wait and _is_chronicle_updating(story_id):
                    acquired_waiter = False
                    with _chronicle_lock:
                        if story_id not in _chronicle_waiters:
                            _chronicle_waiters.add(story_id)
                            acquired_waiter = True
                    if acquired_waiter:
                        try:
                            if _chronicle_wait_sem.acquire(blocking=False):
                                try:
                                    _wait_chronicle_idle(story_id, timeout=_CHRONICLE_WAIT_MAX_SECONDS)
                                finally:
                                    _chronicle_wait_sem.release()
                        finally:
                            with _chronicle_lock:
                                _chronicle_waiters.discard(story_id)
                try:
                    story = load_story(story_id, raise_on_corrupt=True)
                except CorruptStoryError:
                    self._send_error_json(500, "Story data is corrupted")
                    return
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                with _chronicle_lock:
                    last_err = _chronicle_last_error.get(story.id, "")
                    last_meta = copy.deepcopy(_chronicle_last_meta.get(story.id) or {})
                summary = chronicle.build_chronicle_summary(
                    story, include_spoilers=include_spoilers
                )
                if not last_meta and isinstance(summary.get("last_update_meta"), dict):
                    last_meta = summary["last_update_meta"]
                ch_cfg = _chronicle_endpoint()
                main_cfg = _active_endpoint()
                aux_active = bool(
                    ch_cfg.get("llm_url") != main_cfg.get("llm_url")
                    or (ch_cfg.get("model") and ch_cfg.get("model") != main_cfg.get("model"))
                )
                self._send_json(
                    200,
                    {
                        "chronicle": summary,
                        "updating": _is_chronicle_updating(story.id),
                        "last_error": last_err,
                        "last_meta": last_meta,
                        "aux_endpoint_active": aux_active,
                    },
                )
                return
            if len(rest) != 1:
                self._send_error_json(404, "Story not found")
                return
            try:
                story = load_story(rest[0], raise_on_corrupt=True)
            except CorruptStoryError:
                self._send_error_json(500, "Story data is corrupted")
                return
            if story is None:
                self._send_error_json(404, "Story not found")
                return
            self._send_json(
                200,
                {
                    "story": story.to_client_dict(),
                    "generating": _is_story_generating(story.id),
                    "chronicle_updating": _is_chronicle_updating(story.id),
                },
            )
            return

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        self._send_error_json(404, "Unknown endpoint")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if not self._check_csrf_and_auth():
            return

        if not self._validate_api_resource_id(path):
            return

        post_parts = [p for p in path.split("/") if p]
        allow_list_body = (
            len(post_parts) == 5
            and post_parts[0] == "api"
            and post_parts[1] == "stories"
            and post_parts[3] == "cards"
            and post_parts[4] == "import"
        )
        is_upload_body = (
            len(post_parts) == 4
            and post_parts[0] == "api"
            and post_parts[1] == "stories"
            and post_parts[3] == "uploads"
        )
        body_limit = MAX_UPLOAD_JSON_BODY_BYTES if is_upload_body else MAX_JSON_BODY_BYTES
        body, ok_body = self._read_json_or_error(
            allow_list=allow_list_body,
            max_bytes=body_limit,
            context="POST _read_json_body",
        )
        if not ok_body:
            return

        if path == "/api/auth/login":
            expected_token = os.environ.get("APP_AUTH_TOKEN", "").strip()
            if not expected_token:
                self._send_json(200, {"ok": True, "auth_required": False})
                return
            client_ip = self._client_ip()
            if _auth_fail_limiter.is_limited(client_ip):
                self._send_error_json(429, "Too many failed authentication attempts; try again later")
                return
            supplied = str(body.get("token") or "").strip()
            if not hmac.compare_digest(supplied.encode("utf-8"), expected_token.encode("utf-8")):
                _auth_fail_limiter.record(client_ip)
                self._send_error_json(401, "Invalid authentication token")
                return
            cookie_val = self._auth_cookie_value(expected_token)
            is_https = (self.headers.get("X-Forwarded-Proto") or "").strip().lower() == "https"
            cookie_hdr = f"app_auth={cookie_val}; HttpOnly; SameSite=Strict; Path=/"
            if is_https:
                cookie_hdr += "; Secure"
            payload = json.dumps({"ok": True, "auth_required": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", cookie_hdr)
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/auth/logout":
            payload = json.dumps({"ok": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", "app_auth=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/llm/config":
            try:
                saved = save_endpoint_config(body)
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            _clear_llm_caches()
            self._send_json(
                200,
                {
                    "config": public_endpoint_config(saved),
                    "status": check_llm_status(),
                },
            )
            return

        if path == "/api/llm/models":
            cur = _active_endpoint()
            raw_probe = str(body.get("llm_url") or cur.get("llm_url") or LLM_URL).strip().rstrip("/")
            try:
                probe_url = validate_llm_url(raw_probe)
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            typed_key = str(body.get("api_key") or "").strip()
            same_origin = url_origin(probe_url) == url_origin(str(cur.get("llm_url") or ""))
            if typed_key:
                use_key = typed_key
            elif not body.get("clear_api_key") and same_origin:
                use_key = str(cur.get("api_key") or "")
            else:
                use_key = ""
            try:
                models = _fetch_and_cache_models(probe_url, use_key, timeout=4.0)
                self._send_json(200, {"models": models[:100]})
            except urllib.error.HTTPError as e:
                e.close()
                self._send_error_json(502, f"Could not fetch models from {probe_url}: HTTP {e.code}")
            except urllib.error.URLError:
                self._send_error_json(502, f"Could not fetch models from {probe_url}: Connection failed")
            except Exception:
                self._send_error_json(502, f"Could not fetch models from {probe_url}: Could not fetch models")
            return

        if path == "/api/scripts/test":
            if not _script_test_limiter.allow(self._client_ip()):
                self._send_error_json(429, "Too many script test requests; try again shortly")
                return
            res = run_js_hook(
                hook=str(body.get("hook") or "input"),
                code=str(body.get("code") or ""),
                library=str(body.get("library") or ""),
                text=str(body.get("text") or ""),
                state=body.get("state") if isinstance(body.get("state"), dict) else {},
                info=body.get("info") if isinstance(body.get("info"), dict) else {"actionCount": 0, "memoryLength": 0, "maxChars": 320000},
                history=body.get("history") if isinstance(body.get("history"), list) else [],
                story_cards=body.get("story_cards") if isinstance(body.get("story_cards"), list) else [],
                quests=body.get("quests") if isinstance(body.get("quests"), list) else [],
            )
            self._send_json(200, res)
            return

        if path == "/api/scripts/install-community":
            kind = str(body.get("kind") or "")
            include_ac = bool(body.get("include_ac", False))
            try:
                sc = ensure_community_script(kind, include_ac=include_ac)
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            except Exception as e:
                _log_server_error("POST /api/scripts/install-community", e)
                self._send_error_json(502, "Failed to install community script")
                return
            self._send_json(200, {"script": sc.to_dict()})
            return

        if path == "/api/scripts":
            name = str(body.get("name") or "").strip()
            if not name:
                self._send_error_json(400, "Script name is required")
                return
            sc = create_script(
                name=name,
                description=str(body.get("description") or ""),
                version=str(body.get("version") or "1.0"),
                library=str(body.get("library") or ""),
                input_code=str(body.get("input") or ""),
                context_code=str(body.get("context") or ""),
                output_code=str(body.get("output") or ""),
            )
            self._send_json(201, {"script": sc.to_dict()})
            return

        if path == "/api/scenarios/import":
            raw_obj = body.get("data") if isinstance(body.get("data"), dict) else body
            if not isinstance(raw_obj, dict) or not raw_obj:
                self._send_error_json(400, "Expected JSON object to import")
                return
            try:
                sc = import_aidungeon_json(raw_obj)
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            _schedule_auto_tag_imported_scenario(sc)
            self._send_json(201, {"scenario": sc.to_dict()})
            return

        if path == "/api/scenarios/import-url":
            url_or_id = str(body.get("url") or "").strip()
            if not url_or_id:
                self._send_error_json(400, "AI Dungeon scenario URL or shortId is required")
                return
            if not _url_import_semaphore.acquire(blocking=False):
                self._send_error_json(429, "Too many concurrent URL imports; please retry shortly")
                return
            try:
                raw_obj = fetch_aidungeon_url_payload(url_or_id)
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            except TimeoutError as e:
                _log_server_error("POST /api/scenarios/import-url", e)
                self._send_error_json(504, "AI Dungeon URL import timed out")
                return
            except FileNotFoundError as e:
                _log_server_error("POST /api/scenarios/import-url", e)
                self._send_error_json(503, str(e) or "Node.js (>=22.13) is required for URL imports")
                return
            except Exception as e:
                _log_server_error("POST /api/scenarios/import-url", e)
                msg = str(e)
                if "playwright" in msg.lower() or "firefox" in msg.lower() or "node_not_found" in msg.lower():
                    self._send_error_json(503, "URL import dependency missing (Node.js >=22.13 / Playwright Firefox)")
                else:
                    self._send_error_json(502, "Failed to fetch AI Dungeon scenario")
                return
            finally:
                _url_import_semaphore.release()
            try:
                sc = import_aidungeon_json(raw_obj)
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            _schedule_auto_tag_imported_scenario(sc)
            resp_payload: dict[str, Any] = {"scenario": sc.to_dict()}
            meta = raw_obj.get("meta") if isinstance(raw_obj.get("meta"), dict) else None
            if meta and (meta.get("truncated_options") or meta.get("failed_options")):
                resp_payload["meta"] = meta
            self._send_json(201, resp_payload)
            return

        parts = [p for p in path.split("/") if p]
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "scenarios" and parts[3] == "auto-scripts":
            scenario_id = parts[2]
            apply_changes = bool(body.get("apply", False))
            reset_override = bool(body.get("reset", False))
            with get_scenario_lock(scenario_id):
                sc = load_scenario(scenario_id)
                if sc is None:
                    self._send_error_json(404, "Scenario not found")
                    return
                detected = detect_attached_scripts(sc.name, sc.description, sc.story_cards)
                if sc.scripts_overridden and not reset_override:
                    self._send_json(200, {
                        "scenario": sc.to_dict(),
                        "detected": detected,
                        "applied": False,
                        "skipped_reason": "scripts_overridden",
                    })
                    return
                if apply_changes or reset_override:
                    sc.attached_scripts = detected
                    sc.scripts_overridden = False
                    save_scenario(sc)
                sc_dict = sc.to_dict()
            self._send_json(200, {
                "scenario": sc_dict,
                "detected": detected,
                "applied": bool(apply_changes or reset_override),
            })
            return

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "scenarios" and parts[3] == "auto-tags":
            scenario_id = parts[2]
            sc = load_scenario(scenario_id)
            if sc is None:
                self._send_error_json(404, "Scenario not found")
                return
            try:
                tags = generate_scenario_tags(sc)
            except Exception as e:
                _log_server_error("POST auto-tags", e)
                self._send_error_json(502, "Failed to generate tags via LLM endpoint")
                return
            with get_scenario_lock(scenario_id):
                latest = load_scenario(scenario_id)
                if latest is None:
                    self._send_error_json(404, "Scenario not found")
                    return
                latest.tags = tags
                save_scenario(latest)
                sc_dict = latest.to_dict()
            self._send_json(200, {"scenario": sc_dict, "tags": tags})
            return

        if path == "/api/scenarios":
            name = str(body.get("name") or "").strip()
            scenario_type = str(body.get("scenario_type") or "story")
            opening = str(body.get("opening") or "").strip()
            choices = body.get("choices") if isinstance(body.get("choices"), list) else []
            if not name:
                self._send_error_json(400, "Scenario name is required")
                return
            if scenario_type == "multiple_choice" and not choices:
                self._send_error_json(400, "Add at least one choice for Multiple Choice scenarios")
                return
            sc = create_scenario(
                name=name,
                opening=opening,
                description=str(body.get("description") or ""),
                scenario_type=scenario_type,
                choices=choices,
                ai_instructions=str(body.get("ai_instructions") or ""),
                story_summary=str(body.get("story_summary") or ""),
                plot_essentials=str(body.get("plot_essentials") or ""),
                authors_note=str(body.get("authors_note") or ""),
                third_person=bool(body.get("third_person", False)),
                character_name=str(body.get("character_name") or ""),
                tags=body.get("tags") if isinstance(body.get("tags"), (list, str)) else None,
                story_cards=body.get("story_cards") if isinstance(body.get("story_cards"), list) else None,
                builtin_script=body.get("builtin_script") if isinstance(body.get("builtin_script"), dict) else None,
                attached_scripts=body.get("attached_scripts") if isinstance(body.get("attached_scripts"), list) else None,
                scripts_overridden=bool(body.get("scripts_overridden", False)),
            )
            self._send_json(201, {"scenario": sc.to_dict()})
            return

        if path == "/api/stories":
            scenario_id = str(body.get("scenario_id") or "")
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                self._send_error_json(400, "title must be a string")
                return
            choice_id = body.get("choice_id")
            raw_ph = body.get("placeholder_answers")
            placeholder_answers = (
                {
                    str(k)[:200]: str(v)[:2000]
                    for k, v in list(raw_ph.items())[:128]
                    if v is not None
                }
                if isinstance(raw_ph, dict)
                else None
            )
            selected_card_ids = (
                body.get("selected_card_ids")
                if isinstance(body.get("selected_card_ids"), list)
                else None
            )
            choice_path = (
                [str(x) for x in body.get("choice_path")]
                if isinstance(body.get("choice_path"), list)
                else None
            )
            try:
                story = create_story_from_scenario(
                    scenario_id=scenario_id,
                    title=title,
                    choice_id=str(choice_id) if choice_id else None,
                    choice_path=choice_path,
                    placeholder_answers=placeholder_answers,
                    selected_card_ids=[str(x) for x in selected_card_ids] if selected_card_ids else None,
                    quickstart=bool(body.get("quickstart", False)),
                    enable_inner_self=bool(body.get("enable_inner_self", False)),
                    enable_auto_cards=bool(body.get("enable_auto_cards", False)),
                    attached_scripts=body.get("attached_scripts") if isinstance(body.get("attached_scripts"), list) else None,
                )
            except ValueError as e:
                self._send_error_json(400, str(e))
                return
            except RuntimeError as e:
                _log_server_error("POST /api/stories", e)
                self._send_error_json(502, "Failed to initialize story scripts")
                return
            if "plot_essentials" in body and body["plot_essentials"] is not None:
                story.plot_essentials = str(body["plot_essentials"])
            save_story(story)
            preinit_started = False
            if chronicle.is_chronicle_active(story) and body.get("preinit_chronicle", True):
                opening_seg = next(
                    (s for s in (story.segments or []) if s.kind == "opening" and s.text.strip()),
                    None,
                )
                if opening_seg is not None:
                    preinit_started = _schedule_chronicle_update(
                        story.id,
                        opening_seg.text,
                        "",
                        target_seg_id=opening_seg.id,
                        is_preinit=True,
                    )
            self._send_json(
                201,
                {"story": story.to_client_dict(), "chronicle_updating": preinit_started},
            )
            return

        parts = [p for p in path.split("/") if p]
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "stories" and parts[3] == "cards" and parts[4] == "import":
            story_id = parts[2]
            raw_cards = (
                body.get("cards")
                if isinstance(body, dict) and isinstance(body.get("cards"), list)
                else (body if isinstance(body, list) else None)
            )
            if raw_cards is None:
                self._send_error_json(400, "Expected JSON array of Story Cards")
                return
            with get_story_lock(story_id):
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                stats = import_story_cards_aidungeon(story, raw_cards)
                if getattr(story, "mode", "rpg") != "chat":
                    rpg_rag = _get_rpg_rag_index()
                    rpg_rag.sync_story_cards_legacy(
                        story.id, story.story_cards, prune_missing_cards=False
                    )
                    if getattr(story, "lore_backend", "legacy") != "rag":
                        try:
                            migrate_rpg_rag.index_chronicle_state(rpg_rag, story)
                            rpg_rag.rebuild_entity_graph(story.id)
                        except Exception as exc:
                            _log_server_error("cards/import chronicle backfill", exc)
                    story.lore_backend = "rag"
                save_story(story)
            self._send_json(200, {"stats": stats, "story": story.to_client_dict()})
            return

        if len(parts) == 5 and parts[0] == "api" and parts[1] == "stories" and parts[3] == "cards" and parts[4] == "generate":
            self._handle_generate_story_card(parts[2], body)
            return

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "stories":
            story_id, action = parts[2], parts[3]
            if action == "append":
                self._handle_append(story_id, body)
                return
            if action == "undo":
                self._handle_undo(story_id)
                return
            if action == "redo":
                self._handle_redo(story_id)
                return
            if action == "erase":
                self._handle_erase_last(story_id)
                return
            if action == "retry-cycle":
                try:
                    raw_idx = body.get("variant_idx")
                    raw_dir = body.get("direction", 1)
                    if isinstance(raw_idx, bool) or isinstance(raw_dir, bool):
                        raise ValueError("bool not allowed")
                    v_idx = int(raw_idx) if raw_idx is not None else None
                    direction = int(raw_dir)
                except (TypeError, ValueError):
                    self._send_error_json(400, "direction and variant_idx must be integers")
                    return
                self._handle_retry_cycle(story_id, direction, variant_idx=v_idx)
                return
            if action == "erase-to-here":
                self._handle_erase_to_here(story_id, str(body.get("seg_id") or ""))
                return
            if action == "rewind-to-cursor":
                self._handle_rewind_to_cursor(
                    story_id,
                    str(body.get("seg_id") or ""),
                    str(body.get("text_before") or ""),
                )
                return
            if action == "generate":
                self._handle_generate_stream(story_id, body)
                return
            if action == "stop":
                job = _get_generation_job(story_id, include_recent_finished=False)
                if job is not None:
                    job.cancel()
                    with job.cond:
                        job.cond.wait_for(lambda: job.done, timeout=2.0)
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                resp_payload: dict[str, Any] = {"stopped": job is not None}
                if latest is not None:
                    resp_payload["story"] = latest.to_client_dict()
                self._send_json(200, resp_payload)
                return
            if action == "summarize":
                self._handle_summarize(story_id)
                return
            if action == "uploads":
                self._handle_chat_upload(story_id, body)
                return
            if action == "rag-mute":
                chunk_id = body.get("chunk_id")
                muted = bool(body.get("muted", True))
                if not isinstance(chunk_id, int) or isinstance(chunk_id, bool):
                    self._send_error_json(400, "chunk_id must be an integer")
                    return
                ok = _get_rag_index().mute_chunk(chunk_id, muted=muted, story_id=story_id)
                if not ok:
                    self._send_error_json(404, "Chunk not found")
                    return
                self._send_json(200, {"ok": True, "chunk_id": chunk_id, "muted": muted})
                return
            if action == "rag-embed":
                if not _embed_semaphore.acquire(blocking=False):
                    self._send_error_json(429, "Embedding busy; try again shortly")
                    return
                try:
                    with get_story_lock(story_id):
                        story = load_story(story_id)
                        if story is None:
                            self._send_error_json(404, "Story not found")
                            return
                    rag_idx = _get_rag_index()
                    updated = rag_idx.embed_missing_chunks(story_id)
                    self._send_json(200, {"updated": updated, "stats": rag_idx.list_stats(story_id)})
                finally:
                    _embed_semaphore.release()
                return
            if action == "rag-migrate":
                with get_story_lock(story_id):
                    story = load_story(story_id)
                    if story is None:
                        self._send_error_json(404, "Story not found")
                        return
                    if getattr(story, "mode", "rpg") == "chat":
                        self._send_error_json(400, "RPG RAG is not available for chat-mode stories")
                        return
                    try:
                        report = migrate_rpg_rag.migrate_story_to_rag(
                            story_id, _get_rpg_rag_index(), dry_run=bool(body.get("dry_run", False))
                        )
                    except ValueError as exc:
                        self._send_error_json(404, str(exc))
                        return
                self._send_json(200, report)
                return
            if action == "rag-action":
                with get_story_lock(story_id):
                    story = load_story(story_id)
                    if story is None:
                        self._send_error_json(404, "Story not found")
                        return
                    if getattr(story, "mode", "rpg") == "chat":
                        self._send_error_json(400, "RPG RAG is not available for chat-mode stories")
                        return
                    op = str(body.get("action") or "").strip().lower()
                    ekey = str(body.get("entry_key") or "").strip()
                    rpg_rag = _get_rpg_rag_index()
                    if op == "create":
                        cid = uuid.uuid4().hex[:10]
                        ekey = ekey or f"card:{cid}"
                        rpg_rag.upsert_entry(
                            story_id,
                            ekey,
                            entry_kind=str(body.get("entry_kind") or "card"),
                            title=str(body.get("title") or "").strip(),
                            keys_text=str(body.get("keys_text") or "").strip(),
                            entry_text=str(body.get("entry_text") or "").strip(),
                            description=str(body.get("description") or "").strip(),
                            card_id=(ekey.split(":", 1)[1] if ekey.startswith("card:") else ""),
                            source_type="manual_card",
                            is_pinned=bool(body.get("is_pinned", False)),
                            is_manual=True,
                        )
                        self._send_json(200, {"ok": True, "entry_key": ekey, "entry": rpg_rag.get_entry(story_id, ekey)})
                        return
                    if op == "update" and ekey:
                        existing = rpg_rag.get_entry(story_id, ekey)
                        if not existing:
                            self._send_error_json(404, "Entry not found")
                            return
                        rpg_rag.upsert_entry(
                            story_id,
                            ekey,
                            entry_kind=str(body.get("entry_kind") or existing["entry_kind"]),
                            title=str(body.get("title") if "title" in body else existing["title"]).strip(),
                            keys_text=str(body.get("keys_text") if "keys_text" in body else existing["keys_text"]).strip(),
                            entry_text=str(body.get("entry_text") if "entry_text" in body else existing["entry_text"]).strip(),
                            description=str(body.get("description") if "description" in body else existing["description"]).strip(),
                            card_id=existing.get("card_id") or "",
                            source_type=existing.get("source_type") or "manual_card",
                            is_pinned=bool(body.get("is_pinned") if "is_pinned" in body else existing["is_pinned"]),
                            is_muted=bool(body.get("is_muted") if "is_muted" in body else existing["is_muted"]),
                            is_manual=True,
                        )
                        self._send_json(200, {"ok": True, "entry_key": ekey, "entry": rpg_rag.get_entry(story_id, ekey)})
                        return
                    if op == "reindex":
                        links = rpg_rag.rebuild_entity_graph(story_id)
                        emb_cfg = _resolve_rpg_embedding_cfg(story)
                        embedded = 0
                        if emb_cfg:
                            if not _embed_semaphore.acquire(blocking=False):
                                self._send_error_json(429, "Embedding busy; try again shortly")
                                return
                            try:
                                embedded = rpg_rag.embed_missing_entries(
                                    story_id,
                                    base_url=emb_cfg["base_url"],
                                    model=emb_cfg["model"],
                                    api_key=emb_cfg["api_key"],
                                )
                            finally:
                                _embed_semaphore.release()
                        self._send_json(200, {"ok": True, "entity_links": links, "embedded": embedded, "stats": rpg_rag.list_stats(story_id)})
                        return
                    if not ekey:
                        self._send_error_json(400, "entry_key required")
                        return
                    ok = False
                    if op == "pin":
                        ok = rpg_rag.set_flags(story_id, ekey, is_pinned=True, is_manual=True)
                    elif op == "unpin":
                        ok = rpg_rag.set_flags(story_id, ekey, is_pinned=False, is_manual=True)
                    elif op == "mute":
                        ok = rpg_rag.set_flags(story_id, ekey, is_muted=True, is_manual=True)
                    elif op == "unmute":
                        ok = rpg_rag.set_flags(story_id, ekey, is_muted=False, is_manual=True)
                    elif op == "restore":
                        ok = rpg_rag.restore_entry(story_id, ekey)
                    elif op == "delete":
                        ok = rpg_rag.delete_entry(story_id, ekey)
                    else:
                        self._send_error_json(400, f"Unknown rag-action: {op}")
                        return
                    self._send_json(200, {"ok": ok, "entry_key": ekey, "stats": rpg_rag.list_stats(story_id)})
                return

        if len(parts) == 5 and parts[0] == "api" and parts[1] == "stories" and parts[3] == "chronicle" and parts[4] == "update":
            story_id = parts[2]
            with get_story_lock(story_id):
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                if not chronicle.is_chronicle_active(story):
                    self._send_error_json(400, "Chronicle is not active for this story")
                    return
                last_ai_seg = next(
                    (s for s in reversed(story.segments) if s.kind in ("ai", "opening") and s.text.strip()),
                    None,
                )
                if last_ai_seg is None:
                    self._send_error_json(400, "No narrative segment to process yet")
                    return
                last_user = _preceding_user_text(story, last_ai_seg.id)
                started_ch, conflict = _try_schedule_chronicle_update(
                    story_id,
                    last_ai_seg.text,
                    last_user,
                    target_seg_id=last_ai_seg.id,
                    reject_if_generating=True,
                    rewind_before_apply=True,
                )
            if conflict == "generating":
                self._send_error_json(409, "Generation already in progress for this story")
                return
            if conflict == "chronicle":
                self._send_error_json(409, "Background generation is running, please wait")
                return
            self._send_json(202, {"updating": started_ch})
            return

        self._send_error_json(404, "Unknown endpoint")

    def do_PATCH(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]

        if not self._check_csrf_and_auth():
            return

        if not self._validate_api_resource_id(parsed.path):
            return

        body, ok_body = self._read_json_or_error(context="PATCH _read_json_body")
        if not ok_body:
            return

        if parts == ["api", "settings"]:
            raw_settings = body.get("settings") if isinstance(body.get("settings"), dict) else body
            with _SETTINGS_LOCK:
                rpg_patch = body.get("rpg_rag") if isinstance(body.get("rpg_rag"), dict) else {
                    k: body[k] for k in (
                        "rpg_rag_mode", "rpg_rag_scene_archive",
                        "embedding_enabled", "embedding_url", "embedding_model", "embedding_api_key",
                    ) if k in body
                }
                try:
                    rpg_saved = _save_rpg_rag_settings(rpg_patch) if rpg_patch else _load_rpg_rag_settings()
                except ValueError as e:
                    self._send_error_json(400, str(e))
                    return
                saved = save_default_settings(merge_story_settings(load_default_settings(), raw_settings))
            self._send_json(200, {"settings": asdict(saved), "rpg_rag": _public_rpg_rag_settings(rpg_saved)})
            return

        if len(parts) == 3 and parts[0] == "api" and parts[1] == "scripts":
            script_id = parts[2]
            with get_script_lock(script_id):
                sc = load_script(script_id)
                if sc is None:
                    self._send_error_json(404, "Script not found")
                    return
                if "name" in body:
                    name = str(body["name"]).strip()
                    if not name:
                        self._send_error_json(400, "Script name cannot be empty")
                        return
                    sc.name = name
                for fld in ("description", "version", "library", "input", "context", "output"):
                    if fld in body:
                        setattr(sc, fld, str(body[fld]))
                save_script(sc)
                sc_dict = sc.to_dict()
            self._send_json(200, {"script": sc_dict})
            return

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "stories" and parts[3] == "chronicle":
            story_id = parts[2]
            trigger_tick = False
            tick_ai_text = ""
            tick_seg_id = ""
            with get_story_lock(story_id):
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                if not chronicle.is_chronicle_attached(story):
                    self._send_error_json(400, "Chronicle is not attached to this story")
                    return
                summary = chronicle.apply_manual_override(story, body)
                _sync_rpg_chronicle(story, record_history=False)
                if _chronicle_patch_needs_epoch_bump(body):
                    _bump_chronicle_epoch(story_id)
                save_story(story)
                if body.get("trigger_offscreen_tick") and chronicle.is_chronicle_active(story):
                    last_ai_seg = next(
                        (s for s in reversed(story.segments) if s.kind in ("ai", "opening") and s.text.strip()),
                        None,
                    )
                    if last_ai_seg is not None:
                        trigger_tick = True
                        tick_ai_text = last_ai_seg.text
                        tick_seg_id = last_ai_seg.id
            if trigger_tick:
                _schedule_chronicle_update(
                    story_id,
                    tick_ai_text,
                    "",
                    target_seg_id=tick_seg_id,
                    offscreen_tick_hint=True,
                )
            self._send_json(
                200,
                {
                    "chronicle": summary,
                    "updating": _is_chronicle_updating(story_id),
                    "story": story.to_client_dict(),
                },
            )
            return

        if len(parts) == 3 and parts[0] == "api" and parts[1] == "scenarios":
            scenario_id = parts[2]
            with get_scenario_lock(scenario_id):
                sc = load_scenario(scenario_id)
                if sc is None:
                    self._send_error_json(404, "Scenario not found")
                    return
                if "name" in body:
                    name = str(body["name"]).strip()
                    if not name:
                        self._send_error_json(400, "Scenario name cannot be empty")
                        return
                    sc.name = name
                if "description" in body:
                    sc.description = str(body["description"]).strip()
                if "scenario_type" in body and body["scenario_type"] in ("story", "multiple_choice", "character_creator"):
                    sc.scenario_type = str(body["scenario_type"])
                if "opening" in body:
                    sc.opening = str(body["opening"]).strip()
                if "choices" in body and isinstance(body["choices"], list):
                    sc.choices = _normalize_choices_tree(body["choices"])
                if "ai_instructions" in body:
                    sc.ai_instructions = str(body["ai_instructions"]).strip()
                if "story_summary" in body:
                    sc.story_summary = str(body["story_summary"]).strip()
                if "plot_essentials" in body:
                    sc.plot_essentials = str(body["plot_essentials"]).strip()
                if "authors_note" in body:
                    sc.authors_note = str(body["authors_note"]).strip()
                if "third_person" in body:
                    sc.third_person = bool(body["third_person"])
                if "character_name" in body:
                    sc.character_name = str(body["character_name"]).strip()
                if "tags" in body:
                    sc.tags = normalize_scenario_tags(body["tags"])
                if "story_cards" in body and isinstance(body["story_cards"], list):
                    if not all(isinstance(c, dict) for c in body["story_cards"]):
                        self._send_error_json(400, "Each story card must be an object")
                        return
                    sc.story_cards = [StoryCard.from_dict(c) for c in body["story_cards"]]
                if "builtin_script" in body and isinstance(body["builtin_script"], dict):
                    sc.builtin_script = _normalize_builtin_script(body["builtin_script"])
                if "attached_scripts" in body and isinstance(body["attached_scripts"], list):
                    sc.attached_scripts = reconcile_community_scripts(body["attached_scripts"])
                    sc.scripts_overridden = bool(body.get("scripts_overridden", True))
                elif "scripts_overridden" in body:
                    sc.scripts_overridden = bool(body["scripts_overridden"])
                save_scenario(sc)
                sc_dict = sc.to_dict()
            self._send_json(200, {"scenario": sc_dict})
            return

        if len(parts) == 3 and parts[0] == "api" and parts[1] == "stories":
            story_id = parts[2]
            if self._reject_if_generating(story_id):
                return
            with get_story_lock(story_id):
                if self._reject_if_generating(story_id):
                    return
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                if "title" in body:
                    story.title = str(body["title"]).strip() or "Untitled Adventure"
                if "description" in body:
                    story.description = str(body["description"]).strip()
                if "tags" in body and isinstance(body["tags"], list):
                    story.tags = [str(t).strip() for t in body["tags"] if str(t).strip()]
                if "ai_instructions" in body:
                    story.ai_instructions = str(body["ai_instructions"])
                if "story_summary" in body:
                    story.story_summary = str(body["story_summary"])
                if "plot_essentials" in body:
                    story.plot_essentials = str(body["plot_essentials"])
                if "authors_note" in body:
                    story.authors_note = str(body["authors_note"])
                if "third_person" in body:
                    story.third_person = bool(body["third_person"])
                if "character_name" in body:
                    story.character_name = str(body["character_name"]).strip()
                if "story_cards" in body and isinstance(body["story_cards"], list):
                    if not all(isinstance(c, dict) for c in body["story_cards"]):
                        self._send_error_json(400, "Each story card must be an object")
                        return
                    story.story_cards = [StoryCard.from_dict(c) for c in body["story_cards"]]
                    chronicle.prune_orphaned_card_state(story)
                    if getattr(story, "lore_backend", "legacy") == "rag":
                        _get_rpg_rag_index().sync_story_cards_legacy(story.id, story.story_cards)
                if "builtin_script" in body and isinstance(body["builtin_script"], dict):
                    story.builtin_script = _normalize_builtin_script(body["builtin_script"])
                if "attached_scripts" in body and isinstance(body["attached_scripts"], list):
                    story.attached_scripts = reconcile_community_scripts(body["attached_scripts"])
                if "script_state" in body and isinstance(body["script_state"], dict):
                    story.script_state = dict(body["script_state"])
                if "quests" in body and isinstance(body["quests"], list):
                    story.quests = list(body["quests"])
                if body.get("clear_logs"):
                    story.script_logs = []
                if "settings" in body and isinstance(body["settings"], dict):
                    story.settings = merge_story_settings(story.settings, body["settings"])
                    if body.get("save_as_default"):
                        with _SETTINGS_LOCK:
                            save_default_settings(story.settings)
                if any(
                    k in body
                    for k in (
                        "story_cards",
                        "attached_scripts",
                        "script_state",
                        "character_name",
                        "third_person",
                        "plot_essentials",
                    )
                ):
                    _bump_chronicle_epoch(story_id)
                save_story(story)
            self._send_json(200, {"story": story.to_client_dict()})
            return

        if len(parts) == 5 and parts[0] == "api" and parts[1] == "stories" and parts[3] == "segments":
            story_id, seg_id = parts[2], parts[4]
            if self._reject_if_generating(story_id):
                return
            with get_story_lock(story_id):
                if self._reject_if_generating(story_id):
                    return
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                target_idx = next((i for i, s in enumerate(story.segments) if s.id == seg_id), -1)
                if target_idx < 0:
                    self._send_error_json(404, "Segment not found")
                    return
                target = story.segments[target_idx]
                has_text = "text" in body
                new_text = str(body["text"]).strip() if has_text else None
                if has_text and new_text and new_text.lower() in ("/erase-to-here", "/eth"):
                    erase_to_here(story, seg_id)
                    _bump_chronicle_epoch(story_id)
                    save_story(story)
                    self._send_json(200, {"erased_to_here": True, "story": story.to_client_dict()})
                    return
                if has_text and not new_text:
                    self._send_error_json(400, "Segment text cannot be empty")
                    return
                new_kind = (
                    str(body["kind"])
                    if "kind" in body and body["kind"] in ("opening", "say", "do", "story", "ai")
                    else None
                )
                text_changed = has_text and new_text != target.text
                kind_changed = new_kind is not None and new_kind != target.kind
                if text_changed or kind_changed:
                    push_undo_snapshot(story)
                    if text_changed and new_text is not None:
                        target.text = new_text
                        affected_ids = [s.id for s in story.segments[target_idx:]]
                        chronicle.rewind_for_removed_segments(story, affected_ids)
                    if kind_changed and new_kind is not None:
                        target.kind = new_kind
                    _bump_chronicle_epoch(story_id)
                    save_story(story)
            self._send_json(200, {"story": story.to_client_dict()})
            return

        self._send_error_json(404, "Unknown endpoint")

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]

        if not self._check_csrf_and_auth():
            return

        if not self._validate_api_resource_id(parsed.path):
            return

        if len(parts) == 3 and parts[0] == "api" and parts[1] == "scenarios":
            scenario_id = parts[2]
            with get_scenario_lock(scenario_id):
                deleted = delete_scenario(scenario_id)
            if not deleted:
                self._send_error_json(404, "Scenario not found")
                return
            self._send_json(200, {"deleted": True})
            return

        if len(parts) == 3 and parts[0] == "api" and parts[1] == "stories":
            story_id = parts[2]
            if self._reject_if_generating(story_id):
                return
            referenced_uploads: set[str] = set()
            with get_story_lock(story_id):
                if self._reject_if_generating(story_id):
                    return
                existing_story = load_story(story_id)
                if existing_story is not None:
                    for seg in existing_story.segments:
                        for att in (getattr(seg, "attachments", None) or []):
                            if isinstance(att, dict):
                                sname = str(att.get("stored_name") or "").strip()
                                if sname:
                                    referenced_uploads.add(sname)
                deleted = delete_story(story_id)
            if not deleted:
                self._send_error_json(404, "Story not found")
                return
            _cleanup_story_uploads(story_id, referenced_uploads)
            cancel_handle: _ChronicleCancelHandle | None = None
            with _chronicle_lock:
                _chronicle_epochs[story_id] = _chronicle_epochs.get(story_id, 0) + 1
                _chronicle_last_error.pop(story_id, None)
                _chronicle_last_meta.pop(story_id, None)
                _chronicle_pending.pop(story_id, None)
                cancel_handle = _chronicle_cancels.pop(story_id, None)
                if story_id in _chronicle_inflight:
                    _chronicle_deleted.add(story_id)
                else:
                    _chronicle_epochs.pop(story_id, None)
            if cancel_handle is not None:
                cancel_handle.cancel()
            try:
                _get_rag_index().delete_story(story_id)
            except Exception:
                pass
            try:
                _get_rpg_rag_index().delete_story(story_id)
            except Exception:
                pass
            self._send_json(200, {"deleted": True})
            return

        if len(parts) == 5 and parts[0] == "api" and parts[1] == "stories" and parts[3] == "segments":
            story_id, seg_id = parts[2], parts[4]
            if self._reject_if_generating(story_id):
                return
            with get_story_lock(story_id):
                if self._reject_if_generating(story_id):
                    return
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                if not delete_segment_by_id(story, seg_id):
                    self._send_error_json(404, "Segment not found")
                    return
                _bump_chronicle_epoch(story_id)
                save_story(story)
                if getattr(story, "mode", "rpg") == "chat":
                    try:
                        _get_rag_index().delete_segment(story_id, seg_id)
                    except Exception:
                        pass
                elif getattr(story, "lore_backend", "legacy") == "rag":
                    try:
                        _get_rpg_rag_index().rewind_for_segments(story_id, [seg_id])
                    except Exception:
                        pass
            self._send_json(200, {"story": story.to_client_dict()})
            return

        self._send_error_json(404, "Unknown endpoint")

    def _count_tokens(
        self,
        text: str,
        *,
        allow_remote: bool = True,
        cfg: dict[str, Any] | None = None,
    ) -> tuple[int, bool]:
        if not text:
            return 0, True
        if cfg is None:
            cfg = _active_endpoint()
        if not allow_remote or not _is_llama_cpp(cfg):
            return estimate_tokens(text), False
        active_url = _llama_root_url(str(cfg.get("llm_url") or LLM_URL))
        try:
            req = urllib.request.Request(
                f"{active_url}/tokenize",
                data=json.dumps({"content": text}).encode("utf-8"),
                headers=_llm_headers(str(cfg.get("api_key") or "")),
                method="POST",
            )
            with _safe_urlopen(req, timeout=1.5) as resp:
                data = json.loads(_read_bounded_bytes(resp).decode("utf-8"))
                return len(data.get("tokens") or []), True
        except urllib.error.HTTPError as e:
            e.close()
            return estimate_tokens(text), False
        except Exception:
            return estimate_tokens(text), False

    def _build_context_report(self, story: Story) -> dict[str, Any]:
        max_ctx = get_effective_max_context()
        is_rpg_mode = getattr(story, "mode", "rpg") != "chat"
        rpg_cfg = _load_rpg_rag_settings() if is_rpg_mode else {}
        report = inspect_story_context(
            story,
            max_context_limit=max_ctx,
            rag_index=(_get_rpg_rag_index() if is_rpg_mode else None),
            rag_mode=(rpg_cfg.get("rpg_rag_mode", "hybrid") if is_rpg_mode else "legacy"),
            embedding_cfg=(_resolve_rpg_embedding_cfg(story, rpg_cfg) if is_rpg_mode else None),
        )
        if max_ctx is not None:
            report["max_context"] = max_ctx
        active_cfg = _active_endpoint()
        remote_ok = True
        exact = True
        section_sum = 0
        for sec in report["sections"]:
            toks, is_exact = self._count_tokens(sec["text"], allow_remote=remote_ok, cfg=active_cfg)
            sec["tokens"] = toks
            if sec["text"] and not is_exact:
                remote_ok = False
                exact = False
            section_sum += toks

        messages = report.get("messages") or []
        actual_prompt_tokens = 0
        for msg in messages:
            content = str(msg.get("content") or "")
            m_toks, is_exact = self._count_tokens(content, allow_remote=remote_ok, cfg=active_cfg)
            if content and not is_exact:
                remote_ok = False
                exact = False
            actual_prompt_tokens += m_toks + _MESSAGE_FRAMING_TOKENS

        framing_delta = max(0, actual_prompt_tokens - section_sum)
        if framing_delta > 0:
            report["sections"].append({
                "key": "prompt_framing",
                "label": "Prompt Framing & Wrappers",
                "text": "",
                "tokens": framing_delta,
            })
        report["framing_tokens"] = framing_delta
        report["total_tokens"] = max(actual_prompt_tokens, section_sum)
        report["exact_tokens"] = exact
        return report

    def _handle_summarize(self, story_id: str) -> None:
        if self._reject_if_generating(story_id):
            return
        with get_story_lock(story_id):
            if self._reject_if_generating(story_id):
                return
            story = load_story(story_id)
            if story is None:
                self._send_error_json(404, "Story not found")
                return
            start_epoch = _get_chronicle_epoch(story_id)
            seg_count = len(story.segments)
            seg_texts = [s.text for s in story.segments if s.text.strip()]
            existing_summary = story.story_summary.strip()
            ctx_limit = resolve_context_limit(story.settings.context_length, get_effective_max_context())

        transcript = _trim_transcript_for_summary(seg_texts, existing_summary, ctx_limit, response_tokens=220)
        if not transcript:
            self._send_error_json(400, "Nothing to summarize yet.")
            return

        prompt_parts = []
        if existing_summary:
            prompt_parts.append(f"Existing summary:\n{existing_summary}")
        prompt_parts.append(f"Story transcript:\n{transcript}")
        prompt_parts.append(
            "Write a concise, factual 3-5 sentence Story Summary capturing the key events, character goals, current location, and unresolved threads. Output only the summary."
        )

        try:
            summary = _call_llm_oneshot(
                "You summarize RPG adventures concisely and accurately.",
                "\n\n".join(prompt_parts),
                max_tokens=220,
                timeout=60,
            )
        except urllib.error.HTTPError as e:
            _log_server_error("POST summarize", e)
            self._send_error_json(503, f"Could not summarize via LLM endpoint (HTTP {e.code})")
            return
        except Exception as e:
            _log_server_error("POST summarize", e)
            self._send_error_json(503, "Could not summarize via LLM endpoint")
            return

        if not summary:
            self._send_error_json(502, "LLM returned an empty summary")
            return

        with get_story_lock(story_id):
            if self._reject_if_generating(story_id):
                return
            if _get_chronicle_epoch(story_id) != start_epoch:
                self._send_error_json(409, "Story changed while summarizing; please retry")
                return
            latest = load_story(story_id)
            if latest is None:
                self._send_error_json(404, "Story not found")
                return
            latest.story_summary = summary
            latest.last_summarized_count = min(seg_count, len(latest.segments))
            save_story(latest)

        self._send_json(200, {"story_summary": summary, "story": latest.to_client_dict()})

    def _dismiss_prior_script_message(self, story: Story) -> None:
        """Mark prior turn's state.message dismissed without deleting it from script_state.

        Community scripts such as Auto-Cards compare state.message against their
        own previous value across turns, so keeping script_state['message'] intact
        while recording the dismissed text prevents stale banners from reappearing.
        """
        msg = (
            story.script_state.get("message")
            if isinstance(story.script_state, dict)
            else None
        )
        story.dismissed_script_message = str(msg) if msg else None

    def _reject_if_generating(self, story_id: str) -> bool:
        if _is_story_generating(story_id):
            self._send_error_json(409, "Cannot modify story while generation is in progress")
            return True
        return False

    @staticmethod
    def _apply_player_input_to_story(
        story: Story,
        mode: str,
        raw_text: str,
    ) -> tuple[Segment | None, bool]:
        formatted = format_player_text(
            mode,
            raw_text,
            third_person=story.third_person,
            character_name=story.character_name,
        )
        hook_res = run_story_scripts(story, "input", formatted)
        mod_text = hook_res.get("text")
        if hook_res.get("stop") or mod_text is None or not str(mod_text).strip():
            save_story(story)
            return None, bool(hook_res.get("stop"))
        push_undo_snapshot(story)
        seg = Segment(
            id=uuid.uuid4().hex[:10],
            kind=mode,
            text=str(mod_text).strip(),
            raw_input=raw_text.strip(),
        )
        story.segments.append(seg)
        save_story(story)
        return seg, False

    def _run_story_mutator(
        self,
        story_id: str,
        mutate_fn: Any,
        result_key: str,
    ) -> None:
        if self._reject_if_generating(story_id):
            return
        with get_story_lock(story_id):
            if self._reject_if_generating(story_id):
                return
            story = load_story(story_id)
            if story is None:
                self._send_error_json(404, "Story not found")
                return
            result = mutate_fn(story)
            if result:
                _bump_chronicle_epoch(story_id)
                save_story(story)
                if getattr(story, "mode", "rpg") == "chat":
                    _sync_rag_story(story_id)
        self._send_json(200, {result_key: result, "story": story.to_client_dict()})

    def _handle_chat_upload(self, story_id: str, body: dict[str, Any]) -> None:
        if not _upload_semaphore.acquire(blocking=False):
            self._send_error_json(429, "Too many concurrent uploads; try again shortly")
            return
        try:
            story = load_story(story_id)
            if story is None:
                self._send_error_json(404, "Story not found")
                return
            raw_name = str(body.get("name") or "").strip()
            b64_data = str(body.get("data_b64") or "").strip()
            if not raw_name or not b64_data:
                self._send_error_json(400, "name and data_b64 are required")
                return
            if "," in b64_data and b64_data.startswith("data:"):
                b64_data = b64_data.split(",", 1)[1]
            safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(raw_name).name).strip("._") or "file"
            ext = Path(safe_base).suffix.lower()
            if ext not in rag.ALLOWED_UPLOAD_EXTENSIONS:
                self._send_error_json(400, f"Unsupported file type: {ext or '(none)'}")
                return
            try:
                raw_bytes = base64.b64decode(b64_data, validate=True)
            except Exception:
                self._send_error_json(400, "Invalid base64 payload")
                return
            if len(raw_bytes) > 15 * 1024 * 1024:
                self._send_error_json(413, "File exceeds 15 MB limit")
                return
            with _upload_quota_lock:
                UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
                total_used = 0
                try:
                    for p in UPLOADS_DIR.iterdir():
                        if p.is_file() and not p.is_symlink():
                            try:
                                total_used += p.stat().st_size
                            except OSError:
                                pass
                except OSError:
                    pass
                if total_used + len(raw_bytes) > MAX_UPLOADS_TOTAL_BYTES:
                    self._send_error_json(507, "Upload storage quota exceeded")
                    return
                fid = uuid.uuid4().hex[:12]
                stored_name = f"{story_id}_{fid}_{safe_base}"
                dest = UPLOADS_DIR / stored_name
                dest.write_bytes(raw_bytes)
            is_img = ext in rag.IMAGE_EXTENSIONS
            mime = str(body.get("mime") or mimetypes.guess_type(stored_name)[0] or "application/octet-stream")
            att: dict[str, Any] = {
                "id": fid,
                "name": Path(raw_name).name,
                "stored_name": stored_name,
                "url": f"/api/uploads/{stored_name}",
                "mime": mime,
                "size": len(raw_bytes),
                "kind": "image" if is_img else "doc",
            }
            if not is_img:
                att["extracted_text"] = rag.extract_attachment_text(dest)
            self._send_json(200, {"attachment": att})
        finally:
            _upload_semaphore.release()

    def _handle_append(self, story_id: str, body: dict[str, Any]) -> None:
        if self._reject_if_generating(story_id):
            return
        mode = str(body.get("mode") or "")
        raw_text = str(body.get("text") or "")
        if mode not in ("say", "do", "story"):
            self._send_error_json(400, "Mode must be one of: say, do, story")
            return
        if not raw_text.strip():
            self._send_error_json(400, "Text cannot be empty")
            return

        with get_story_lock(story_id):
            if self._reject_if_generating(story_id):
                return
            story = load_story(story_id)
            if story is None:
                self._send_error_json(404, "Story not found")
                return
            self._dismiss_prior_script_message(story)
            seg, was_stopped = self._apply_player_input_to_story(story, mode, raw_text)
            if seg is None:
                self._send_json(
                    200,
                    {
                        "stopped": was_stopped,
                        "segment": None,
                        "story": story.to_client_dict(),
                    },
                )
                return

        self._send_json(200, {"segment": seg.__dict__, "story": story.to_client_dict()})

    def _handle_undo(self, story_id: str) -> None:
        self._run_story_mutator(story_id, undo_story, "undone")

    def _handle_redo(self, story_id: str) -> None:
        self._run_story_mutator(story_id, redo_story, "redone")

    def _handle_erase_last(self, story_id: str) -> None:
        self._run_story_mutator(story_id, erase_last_segment, "erased")

    def _handle_retry_cycle(
        self,
        story_id: str,
        direction: int = 1,
        variant_idx: int | None = None,
    ) -> None:
        self._run_story_mutator(
            story_id,
            lambda s: cycle_retry_variant(s, direction, variant_idx=variant_idx),
            "changed",
        )

    def _handle_generate_story_card(self, story_id: str, body: dict[str, Any]) -> None:
        story = load_story(story_id)
        if story is None:
            self._send_error_json(404, "Story not found")
            return
        title = str(body.get("title") or "").strip()
        card_type = str(body.get("card_type") or "Custom").strip()
        if not title:
            self._send_error_json(400, "Card title is required to generate an entry")
            return
        cmd_template = str(
            body.get("command")
            or f"Write a concise, factual 2-4 sentence RPG Story Card entry for {card_type} '{{{{title}}}}' consistent with the story context."
        ).strip()
        command = cmd_template.replace("{{title}}", title)
        context_bits = []
        if story.world_description.strip():
            context_bits.append(f"World Description:\n{story.world_description.strip()}")
        effective_plot = _effective_plot_essentials(story)
        if effective_plot:
            context_bits.append(f"Plot Essentials:\n{effective_plot}")
        recent = "\n\n".join(s.text for s in story.segments[-6:] if s.text.strip())
        if recent:
            context_bits.append(f"Recent Story:\n{recent}")
        context_bits.append(f"Card Type: {card_type}\nCard Name: {title}\nTask: {command}")
        try:
            entry = _call_llm_oneshot(
                "You create concise, evocative RPG Story Card entries without spoilers or meta commentary.",
                "\n\n".join(context_bits),
                max_tokens=220,
            )
        except urllib.error.HTTPError as e:
            e.close()
            _log_server_error("POST generate story card", e)
            self._send_error_json(502, f"Could not generate Story Card entry (HTTP {e.code})")
            return
        except Exception as e:
            _log_server_error("POST generate story card", e)
            self._send_error_json(502, "Could not generate Story Card entry")
            return
        wrap = str(body.get("wrap") or "")
        if wrap == "{}" and entry and not (entry.startswith("{") and entry.endswith("}")):
            entry = f"{{{entry}}}"
        elif wrap == "[]" and entry and not (entry.startswith("[") and entry.endswith("]")):
            entry = f"[{entry}]"
        self._send_json(200, {"entry": entry})

    def _handle_erase_to_here(self, story_id: str, seg_id: str) -> None:
        self._run_story_mutator(story_id, lambda s: erase_to_here(s, seg_id), "erased")

    def _handle_rewind_to_cursor(self, story_id: str, seg_id: str, text_before: str) -> None:
        self._run_story_mutator(
            story_id,
            lambda s: rewind_to_cursor(s, seg_id, text_before),
            "rewound",
        )

    def _handle_generate_stream(self, story_id: str, body: dict[str, Any]) -> None:
        job, conflict = _reserve_generation_job_for_stream(story_id)
        if conflict == "chronicle":
            self._send_error_json(409, "Background generation is running, please wait")
            return
        if conflict == "capacity":
            self._send_error_json(429, "Too many concurrent generations; try again shortly")
            return
        if job is None:
            self._send_error_json(409, "Generation already in progress for this story")
            return

        started = False
        try:
            mode = body.get("mode")
            raw_text = str(body.get("text") or "")
            retry = bool(body.get("retry", False))
            retry_instructions = str(body.get("retry_instructions") or "").strip()
            req_attachments = body.get("attachments") if isinstance(body.get("attachments"), list) else []
            search_enabled = bool(body.get("search_enabled", False))
            deep_recall = bool(body.get("deep_recall", False))
            if mode is not None and mode not in ("say", "do", "story", "guide"):
                self._send_error_json(400, "Mode must be one of: say, do, story, guide")
                return
            if mode == "guide" and not raw_text.strip():
                self._send_error_json(400, "Guide text cannot be empty")
                return

            user_seg: Segment | None = None
            popped_retry_seg: Segment | None = None
            retry_chronicle_cps: Any = None
            input_stopped = False
            guide_text = ""
            previous_draft = ""
            prior_variants: list[str] = []
            chat_meta: dict[str, Any] = {}
            is_chat_story = False
            with get_story_lock(story_id):
                story = load_story(story_id)
                if story is None:
                    self._send_error_json(404, "Story not found")
                    return
                is_chat_story = getattr(story, "mode", "rpg") == "chat"
                self._dismiss_prior_script_message(story)

                if mode is not None and (raw_text.strip() or (is_chat_story and req_attachments)):
                    if mode == "guide":
                        hook_res = run_story_scripts(story, "input", raw_text.strip())
                        if hook_res.get("stop"):
                            input_stopped = True
                            save_story(story)
                        else:
                            mod_guide = hook_res.get("text")
                            guide_text = (raw_text if mod_guide is None else str(mod_guide)).strip()
                    elif is_chat_story:
                        push_undo_snapshot(story)
                        clean_text = raw_text.strip()
                        if not clean_text and req_attachments:
                            clean_text = " ".join(
                                f"[Attachment: {a.get('name', 'file')}]"
                                for a in req_attachments if isinstance(a, dict)
                            )
                        user_seg = Segment(
                            id=uuid.uuid4().hex[:10],
                            kind="say",
                            text=clean_text,
                            raw_input=raw_text,
                            attachments=[dict(a) for a in req_attachments if isinstance(a, dict)],
                        )
                        story.segments.append(user_seg)
                        story.updated_at = time.time()
                        save_story(story)
                    else:
                        user_seg, _ = self._apply_player_input_to_story(story, str(mode), raw_text)
                        if user_seg is None:
                            input_stopped = True
                elif retry and story.segments and story.segments[-1].kind == "ai":
                    push_undo_snapshot(story)
                    _bump_chronicle_epoch(story_id)
                    if isinstance(story.script_state, dict) and "chronicle_checkpoints" in story.script_state:
                        retry_chronicle_cps = copy.deepcopy(story.script_state["chronicle_checkpoints"])
                    popped_retry_seg = story.segments.pop()
                    chronicle.rewind_for_removed_segments(story, [popped_retry_seg.id])
                    if getattr(story, "mode", "rpg") != "chat":
                        _get_rpg_rag_index().rewind_for_segments(story.id, [popped_retry_seg.id])
                    previous_draft = popped_retry_seg.text
                    prior_variants = (
                        list(popped_retry_seg.variants)
                        if popped_retry_seg.variants
                        else ([popped_retry_seg.text] if popped_retry_seg.text.strip() else [])
                    )
                    save_story(story)
                settings = story.settings

            context_stopped = False
            replaced_wholesale = False
            has_inline_script_prefix = False
            used_memory_ids: set[str] = set()
            messages: list[dict[str, str]] = []
            if not input_stopped:
                # Run endpoint discovery probes outside get_story_lock (#33).
                active_cfg = _active_endpoint()
                max_ctx = get_effective_max_context()
                resolved_model = _resolve_model_name(active_cfg)

                with get_story_lock(story_id):
                    latest_story = load_story(story_id)
                    if latest_story is None:
                        self._send_error_json(404, "Story not found")
                        return
                    story = latest_story
                    eff_for_plan, thinking_for_plan = _resolve_story_reasoning_effort(
                        story.settings, active_cfg, model_id=resolved_model
                    )
                    rpg_cfg = _load_rpg_rag_settings()
                    is_rpg_mode = (getattr(story, "mode", "rpg") != "chat")
                    plan = build_context_plan(
                        story,
                        apply_context_scripts=True,
                        bump_memory_uses=False,
                        guide_text=guide_text,
                        retry_instructions=retry_instructions,
                        previous_draft=previous_draft,
                        max_context_limit=max_ctx,
                        thinking_active=thinking_for_plan,
                        reasoning_effort_override=eff_for_plan,
                        rag_index=(_get_rpg_rag_index() if is_rpg_mode else None),
                        rag_mode=(rpg_cfg.get("rpg_rag_mode", "hybrid") if is_rpg_mode else "legacy"),
                        embedding_cfg=(_resolve_rpg_embedding_cfg(story, rpg_cfg) if is_rpg_mode else None),
                    )
                    context_stopped = bool(plan.get("script_stop"))
                    replaced_wholesale = bool(plan.get("replaced_wholesale", False))
                    has_inline_script_prefix = bool(plan.get("has_inline_script_prefix", False))
                    if not context_stopped:
                        used_memory_ids = {
                            m["id"] for m in plan.get("used_memories", []) if isinstance(m, dict) and m.get("id")
                        }
                    messages = plan["messages"]
                    kept_seg_ids = set(plan.get("kept_segment_ids") or [])
                    settings = story.settings
                    story.last_generation_context = {
                        "context_limit": plan["context_limit"],
                        "sections": plan["sections"],
                        "triggered_cards": plan["triggered_cards"],
                        "card_reasons": plan.get("card_reasons", []),
                        "rag_mode": plan.get("rag_mode", "legacy"),
                        "rag_latency_ms": plan.get("rag_latency_ms", 0.0),
                        "rag_used_tokens": plan.get("rag_used_tokens", 0),
                        "rag_budget_tokens": plan.get("rag_budget_tokens", 0),
                        "used_memories": plan["used_memories"],
                        "warnings": plan.get("warnings", []),
                        "reserved_response_tokens": plan.get("reserved_response_tokens", settings.max_tokens),
                        "messages": messages,
                        "guide_text": guide_text,
                        "retry_instructions": retry_instructions,
                        "removed_context": [],
                        "captured_at": time.time(),
                    }
                    save_story(story)

                # Chat mode: auto-RAG recall (outside lock) + optional DeepSeek-style web search + attachments
                if not context_stopped and is_chat_story:
                    query_basis = (
                        user_seg.text
                        if user_seg is not None
                        else _preceding_user_text(story, story.segments[-1].id) if story.segments else ""
                    )
                    recalled_hits: list[dict[str, Any]] = []
                    rag_query = query_basis
                    if query_basis.strip():
                        if deep_recall:
                            job.emit("chat_status", {"status": "Rewriting memory query..."})
                            recent_ctx = "\n".join(
                                f"{'USER' if s.kind != 'ai' else 'ASST'}: {s.text[:220]}"
                                for s in story.segments[-4:-1]
                            )
                            rag_query = _rewrite_rag_query(active_cfg, resolved_model, recent_ctx, query_basis)
                        try:
                            recalled_hits = _get_rag_index().search(
                                story_id,
                                rag_query,
                                top_k=6,
                                max_tokens=1800,
                                exclude_segment_ids=kept_seg_ids,
                                min_bm25=0.35,
                                use_rerank=True,
                            )
                        except Exception as exc:
                            print(f"[rag] search error: {exc}", file=sys.stderr)
                    ephemeral_blocks: list[str] = []
                    rag_text = rag.format_rag_context_block(recalled_hits)
                    if rag_text:
                        ephemeral_blocks.append(rag_text)
                        chat_meta["recalled"] = [
                            {
                                "id": h["id"],
                                "segment_id": h["segment_id"],
                                "date_label": h["date_label"],
                                "role": h["role"],
                                "msg_ref": h["msg_ref"],
                                "snippet": h["text"][:180],
                                "muted": h["muted"],
                                "superseded": bool(h.get("superseded_by")),
                                "via": h.get("via") or "bm25",
                                "score": h["score"],
                            }
                            for h in recalled_hits
                        ]

                    if search_enabled and query_basis.strip():
                        job.emit("chat_status", {"status": "Planning web search..."})
                        planned_q = _plan_search_queries(active_cfg, resolved_model, query_basis)
                        job.emit("chat_status", {"status": f"Searching: {', '.join(planned_q)}"})
                        ws_res = rag.deepseek_style_search(
                            planned_q,
                            user_question=query_basis,
                            max_total_results=6,
                            open_top_n=2,
                            excerpt_chars=3000,
                        )
                        web_block = rag.format_web_results_block(ws_res.get("results") or [])
                        if web_block:
                            ephemeral_blocks.append(web_block)
                        chat_meta["search_queries"] = ws_res.get("queries") or []
                        chat_meta["search_provider"] = ws_res.get("provider") or "none"
                        chat_meta["sources"] = [
                            {
                                "title": r.get("title", ""),
                                "url": r.get("url", ""),
                                "domain": r.get("domain", ""),
                                "snippet": r.get("snippet", ""),
                            }
                            for r in (ws_res.get("results") or [])
                        ]

                    if ephemeral_blocks:
                        messages = [dict(m) for m in messages]
                        prefix = "\n\n".join(ephemeral_blocks)
                        target_idx = next(
                            (i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"),
                            -1,
                        )
                        if target_idx >= 0 and isinstance(messages[target_idx].get("content"), str):
                            messages[target_idx]["content"] = f"{prefix}\n\n{messages[target_idx]['content']}"
                        else:
                            messages.append({"role": "user", "content": prefix})

                    if user_seg is not None and user_seg.attachments:
                        messages = [dict(m) for m in messages]
                        _attach_images_to_messages(messages, user_seg.attachments)

                    if chat_meta:
                        job.emit("chat_meta", chat_meta)

            if input_stopped or context_stopped:
                _release_generation_job(story_id, job)
                self._send_sse_headers()
                if user_seg is not None:
                    self._send_sse_event("user_segment", {"segment": user_seg.__dict__})
                self._send_sse_event("done", {"segment": None, "reasoning": "", "story": story.to_client_dict()})
                return

            if user_seg is not None:
                job.emit("user_segment", {"segment": user_seg.__dict__})
            elif retry:
                job.emit("story_sync", {"story": story.to_client_dict()})

            t = threading.Thread(
                target=_run_generation_job,
                kwargs={
                    "job": job,
                    "story": story,
                    "messages": messages,
                    "settings": settings,
                    "user_seg": user_seg,
                    "retry": retry,
                    "guide_text": guide_text,
                    "prior_variants": prior_variants,
                    "used_memory_ids": used_memory_ids,
                    "replaced_wholesale": replaced_wholesale,
                    "has_inline_script_prefix": has_inline_script_prefix,
                    "popped_retry_seg": popped_retry_seg,
                    "retry_chronicle_cps": retry_chronicle_cps,
                    "chat_meta": chat_meta if chat_meta else None,
                },
                daemon=True,
            )
            t.start()
            started = True
        finally:
            if not started:
                _release_generation_job(story_id, job)

        self._stream_job_sse(job)


class _ThinkTagStreamSplitter:
    """Split inline <think>...</think> blocks out of streamed content into reasoning (#67)."""

    _OPEN = "<think>"
    _CLOSE = "</think>"
    _OPEN_RE = re.compile(r"<think>", re.IGNORECASE)
    _CLOSE_RE = re.compile(r"</think>", re.IGNORECASE)

    def __init__(self) -> None:
        self.in_think = False
        self._buf = ""
        self._had_visible = False
        self._just_closed = False

    def _emit_visible(self, text: str, out: list[str]) -> None:
        if not text:
            return
        if self._just_closed and not self._had_visible:
            text = text.lstrip()
            if not text:
                return
        self._had_visible = True
        self._just_closed = False
        out.append(text)

    @staticmethod
    def _trailing_prefix_len(text: str, tag: str) -> int:
        max_k = min(len(text), len(tag) - 1)
        for k in range(max_k, 0, -1):
            tail = text[-k:]
            if tail.isascii() and tail.lower() == tag[:k]:
                return k
        return 0

    def feed(self, chunk: str) -> tuple[str, str]:
        if not chunk:
            return "", ""
        self._buf += chunk
        vis_parts: list[str] = []
        think_parts: list[str] = []
        while self._buf:
            if not self.in_think:
                m = self._OPEN_RE.search(self._buf)
                if m is not None:
                    self._emit_visible(self._buf[:m.start()], vis_parts)
                    self._buf = self._buf[m.end():]
                    self.in_think = True
                    continue
                hold = self._trailing_prefix_len(self._buf, self._OPEN)
                cut = len(self._buf) - hold
                if cut > 0:
                    self._emit_visible(self._buf[:cut], vis_parts)
                    self._buf = self._buf[cut:]
                break
            else:
                m = self._CLOSE_RE.search(self._buf)
                if m is not None:
                    if m.start() > 0:
                        think_parts.append(self._buf[:m.start()])
                    self._buf = self._buf[m.end():]
                    self.in_think = False
                    self._just_closed = True
                    continue
                hold = self._trailing_prefix_len(self._buf, self._CLOSE)
                cut = len(self._buf) - hold
                if cut > 0:
                    think_parts.append(self._buf[:cut])
                    self._buf = self._buf[cut:]
                break
        return "".join(vis_parts), "".join(think_parts)

    def flush(self) -> tuple[str, str]:
        if not self._buf:
            return "", ""
        rem = self._buf
        self._buf = ""
        if self.in_think:
            return "", rem
        vis_parts: list[str] = []
        self._emit_visible(rem, vis_parts)
        return "".join(vis_parts), ""


def _run_generation_job(
    *,
    job: _GenerationJob,
    story: Story,
    messages: list[dict[str, str]],
    settings: StorySettings,
    user_seg: Segment | None,
    retry: bool,
    guide_text: str,
    prior_variants: list[str],
    used_memory_ids: set[str],
    replaced_wholesale: bool = False,
    has_inline_script_prefix: bool = False,
    popped_retry_seg: Segment | None = None,
    retry_chronicle_cps: Any = None,
    chat_meta: dict[str, Any] | None = None,
) -> None:
    """Execute one LLM generation in the background, decoupled from client socket lifetime."""
    story_id = job.story_id
    retry_restored = False

    def _restore_popped_retry() -> None:
        nonlocal retry_restored, story
        if popped_retry_seg is None or retry_restored:
            return
        retry_restored = True
        with get_story_lock(story_id):
            latest = load_story(story_id)
            if latest is None:
                return
            if latest.undo_stack:
                snap = latest.undo_stack.pop()
                _restore_story_snapshot(latest, snap)
            else:
                latest.segments.append(popped_retry_seg)
            if retry_chronicle_cps is not None and isinstance(latest.script_state, dict):
                latest.script_state["chronicle_checkpoints"] = copy.deepcopy(retry_chronicle_cps)
            _bump_chronicle_epoch(story_id)
            save_story(latest)
            story = latest
        job.emit("story_sync", {"story": story.to_client_dict()})

    try:
        cfg = _active_endpoint()
        active_url = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
        api_key = str(cfg.get("api_key") or "")
        chat_url = _v1_url(active_url, "/chat/completions")

        effort, thinking_on = _resolve_story_reasoning_effort(settings, cfg)

        is_continue = (
            user_seg is None
            and not retry
            and not guide_text.strip()
        )
        is_continue_ai = (
            is_continue
            and bool(story.segments)
            and story.segments[-1].kind == "ai"
            and not settings.raw_model_output
            and not replaced_wholesale
        )
        continue_recent = (
            [s.text for s in story.segments[-4:] if s.text.strip()]
            if is_continue_ai
            else []
        )
        prefix_flushed = not is_continue_ai
        pre_removed_sentences: list[str] = []

        collected_tokens: list[str] = []
        streamed_parts: list[str] = []
        collected_chars = 0
        collected_reasoning: list[str] = []
        finish_reason: str | None = None
        cancelled = False

        def _flush_continue_prefix() -> None:
            nonlocal prefix_flushed, collected_tokens, pre_removed_sentences
            if prefix_flushed:
                return
            prefix_flushed = True
            raw_prefix = "".join(collected_tokens)
            cleaned_prefix, pre_removed = remove_repeated_leading_sentences(
                raw_prefix, continue_recent
            )
            if pre_removed:
                pre_removed_sentences.extend(pre_removed)
                collected_tokens = [cleaned_prefix] if cleaned_prefix else []
                out_tok = cleaned_prefix
            else:
                out_tok = raw_prefix
            if out_tok:
                streamed_parts.append(out_tok)
                job.emit("token", {"token": out_tok})

        def _stream_llm_turn(
            turn_payload: dict[str, Any],
            *,
            max_content_tokens: int | None = None,
            defer_count_until_prefix_closed: bool = False,
        ) -> tuple[bool, str | None, bool]:
            """Stream one /chat/completions turn, returning (ok, finish_reason, cancelled)."""
            nonlocal collected_chars
            turn_finish_reason: str | None = None
            content_quarters_seen = 0
            usage_content_tokens = 0
            prefix_mode_decided = not defer_count_until_prefix_closed
            in_script_prefix = False
            prefix_paren_depth = 0
            prefix_chars_skipped = 0
            _SCRIPT_PREFIX_RE = re.compile(r"^\(\s*(?:\(|[a-zA-Z_][\w-]*\s*[=:])")
            _SCRIPT_PREFIX_PENDING_RE = re.compile(r"^\(\s*(?:[a-zA-Z_][\w-]*)?\s*$")
            think_splitter = (
                _ThinkTagStreamSplitter()
                if (not settings.raw_model_output and not replaced_wholesale)
                else None
            )
            stream_deadline = time.monotonic() + STREAM_TOTAL_DEADLINE_SECONDS

            def _accept_visible_token(vis_tok: str) -> bool:
                nonlocal collected_chars, content_quarters_seen, prefix_mode_decided
                nonlocal in_script_prefix, prefix_paren_depth, prefix_chars_skipped
                nonlocal turn_finish_reason
                collected_tokens.append(vis_tok)
                collected_chars += len(vis_tok)
                if not prefix_mode_decided:
                    stripped_so_far = "".join(collected_tokens).lstrip()
                    if stripped_so_far:
                        if stripped_so_far.startswith("("):
                            if _SCRIPT_PREFIX_RE.match(stripped_so_far):
                                prefix_mode_decided = True
                                in_script_prefix = True
                                for idx_ch, ch in enumerate(stripped_so_far):
                                    if ch == "(":
                                        prefix_paren_depth += 1
                                    elif ch == ")":
                                        prefix_paren_depth -= 1
                                        if prefix_paren_depth <= 0:
                                            in_script_prefix = False
                                            content_quarters_seen += _token_quarters(
                                                stripped_so_far[idx_ch + 1:]
                                            )
                                            break
                                if in_script_prefix:
                                    prefix_chars_skipped = len(stripped_so_far)
                            elif (
                                len(stripped_so_far) >= 24
                                or ")" in stripped_so_far
                                or not _SCRIPT_PREFIX_PENDING_RE.match(stripped_so_far)
                            ):
                                prefix_mode_decided = True
                                content_quarters_seen += _token_quarters(stripped_so_far)
                        else:
                            prefix_mode_decided = True
                            content_quarters_seen += _token_quarters(stripped_so_far)
                elif in_script_prefix:
                    for idx_ch, ch in enumerate(vis_tok):
                        prefix_chars_skipped += 1
                        if ch == "(":
                            prefix_paren_depth += 1
                        elif ch == ")":
                            prefix_paren_depth -= 1
                            if prefix_paren_depth <= 0:
                                in_script_prefix = False
                                content_quarters_seen += _token_quarters(vis_tok[idx_ch + 1:])
                                break
                        elif prefix_chars_skipped >= 2048:
                            in_script_prefix = False
                            content_quarters_seen += _token_quarters(vis_tok[idx_ch + 1:])
                            break
                else:
                    content_quarters_seen += _token_quarters(vis_tok)
                if not prefix_flushed:
                    if collected_chars >= 100:
                        _flush_continue_prefix()
                else:
                    streamed_parts.append(vis_tok)
                    job.emit("token", {"token": vis_tok})
                if (
                    max_content_tokens is not None
                    and max_content_tokens > 0
                    and prefix_mode_decided
                    and not in_script_prefix
                ):
                    est_tokens = (content_quarters_seen + 3) // 4 if content_quarters_seen > 0 else 0
                    eff_usage = 0 if defer_count_until_prefix_closed else usage_content_tokens
                    if max(est_tokens, eff_usage) >= max_content_tokens:
                        turn_finish_reason = "length"
                        return True
                return False

            _thread_generation_job.job = job
            try:
                req = urllib.request.Request(
                    chat_url,
                    data=json.dumps(turn_payload).encode("utf-8"),
                    headers=_llm_headers(api_key),
                    method="POST",
                )
                with _safe_urlopen(req, timeout=180) as resp:
                    if resp.status != 200:
                        err_raw = b""
                        try:
                            err_raw = _read_bounded_bytes(resp, _MAX_UPSTREAM_ERROR_BYTES)
                        except Exception:
                            pass
                        detail = _extract_upstream_error_detail(err_raw) if 400 <= resp.status < 500 else ""
                        _logger.warning("LLM stream returned HTTP %s", resp.status)
                        msg = f"LLM returned HTTP {resp.status}: {detail}" if detail else f"LLM returned HTTP {resp.status}"
                        job.emit("error", {"message": msg})
                        return False, None, False

                    while True:
                        if job.cancel_event.is_set():
                            return False, turn_finish_reason, True
                        remaining_s = stream_deadline - time.monotonic()
                        if remaining_s <= 0:
                            job.emit(
                                "error",
                                {"message": "LLM stream exceeded maximum total duration"},
                            )
                            return False, turn_finish_reason, False
                        sock = job._active_sock
                        if sock is not None and remaining_s < 180.0:
                            try:
                                sock.settimeout(max(0.05, remaining_s))
                            except Exception:
                                pass
                        raw_line = resp.readline(_MAX_SSE_LINE_BYTES + 1)
                        if job.cancel_event.is_set():
                            return False, turn_finish_reason, True
                        if time.monotonic() >= stream_deadline:
                            job.emit(
                                "error",
                                {"message": "LLM stream exceeded maximum total duration"},
                            )
                            return False, turn_finish_reason, False
                        if not raw_line:
                            break
                        if len(raw_line) > _MAX_SSE_LINE_BYTES:
                            job.emit("error", {"message": "Upstream stream line exceeded size limit"})
                            return False, turn_finish_reason, False
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        if isinstance(chunk, dict) and chunk.get("error"):
                            err_obj = chunk["error"]
                            err_msg = (
                                str(err_obj.get("message") or err_obj)
                                if isinstance(err_obj, dict)
                                else str(err_obj)
                            )
                            job.emit("error", {"message": f"LLM stream error: {err_msg[:300]}"})
                            return False, "error", False

                        choices = chunk.get("choices") if isinstance(chunk, dict) else None
                        if not isinstance(choices, list) or not choices:
                            continue
                        first_choice = choices[0] if isinstance(choices[0], dict) else {}
                        if first_choice.get("error") or first_choice.get("finish_reason") == "error":
                            err_obj = first_choice.get("error") or "Upstream returned finish_reason=error"
                            err_msg = (
                                str(err_obj.get("message") or err_obj)
                                if isinstance(err_obj, dict)
                                else str(err_obj)
                            )
                            job.emit("error", {"message": f"LLM stream error: {err_msg[:300]}"})
                            return False, "error", False
                        if first_choice.get("finish_reason"):
                            turn_finish_reason = first_choice.get("finish_reason")
                        raw_delta = first_choice.get("delta")
                        delta = raw_delta if isinstance(raw_delta, dict) else {}

                        r_tok = delta.get("reasoning_content") or delta.get("reasoning")
                        if isinstance(r_tok, str) and r_tok:
                            collected_reasoning.append(r_tok)
                            job.emit("reasoning", {"token": r_tok})

                        usage = chunk.get("usage")
                        if isinstance(usage, dict):
                            comp_tok = usage.get("completion_tokens")
                            if isinstance(comp_tok, (int, float)) and comp_tok > 0:
                                details = usage.get("completion_tokens_details")
                                reason_tok = (
                                    details.get("reasoning_tokens", 0)
                                    if isinstance(details, dict)
                                    else 0
                                )
                                if isinstance(reason_tok, (int, float)) and reason_tok > 0:
                                    usage_content_tokens = max(0, int(comp_tok) - int(reason_tok))
                                elif not collected_reasoning:
                                    usage_content_tokens = int(comp_tok)

                        tok = delta.get("content")
                        if isinstance(tok, str) and tok:
                            if think_splitter is not None:
                                vis_tok, think_tok = think_splitter.feed(tok)
                                if think_tok:
                                    collected_reasoning.append(think_tok)
                                    job.emit("reasoning", {"token": think_tok})
                                if vis_tok and _accept_visible_token(vis_tok):
                                    break
                            elif _accept_visible_token(tok):
                                break
                    if think_splitter is not None:
                        rem_vis, rem_think = think_splitter.flush()
                        if rem_think:
                            collected_reasoning.append(rem_think)
                            job.emit("reasoning", {"token": rem_think})
                        if rem_vis:
                            _accept_visible_token(rem_vis)
                    return True, turn_finish_reason, False
            except urllib.error.HTTPError as e:
                err_raw = b""
                with e:
                    try:
                        err_raw = _read_bounded_bytes(e, _MAX_UPSTREAM_ERROR_BYTES)
                    except Exception:
                        pass
                _log_server_error("LLM stream HTTPError", e)
                detail = _extract_upstream_error_detail(err_raw) if 400 <= e.code < 500 else ""
                msg = f"LLM returned HTTP {e.code}: {detail}" if detail else f"LLM returned HTTP {e.code}"
                job.emit("error", {"message": msg})
                return False, None, False
            except Exception as e:
                if job.cancel_event.is_set():
                    return False, turn_finish_reason, True
                _log_server_error("LLM stream error", e)
                job.emit(
                    "error",
                    {"message": f"Could not reach LLM endpoint at {active_url}."},
                )
                return False, None, False
            finally:
                job.clear_socket()
                _thread_generation_job.job = None

        def _available_ctx() -> tuple[int, int]:
            c_limit = resolve_context_limit(settings.context_length, get_effective_max_context())
            p_est = sum(estimate_tokens(str(m.get("content") or "")) + _MESSAGE_FRAMING_TOKENS for m in messages)
            return c_limit, max(settings.max_tokens, c_limit - p_est)

        story_slot = 0 if (_is_llama_cpp(cfg) and _probe_llama_slot_count(cfg) >= 2) else None

        if replaced_wholesale:
            # Wholesale script turns (e.g., Auto-Cards card/memory generation) use a separate/unlimited budget (#11)
            payload = _build_chat_payload(
                cfg,
                messages,
                stream=True,
                temperature=settings.temperature,
                max_tokens=settings.script_max_tokens,
                top_p=settings.top_p,
                top_k=settings.top_k,
                repeat_penalty=settings.repeat_penalty,
                presence_penalty=settings.presence_penalty,
                frequency_penalty=settings.frequency_penalty,
                enable_thinking=thinking_on,
                reasoning_effort=effort,
                reasoning_budget_tokens=settings.thinking_max_tokens,
                exact_max_tokens=True,
                id_slot=story_slot,
            )
            ok, finish_reason, cancelled = _stream_llm_turn(
                payload,
                max_content_tokens=None,
            )
        elif thinking_on:
            # Single-turn generation keeps token-0 reasoning_effort constant for KV prompt caching
            # while enforcing Thinking Limit (reasoning_budget_tokens) and Response Length independently.
            ctx_limit, available_ctx = _available_ctx()
            raw_req_eff = (settings.reasoning_effort or "").strip().lower()
            budget_effort = (
                raw_req_eff
                if (effort == "on" and raw_req_eff in THINKING_HEADROOM and raw_req_eff != "on")
                else effort
            )
            upstream_max_tokens = _effective_upstream_max_tokens(
                settings.max_tokens,
                budget_effort,
                available_context_tokens=available_ctx,
                thinking_max_tokens=settings.thinking_max_tokens,
                ctx_limit=ctx_limit,
            )
            effective_thinking_budget = settings.thinking_max_tokens
            if effective_thinking_budget is None and _is_llama_cpp(cfg):
                effective_thinking_budget = max(1, upstream_max_tokens - settings.max_tokens)
            payload = _build_chat_payload(
                cfg,
                messages,
                stream=True,
                temperature=settings.temperature,
                max_tokens=upstream_max_tokens,
                top_p=settings.top_p,
                top_k=settings.top_k,
                repeat_penalty=settings.repeat_penalty,
                presence_penalty=settings.presence_penalty,
                frequency_penalty=settings.frequency_penalty,
                enable_thinking=thinking_on,
                reasoning_effort=effort,
                reasoning_budget_tokens=effective_thinking_budget,
                exact_max_tokens=True,
                id_slot=story_slot,
            )
            ok, finish_reason, cancelled = _stream_llm_turn(
                payload,
                max_content_tokens=settings.max_tokens,
                defer_count_until_prefix_closed=has_inline_script_prefix,
            )
        elif has_inline_script_prefix:
            # Inline script prefix turns (e.g., Inner Self thought prefix) keep prose budget uncapped by prefix overhead (#11)
            # while still enforcing a bounded upstream safety cap even on llama.cpp (#81).
            upstream_prefix_max = settings.script_max_tokens
            if upstream_prefix_max is None:
                ctx_limit, available_ctx = _available_ctx()
                upstream_prefix_max = _effective_upstream_max_tokens(
                    settings.max_tokens,
                    "medium",
                    available_context_tokens=available_ctx,
                    ctx_limit=ctx_limit,
                )
            payload = _build_chat_payload(
                cfg,
                messages,
                stream=True,
                temperature=settings.temperature,
                max_tokens=upstream_prefix_max,
                top_p=settings.top_p,
                top_k=settings.top_k,
                repeat_penalty=settings.repeat_penalty,
                presence_penalty=settings.presence_penalty,
                frequency_penalty=settings.frequency_penalty,
                enable_thinking=False,
                reasoning_effort="off",
                exact_max_tokens=True,
                id_slot=story_slot,
            )
            ok, finish_reason, cancelled = _stream_llm_turn(
                payload,
                max_content_tokens=settings.max_tokens,
                defer_count_until_prefix_closed=True,
            )
        else:
            payload = _build_chat_payload(
                cfg,
                messages,
                stream=True,
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
                top_p=settings.top_p,
                top_k=settings.top_k,
                repeat_penalty=settings.repeat_penalty,
                presence_penalty=settings.presence_penalty,
                frequency_penalty=settings.frequency_penalty,
                enable_thinking=False,
                reasoning_effort="off",
                id_slot=story_slot,
            )
            ok, finish_reason, cancelled = _stream_llm_turn(payload)

        if not prefix_flushed and collected_tokens:
            _flush_continue_prefix()

        removed_sentences: list[str] = list(pre_removed_sentences)

        def _finalize_ai_segment(
            raw_output_text: str,
            *,
            finish_label: str,
            allow_trim_incomplete: bool,
        ) -> tuple[Segment | None, str, bool, bool]:
            """Run output scripts, post-processing, memory accounting, and persist AI segment."""
            nonlocal story
            with get_story_lock(story_id):
                latest = load_story(story_id)
                if latest is None:
                    return None, "", False, True
                # Run output scripts first on raw model output so directives/prefixes are intact (#81)
                out_res = run_story_scripts(latest, "output", raw_output_text)
                final_out = out_res.get("text")
                final_text = str(final_out).strip() if final_out is not None else ""
                if out_res.get("stop"):
                    final_text = ""
                if final_text and not latest.settings.raw_model_output and not replaced_wholesale:
                    if allow_trim_incomplete:
                        final_text = trim_incomplete_sentence(final_text)
                    if final_text:
                        recent_texts = [s.text for s in latest.segments[-4:] if s.text.strip()]
                        final_text, post_removed = remove_repeated_leading_sentences(
                            final_text, recent_texts
                        )
                        if post_removed:
                            removed_sentences.extend(post_removed)
                        if removed_sentences and isinstance(latest.last_generation_context, dict):
                            latest.last_generation_context["removed_context"] = removed_sentences
                if final_text:
                    if user_seg is None and popped_retry_seg is None:
                        push_undo_snapshot(latest)
                    variants = (prior_variants + [final_text]) if prior_variants else [final_text]
                    reasoning_text = "".join(collected_reasoning).strip()[:24000]
                    saved_seg = Segment(
                        id=uuid.uuid4().hex[:10],
                        kind="ai",
                        text=final_text,
                        variants=variants,
                        variant_idx=len(variants) - 1,
                        reasoning=reasoning_text,
                    )
                    latest.segments.append(saved_seg)
                    if isinstance(latest.last_generation_context, dict):
                        latest.last_generation_context["reasoning"] = reasoning_text
                        latest.last_generation_context["reasoning_tokens_est"] = (
                            estimate_tokens(reasoning_text) if reasoning_text else 0
                        )
                        latest.last_generation_context["finish_reason"] = finish_label
                    if used_memory_ids:
                        for mem in latest.memories:
                            if mem.id in used_memory_ids:
                                mem.uses += 1
                    save_story(latest)
                    story = latest
                    return saved_seg, final_text, False, False
                if popped_retry_seg is not None:
                    return None, "", True, False
                save_story(latest)
                story = latest
                return None, "", False, False

        full_text = "".join(collected_tokens).strip()
        streamed_text = "".join(streamed_parts).strip()

        if not ok and not cancelled:
            if full_text:
                ai_seg, persisted_text, should_restore, story_deleted = _finalize_ai_segment(
                    full_text,
                    finish_label=finish_reason or "partial",
                    allow_trim_incomplete=False,
                )
                if story_deleted:
                    job.emit("error", {"message": "Story was deleted during generation"})
                    return
                if should_restore:
                    _restore_popped_retry()
                if persisted_text != streamed_text:
                    job.emit("text_replace", {"text": persisted_text})
                job.emit(
                    "done",
                    {
                        "segment": ai_seg.__dict__ if ai_seg else None,
                        "reasoning": "".join(collected_reasoning).strip(),
                        "story": story.to_client_dict(),
                        "partial": True,
                        "chronicle_updating": False,
                    },
                )
            else:
                _restore_popped_retry()
            return

        ai_seg: Segment | None = None
        persisted_text = ""
        if not cancelled:
            ai_seg, persisted_text, should_restore, story_deleted = _finalize_ai_segment(
                full_text,
                finish_label=finish_reason or "",
                allow_trim_incomplete=(finish_reason == "length"),
            )
            if story_deleted:
                job.emit("error", {"message": "Story was deleted during generation"})
                return
            if should_restore:
                _restore_popped_retry()
            if story.settings.auto_summarize or story.settings.memory_bank_enabled:
                _schedule_memory_maintenance(story_id)
        elif full_text and popped_retry_seg is None:
            ai_seg, persisted_text, should_restore, story_deleted = _finalize_ai_segment(
                full_text,
                finish_label=finish_reason or "cancelled",
                allow_trim_incomplete=False,
            )
            if story_deleted:
                job.emit("error", {"message": "Story was deleted during generation"})
                return
            if should_restore:
                _restore_popped_retry()
        else:
            persisted_text = ""
            _restore_popped_retry()
            with get_story_lock(story_id):
                latest_check = load_story(story_id)
            if latest_check is None:
                job.emit("error", {"message": "Story was deleted during generation"})
                return
            story = latest_check

        if persisted_text != streamed_text:
            job.emit("text_replace", {"text": persisted_text})

        chronicle_updating = False
        if not cancelled and ai_seg is not None and getattr(story, "mode", "rpg") == "chat":
            if chat_meta:
                with get_story_lock(story_id):
                    latest_cm = load_story(story_id)
                    if latest_cm is not None:
                        for s_obj in reversed(latest_cm.segments):
                            if s_obj.id == ai_seg.id:
                                s_obj.meta = dict(s_obj.meta or {})
                                s_obj.meta.update(chat_meta)
                                ai_seg = s_obj
                                save_story(latest_cm)
                                story = latest_cm
                                break
            try:
                rag = _get_rag_index()
                if user_seg is not None:
                    rag.upsert_segment(
                        story_id=story_id,
                        segment_id=user_seg.id,
                        role="user",
                        text=user_seg.text,
                        created_at=user_seg.created_at,
                        source_type="user_chat",
                        attachments=user_seg.attachments,
                    )
                rag.upsert_segment(
                    story_id=story_id,
                    segment_id=ai_seg.id,
                    role="assistant",
                    text=ai_seg.text,
                    created_at=ai_seg.created_at,
                    source_type="assistant_chat",
                )
            except Exception as rag_err:
                print(f"[rag] index update error: {rag_err}", file=sys.stderr)

        if not cancelled and ai_seg is not None and chronicle.is_chronicle_active(story) and not replaced_wholesale:
            should_run_ch = True
            with get_story_lock(story_id):
                latest_ch_story = load_story(story_id)
                if latest_ch_story is not None:
                    ch_state = chronicle.ensure_chronicle_state(latest_ch_story)
                    cadence = int(ch_state["config"].get("update_every_n_turns") or 1)
                    if ch_state.get("initialized") and cadence > 1:
                        skipped = int(ch_state.get("pending_turns_skipped") or 0) + 1
                        if skipped < cadence:
                            ch_state["pending_turns_skipped"] = skipped
                            save_story(latest_ch_story)
                            should_run_ch = False
            if should_run_ch:
                chronicle_updating = _schedule_chronicle_update(
                    story_id,
                    ai_seg.text,
                    user_seg.text if user_seg is not None else _preceding_user_text(story, ai_seg.id),
                    target_seg_id=ai_seg.id,
                )

        job.emit(
            "done",
            {
                "segment": ai_seg.__dict__ if ai_seg else None,
                "reasoning": "".join(collected_reasoning).strip(),
                "story": story.to_client_dict(),
                "chronicle_updating": chronicle_updating,
            },
        )
    except Exception as e:
        try:
            _restore_popped_retry()
        except Exception as restore_err:
            print(f"[server] failed to restore retry snapshot: {restore_err}", file=sys.stderr)
        _log_server_error("Generation job", e)
        job.emit("error", {"message": "Generation failed due to an internal server error"})
    finally:
        job.finish()


def _extract_chat_content(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    msg = first.get("message")
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    return content.strip() if isinstance(content, str) else ""


def _extract_chat_meta(data: Any) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "finish_reason": "",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "model": "",
    }
    if not isinstance(data, dict):
        return meta
    if isinstance(data.get("model"), str):
        meta["model"] = data["model"]
    choices = data.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        first = choices[0]
        fr = first.get("finish_reason")
        if isinstance(fr, str):
            meta["finish_reason"] = fr
        msg = first.get("message")
        if isinstance(msg, dict):
            rc = msg.get("reasoning_content") or msg.get("reasoning") or ""
            if isinstance(rc, str) and rc.strip():
                meta["reasoning_chars"] = len(rc.strip())
    usage = data.get("usage")
    if isinstance(usage, dict):
        meta["prompt_tokens"] = int(usage.get("prompt_tokens") or 0)
        meta["completion_tokens"] = int(usage.get("completion_tokens") or 0)
        comp_details = usage.get("completion_tokens_details")
        if isinstance(comp_details, dict):
            meta["reasoning_tokens"] = int(comp_details.get("reasoning_tokens") or 0)
    timings = data.get("timings")
    if isinstance(timings, dict):
        if not meta["prompt_tokens"] and timings.get("prompt_n"):
            meta["prompt_tokens"] = int(timings.get("prompt_n") or 0)
        if not meta["completion_tokens"] and timings.get("predicted_n"):
            meta["completion_tokens"] = int(timings.get("predicted_n") or 0)
    return meta


def _is_transient_network_error(exc: BaseException) -> bool:
    """Return True only for transient connection errors safe to retry (not SSRF, DNS, or full timeouts)."""
    if isinstance(exc, TimeoutError):
        return False
    if isinstance(exc, urllib.error.URLError):
        if isinstance(exc.__cause__, ValueError):
            return False
        reason = exc.reason
        if isinstance(reason, (TimeoutError, ValueError, socket.gaierror)):
            return False
        if isinstance(reason, ConnectionError):
            return True
        if isinstance(reason, OSError):
            return True
        return False
    return isinstance(exc, ConnectionError)


def _call_llm_messages_oneshot(
    messages: list[dict[str, str]],
    *,
    max_tokens: int = 1200,
    temperature: float = 0.2,
    timeout: int = 90,
    max_retries: int | None = None,
    allow_assistant_prefill: bool = True,
    endpoint_cfg: dict[str, Any] | None = None,
    response_format: dict[str, Any] | None = None,
    id_slot: int | None = None,
    meta_out: dict[str, Any] | None = None,
) -> str:
    cfg = endpoint_cfg if endpoint_cfg is not None else _active_endpoint()
    active_url = str(cfg.get("llm_url") or LLM_URL).rstrip("/")
    api_key = str(cfg.get("api_key") or "")
    payload = _build_chat_payload(
        cfg,
        messages,
        stream=False,
        temperature=temperature,
        max_tokens=max_tokens,
        enable_thinking=False,
        reasoning_effort="off",
        allow_assistant_prefill=allow_assistant_prefill,
        response_format=response_format,
        id_slot=id_slot,
    )
    body_bytes = json.dumps(payload).encode("utf-8")
    url = _v1_url(active_url, "/chat/completions")
    headers = _llm_headers(api_key)
    retries = _ONESHOT_MAX_RETRIES if max_retries is None else max(0, int(max_retries))
    t0 = time.monotonic()

    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers=headers,
            method="POST",
        )
        try:
            with _safe_urlopen(req, timeout=timeout) as resp:
                data = json.loads(_read_bounded_bytes(resp).decode("utf-8"))
                content = _extract_chat_content(data)
                if meta_out is not None:
                    meta_out.update(_extract_chat_meta(data))
                    meta_out["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
                    meta_out["max_tokens"] = max_tokens
                    meta_out["raw_len"] = len(content)
                return content
        except urllib.error.HTTPError as e:
            code = e.code
            retry_after_raw = e.headers.get("Retry-After") if e.headers else None
            e.close()
            if code in _ONESHOT_RETRY_STATUSES and attempt < retries:
                delay = _ONESHOT_RETRY_BASE_DELAY * (2 ** attempt)
                if retry_after_raw:
                    try:
                        delay = min(5.0, max(0.0, float(retry_after_raw)))
                    except (TypeError, ValueError):
                        pass
                if delay > 0:
                    time.sleep(delay)
                continue
            raise
        except (urllib.error.URLError, ConnectionError) as e:
            if _is_transient_network_error(e) and attempt < retries:
                delay = _ONESHOT_RETRY_BASE_DELAY * (2 ** attempt)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise
    return ""


def _call_llm_oneshot(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 200,
    timeout: int = 60,
) -> str:
    return _call_llm_messages_oneshot(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        max_tokens=max_tokens,
        temperature=0.3,
        timeout=timeout,
    )


_SCENARIO_TAG_SYSTEM_PROMPT = (
    "You are a scenario tagging assistant for an interactive fiction / RPG platform.\n"
    "Analyze the provided scenario and output 2 to 7 concise tags that best describe its genre, setting, themes, tropes, or format.\n"
    "Rules:\n"
    "- STRONGLY PREFER choosing tags verbatim from the provided Existing Tag Library whenever they fit.\n"
    "- Avoid redundant or near-duplicate tags (e.g., do not output both 'College' and 'University', or both 'Slow Burn' and 'Slow Burn Romance').\n"
    "- Only invent a NEW tag if no tag in the Existing Tag Library captures an essential aspect of the scenario.\n"
    "- Each tag must be 1 to 3 words, or an acronym (e.g., \"Sci-Fi\", \"RPG\", \"Dark Fantasy\", \"Slice of Life\").\n"
    "- Output between 2 and 7 tags.\n"
    "- Use Title Case (or standard uppercase for acronyms like \"RPG\", \"SCP\", \"WW2\", \"AI\", \"NSFW\").\n"
    "- Do not include hashtags (#), numbering, or explanations.\n"
    "- Return ONLY a JSON array of strings, e.g. [\"Dark Fantasy\", \"Mystery\", \"Magic Academy\"]."
)


def _format_scenario_cards_text(cards: list[Any]) -> list[str]:
    lines: list[str] = []
    for c in cards:
        if isinstance(c, StoryCard):
            ctype, title, keys, entry = c.card_type, c.title, c.keys, c.entry
            desc = ""
        elif isinstance(c, dict):
            ctype = str(c.get("card_type") or c.get("type") or "Custom")
            title = str(c.get("title") or "")
            keys = str(c.get("keys") or "")
            entry = str(c.get("entry") or c.get("value") or "")
            desc = str(c.get("description") or "")
        else:
            continue
        header = f"[{ctype}] {title}".strip()
        if keys:
            header += f" (keys: {keys})"
        body_parts = [p for p in (entry.strip(), desc.strip()) if p]
        lines.append(f"- {header}" + (f": {' | '.join(body_parts)}" if body_parts else ""))
    return lines


def _collect_scenario_text_for_tagging(sc: Scenario, max_tokens: int | None = None) -> str:
    sections: list[str] = []
    if sc.name:
        sections.append(f"Name: {sc.name}")
    if sc.scenario_type:
        sections.append(f"Type: {sc.scenario_type}")
    if sc.character_name:
        sections.append(f"Character Name: {sc.character_name}")
    if sc.description:
        sections.append(f"Description:\n{sc.description}")
    if sc.opening:
        sections.append(f"Opening:\n{sc.opening}")
    if sc.plot_essentials:
        sections.append(f"Plot Essentials:\n{sc.plot_essentials}")
    if sc.story_summary:
        sections.append(f"Story Summary:\n{sc.story_summary}")
    if sc.ai_instructions:
        sections.append(f"AI Instructions:\n{sc.ai_instructions}")
    if sc.authors_note:
        sections.append(f"Author's Note:\n{sc.authors_note}")

    if sc.choices:
        choice_lines: list[str] = []

        def _walk_choices(nodes: list[dict[str, Any]], depth: int = 0) -> None:
            indent = "  " * depth
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                label = str(node.get("label") or "").strip()
                desc = str(node.get("description") or "").strip()
                if label or desc:
                    choice_lines.append(f"{indent}- {label}" + (f": {desc}" if desc else ""))
                for key, title in (
                    ("opening", "Opening"),
                    ("plot_essentials", "Plot Essentials"),
                    ("story_summary", "Story Summary"),
                    ("ai_instructions", "AI Instructions"),
                    ("authors_note", "Author's Note"),
                ):
                    val = str(node.get(key) or "").strip()
                    if val:
                        choice_lines.append(f"{indent}  {title}: {val}")
                ncards = node.get("story_cards")
                if isinstance(ncards, list) and ncards:
                    for cl in _format_scenario_cards_text(ncards):
                        choice_lines.append(f"{indent}  {cl}")
                sub = node.get("choices")
                if isinstance(sub, list) and sub:
                    _walk_choices(sub, depth + 1)

        _walk_choices(sc.choices)
        if choice_lines:
            sections.append("Choices:\n" + "\n".join(choice_lines))

    if sc.story_cards:
        card_lines = _format_scenario_cards_text(sc.story_cards)
        if card_lines:
            sections.append("Story Cards:\n" + "\n".join(card_lines))

    full_text = "\n\n".join(sections).strip()
    if max_tokens and max_tokens > 0 and estimate_tokens(full_text) > max_tokens:
        # Trim cleanly to fit the active model's context window
        char_limit = max(2000, int(max_tokens * 3.2))
        full_text = full_text[:char_limit]
        while estimate_tokens(full_text) > max_tokens and len(full_text) > 1000:
            full_text = full_text[: int(len(full_text) * 0.85)]
    return full_text


def _parse_llm_tags_response(
    raw_text: str,
    max_tags: int = 7,
    canonical_map: dict[str, str] | None = None,
) -> list[str]:
    text = re.sub(r"<think>[\s\S]*?</think>", "", str(raw_text or ""), flags=re.IGNORECASE)
    text = re.sub(r"<think>[\s\S]*$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    parsed: Any = None
    try:
        parsed = json.loads(text)
    except Exception:
        m = re.search(r"\[[\s\S]*\]", text)
        if m:
            try:
                parsed = json.loads(m.group(0))
            except Exception:
                parsed = None
    if isinstance(parsed, list):
        return normalize_scenario_tags(parsed, max_tags=max_tags, canonical_map=canonical_map)
    lines = [
        re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s*", "", part).strip()
        for part in re.split(r"[,\n]+", text)
    ]
    return normalize_scenario_tags(lines, max_tags=max_tags, canonical_map=canonical_map)


def generate_scenario_tags(sc: Scenario) -> list[str]:
    library = load_tag_library()
    canonical_map = {t.lower(): t for t in library}
    max_ctx = get_effective_max_context() or 32768
    library_text = ", ".join(library)
    library_tokens = estimate_tokens(library_text) + 128
    budget = max(2048, max_ctx - 1024 - library_tokens)
    scenario_text = _collect_scenario_text_for_tagging(sc, max_tokens=budget)
    if not scenario_text:
        return []
    user_prompt = (
        f"Existing Tag Library:\n{library_text}\n\n"
        f"Scenario:\n\n{scenario_text}"
    )
    raw = _call_llm_oneshot(
        _SCENARIO_TAG_SYSTEM_PROMPT,
        user_prompt,
        max_tokens=200,
        timeout=30,
    )
    tags = _parse_llm_tags_response(raw, max_tags=7, canonical_map=canonical_map)
    if tags:
        register_tags_in_library(tags)
    return tags


def _auto_tag_imported_scenario(sc: Scenario) -> Scenario | None:
    try:
        tags = generate_scenario_tags(sc)
        if tags:
            with get_scenario_lock(sc.id):
                latest = load_scenario(sc.id)
                if latest is None:
                    print(
                        f"[auto-tag] Skipping save for deleted scenario {sc.id}",
                        file=sys.stderr,
                    )
                    return None
                latest.tags = tags
                return save_scenario(latest)
    except Exception as e:
        print(f"[auto-tag] Warning: failed to tag imported scenario {sc.id}: {e}", file=sys.stderr)
    return sc


def _schedule_auto_tag_imported_scenario(sc: Scenario) -> None:
    if not _auto_tag_semaphore.acquire(blocking=False):
        return

    def _worker() -> None:
        try:
            _auto_tag_imported_scenario(sc)
        finally:
            _auto_tag_semaphore.release()

    threading.Thread(
        target=_worker,
        name=f"auto-tag-{sc.id[:8]}",
        daemon=True,
    ).start()


def _trim_transcript_for_summary(
    seg_texts: list[str],
    existing_summary: str,
    ctx_limit: int,
    *,
    response_tokens: int = 220,
) -> str:
    overhead = estimate_tokens(existing_summary) + response_tokens + 200
    budget = max(256, ctx_limit - overhead)
    kept: list[str] = []
    used = 0
    for txt in reversed(seg_texts):
        t = txt.strip()
        if not t:
            continue
        toks = estimate_tokens(t) + 2
        if used + toks <= budget:
            kept.append(t)
            used += toks
        else:
            if not kept:
                max_chars = max(256, budget * 4)
                kept.append(t[-max_chars:].lstrip())
            break
    kept.reverse()
    return "\n\n".join(kept)


_chronicle_lock = threading.Lock()
_chronicle_cond = threading.Condition(_chronicle_lock)
_chronicle_epochs: dict[str, int] = {}
_chronicle_inflight: dict[str, int] = {}
_chronicle_pending: dict[str, dict[str, Any]] = {}
_chronicle_last_error: dict[str, str] = {}
_chronicle_last_meta: dict[str, dict[str, Any]] = {}
_chronicle_deleted: set[str] = set()
_chronicle_waiters: set[str] = set()
_chronicle_cancels: dict[str, _ChronicleCancelHandle] = {}
_CHRONICLE_UI_ONLY_KEYS: frozenset[str] = frozenset({"show_spoilers", "show_thoughts_in_ui"})


def _chronicle_patch_needs_epoch_bump(patch: dict[str, Any]) -> bool:
    """Invalidate in-flight Chronicle work on any mutating PATCH, skipping only pure UI toggles."""
    if not isinstance(patch, dict) or not patch:
        return False
    for k, v in patch.items():
        if k in _CHRONICLE_UI_ONLY_KEYS:
            continue
        if k == "config" and isinstance(v, dict):
            if any(ck not in _CHRONICLE_UI_ONLY_KEYS for ck in v):
                return True
            continue
        return True
    return False


def _is_chronicle_updating(story_id: str) -> bool:
    with _chronicle_lock:
        return story_id in _chronicle_inflight


def _get_chronicle_epoch(story_id: str) -> int:
    with _chronicle_lock:
        return _chronicle_epochs.get(story_id, 0)


def _bump_chronicle_epoch(story_id: str) -> int:
    with _chronicle_lock:
        epoch = _chronicle_epochs.get(story_id, 0) + 1
        _chronicle_epochs[story_id] = epoch
        _chronicle_pending.pop(story_id, None)
        return epoch


def _wait_chronicle_idle(story_id: str, timeout: float = 30.0) -> bool:
    deadline = time.time() + max(0.1, timeout)
    with _chronicle_cond:
        while story_id in _chronicle_inflight:
            rem = deadline - time.time()
            if rem <= 0:
                return False
            _chronicle_cond.wait(timeout=rem)
        return True


def _try_schedule_chronicle_update(
    story_id: str,
    latest_ai_text: str,
    recent_user_text: str = "",
    target_seg_id: str = "",
    *,
    reject_if_generating: bool = False,
    rewind_before_apply: bool = False,
    queue_if_busy: bool = False,
    offscreen_tick_hint: bool = False,
    is_preinit: bool = False,
) -> tuple[bool, str]:
    now = time.time()
    if reject_if_generating:
        with _generation_jobs_lock:
            _prune_generation_jobs_locked(now)
            existing_job = _generation_jobs.get(story_id)
            if existing_job is not None and not existing_job.done:
                return False, "generating"
            with _chronicle_lock:
                if story_id in _chronicle_inflight:
                    return False, "chronicle"
                epoch = _chronicle_epochs.get(story_id, 0) + 1
                _chronicle_epochs[story_id] = epoch
                _chronicle_inflight[story_id] = epoch
                _chronicle_pending.pop(story_id, None)
                _chronicle_last_error.pop(story_id, None)
    else:
        with _chronicle_lock:
            if story_id in _chronicle_inflight:
                if queue_if_busy:
                    _chronicle_pending[story_id] = {
                        "latest_ai_text": latest_ai_text,
                        "recent_user_text": recent_user_text,
                        "target_seg_id": target_seg_id,
                        "offscreen_tick_hint": offscreen_tick_hint,
                    }
                    return True, ""
                return False, "chronicle"
            epoch = _chronicle_epochs.get(story_id, 0) + 1
            _chronicle_epochs[story_id] = epoch
            _chronicle_inflight[story_id] = epoch
            _chronicle_pending.pop(story_id, None)
            _chronicle_last_error.pop(story_id, None)
    threading.Thread(
        target=_run_chronicle_update,
        args=(
            story_id,
            epoch,
            latest_ai_text,
            recent_user_text,
            target_seg_id,
            rewind_before_apply,
            offscreen_tick_hint,
            is_preinit,
        ),
        daemon=True,
    ).start()
    return True, ""


def _schedule_chronicle_update(
    story_id: str,
    latest_ai_text: str,
    recent_user_text: str = "",
    target_seg_id: str = "",
    *,
    rewind_before_apply: bool = False,
    offscreen_tick_hint: bool = False,
    is_preinit: bool = False,
) -> bool:
    started, _ = _try_schedule_chronicle_update(
        story_id,
        latest_ai_text,
        recent_user_text,
        target_seg_id=target_seg_id,
        reject_if_generating=False,
        rewind_before_apply=rewind_before_apply,
        queue_if_busy=not is_preinit,
        offscreen_tick_hint=offscreen_tick_hint,
        is_preinit=is_preinit,
    )
    return started


def _coalesce_missed_ai_text(story: Any, last_tracked_seg_id: str, target_seg_id: str, fallback_text: str) -> str:
    """When fast turns queued or cadence skipped turns, coalesce missed AI beats since last_tracked_seg_id."""
    if not last_tracked_seg_id or not target_seg_id or last_tracked_seg_id == target_seg_id:
        return fallback_text
    segs = getattr(story, "segments", None) or []
    start_idx = -1
    end_idx = -1
    for idx, s in enumerate(segs):
        if getattr(s, "id", "") == last_tracked_seg_id:
            start_idx = idx
        if getattr(s, "id", "") == target_seg_id:
            end_idx = idx
    if start_idx == -1 or end_idx <= start_idx:
        return fallback_text
    missed = [
        s.text.strip()
        for s in segs[start_idx + 1 : end_idx + 1]
        if getattr(s, "kind", "") == "ai" and getattr(s, "text", "").strip()
    ]
    if len(missed) <= 1:
        return fallback_text
    combined = "\n\n---\n\n".join(missed[-4:])
    return combined[-2600:] if len(combined) > 2600 else combined


def _format_chronicle_parse_error(meta: dict[str, Any], parse_info: dict[str, Any], max_tokens: int) -> str:
    fr = str(meta.get("finish_reason") or "").lower()
    comp = int(meta.get("completion_tokens") or 0)
    reas = int(meta.get("reasoning_tokens") or 0)
    reas_chars = int(meta.get("reasoning_chars") or 0)
    raw_len = int(meta.get("raw_len") or 0)
    if raw_len == 0 and (reas > 0 or reas_chars > 0):
        detail = f"{reas} tokens" if reas > 0 else f"{reas_chars} chars"
        return f"Empty output (model spent {detail} in reasoning)"
    if fr == "length":
        tok_txt = f"{comp}/{max_tokens}" if comp > 0 else f"cap {max_tokens}"
        return f"Hit token cap ({tok_txt}) — truncated"
    err = str(parse_info.get("error") or "").strip()
    if err and err != "empty output":
        return f"Malformed JSON ({err})"
    if raw_len == 0:
        return "Empty output from Chronicle updater"
    return "Chronicle updater returned invalid JSON"


def _run_chronicle_update(
    story_id: str,
    epoch: int,
    latest_ai_text: str,
    recent_user_text: str = "",
    target_seg_id: str = "",
    rewind_before_apply: bool = False,
    offscreen_tick_hint: bool = False,
    is_preinit: bool = False,
) -> None:
    next_queued: dict[str, Any] | None = None
    cancel_handle = _ChronicleCancelHandle()
    with _chronicle_lock:
        if story_id in _chronicle_deleted or _chronicle_epochs.get(story_id) != epoch:
            cancel_handle.cancel()
        else:
            _chronicle_cancels[story_id] = cancel_handle
    _thread_generation_job.job = cancel_handle
    try:
        if cancel_handle.cancel_event.is_set():
            return
        with get_story_lock(story_id):
            story = load_story(story_id)
            if story is None or not chronicle.is_chronicle_active(story):
                return
            if rewind_before_apply and target_seg_id:
                preview = copy.deepcopy(story)
                chronicle.rewind_for_removed_segments(preview, [target_seg_id])
                ch = chronicle.ensure_chronicle_state(preview)
                chronicle.ensure_opening_banned(preview, ch)
                effective_ai_text = latest_ai_text
                candidates: list[str] = []
                if ch.get("initialized") and ch["turns_since_card"] + 1 >= ch["config"]["card_cooldown"]:
                    candidates = chronicle.scan_card_candidates(preview, ch)
                updater_msgs = chronicle.build_updater_messages(
                    preview,
                    ch,
                    effective_ai_text,
                    recent_user_text=recent_user_text,
                    card_candidates=candidates,
                    offscreen_tick_hint=offscreen_tick_hint,
                )
            else:
                ch = chronicle.ensure_chronicle_state(story)
                if is_preinit and ch.get("initialized"):
                    return
                if chronicle.ensure_opening_banned(story, ch):
                    save_story(story)
                effective_ai_text = (
                    _coalesce_missed_ai_text(story, str(ch.get("last_tracked_seg_id") or ""), target_seg_id, latest_ai_text)
                    if ch.get("initialized") and not is_preinit
                    else latest_ai_text
                )
                candidates = []
                if ch.get("initialized") and ch["turns_since_card"] + 1 >= ch["config"]["card_cooldown"]:
                    candidates = chronicle.scan_card_candidates(story, ch)
                updater_msgs = chronicle.build_updater_messages(
                    story,
                    ch,
                    effective_ai_text,
                    recent_user_text=recent_user_text,
                    card_candidates=candidates,
                    offscreen_tick_hint=offscreen_tick_hint,
                )
            ch_initialized = bool(ch.get("initialized"))
            ch_snapshot = copy.deepcopy(ch)

        ch_cfg = _chronicle_endpoint()
        ch_url = str(ch_cfg.get("llm_url") or LLM_URL).rstrip("/")
        ch_model = _resolve_model_name(ch_cfg)
        ch_slot = 1 if (_is_llama_cpp(ch_cfg) and _probe_llama_slot_count(ch_cfg) >= 2) else None
        updater_max_tokens = 1100 if ch_initialized else 1600
        call_meta: dict[str, Any] = {}
        used_schema = False
        raw = ""
        use_tier1 = _should_use_json_schema(ch_cfg, ch_model)

        def _invoke_oneshot(msgs: list[dict[str, str]], **kw: Any) -> str:
            # Keep mock-friendly kwargs: only pass extra v2 kwargs when non-default
            if ch_cfg != _active_endpoint():
                kw["endpoint_cfg"] = ch_cfg
            if ch_slot is not None:
                kw["id_slot"] = ch_slot
            kw["meta_out"] = call_meta
            return _call_llm_messages_oneshot(msgs, **kw)

        if use_tier1:
            schema = chronicle.build_updater_json_schema(
                is_init=ch_initialized,
                has_candidates=bool(candidates),
            )
            resp_fmt = {
                "type": "json_schema",
                "json_schema": {"name": "chronicle_delta", "schema": schema},
            }
            try:
                raw = _invoke_oneshot(
                    updater_msgs,
                    max_tokens=updater_max_tokens,
                    temperature=0.2,
                    timeout=90,
                    max_retries=0,
                    allow_assistant_prefill=False,
                    response_format=resp_fmt,
                )
                used_schema = True
                if not (isinstance(raw, str) and raw.strip()):
                    # Transient empty response: fall back to Tier 2 for this turn without caching unsupported.
                    use_tier1 = False
                    used_schema = False
                else:
                    _record_chronicle_schema_success(ch_url, ch_model)
            except urllib.error.HTTPError as e:
                if e.code not in (400, 422, 501):
                    raise
                e.close()
                _record_chronicle_schema_failure(ch_url, ch_model)
                use_tier1 = False
                used_schema = False

        if not use_tier1:
            request_msgs = [*updater_msgs, {"role": "assistant", "content": "{"}]
            try:
                raw = _invoke_oneshot(
                    request_msgs,
                    max_tokens=updater_max_tokens,
                    temperature=0.2,
                    timeout=90,
                    max_retries=0,
                )
            except urllib.error.HTTPError as e:
                if e.code != 400:
                    raise
                e.close()
                request_msgs = updater_msgs
                raw = _invoke_oneshot(
                    request_msgs,
                    max_tokens=updater_max_tokens,
                    temperature=0.2,
                    timeout=90,
                    max_retries=0,
                    allow_assistant_prefill=False,
                )
            if request_msgs is not updater_msgs and isinstance(raw, str) and raw.strip() and not raw.lstrip().startswith("{"):
                raw = "{" + raw

        delta, parse_info = chronicle.parse_json_object_with_info(raw)

        # Adaptive single-shot emergency retry if truncated and unrepairable
        if delta is None and str(call_meta.get("finish_reason") or "").lower() == "length":
            em_msgs = chronicle.build_emergency_updater_messages(
                ch_snapshot,
                effective_ai_text,
                recent_user_text=recent_user_text,
            )
            em_meta: dict[str, Any] = {}
            try:
                em_raw = _call_llm_messages_oneshot(
                    [*em_msgs, {"role": "assistant", "content": "{"}],
                    max_tokens=700,
                    temperature=0.1,
                    timeout=60,
                    max_retries=0,
                    endpoint_cfg=ch_cfg if ch_cfg != _active_endpoint() else None,
                    id_slot=ch_slot,
                    meta_out=em_meta,
                )
                if isinstance(em_raw, str) and em_raw.strip() and not em_raw.lstrip().startswith("{"):
                    em_raw = "{" + em_raw
                em_delta, em_info = chronicle.parse_json_object_with_info(em_raw)
                if em_delta is not None:
                    delta = em_delta
                    parse_info = {**em_info, "repaired": True, "repair_kind": "emergency_retry"}
                    call_meta = em_meta
            except Exception:
                pass

        if delta is None:
            err_detail = _format_chronicle_parse_error(call_meta, parse_info, updater_max_tokens)
            with _chronicle_lock:
                if _chronicle_epochs.get(story_id) == epoch:
                    _chronicle_last_error[story_id] = err_detail
                    _chronicle_last_meta[story_id] = {
                        **call_meta,
                        "used_schema": used_schema,
                        "error": err_detail,
                    }
            return

        repaired_kind = str(parse_info.get("repair_kind") or "") if parse_info.get("repaired") else ""
        with get_story_lock(story_id):
            with _chronicle_lock:
                if _chronicle_epochs.get(story_id) != epoch:
                    return
            latest = load_story(story_id)
            if latest is None or not chronicle.is_chronicle_active(latest):
                return
            if rewind_before_apply and target_seg_id:
                chronicle.rewind_for_removed_segments(latest, [target_seg_id])
            if target_seg_id:
                chronicle.save_checkpoint(latest, target_seg_id)
            follow_up = chronicle.apply_updater_delta(
                latest,
                delta,
                latest_ai_text=effective_ai_text,
                target_seg_id=target_seg_id,
                repaired_kind=repaired_kind,
            )
            if rewind_before_apply and target_seg_id and getattr(latest, "lore_backend", "legacy") == "rag":
                _get_rpg_rag_index().rewind_for_segments(latest.id, [target_seg_id])
            _sync_rpg_chronicle(latest, origin_seg_id=target_seg_id, record_history=True)
            ch_saved = chronicle.ensure_chronicle_state(latest)
            meta_record = {
                "elapsed_ms": int(call_meta.get("elapsed_ms") or 0),
                "prompt_tokens": int(call_meta.get("prompt_tokens") or 0),
                "completion_tokens": int(call_meta.get("completion_tokens") or 0),
                "reasoning_tokens": int(call_meta.get("reasoning_tokens") or 0),
                "finish_reason": str(call_meta.get("finish_reason") or ""),
                "model": str(call_meta.get("model") or ch_model or ""),
                "used_schema": used_schema,
                "repaired": repaired_kind,
                "changes": list(follow_up.get("changes") or [])[:8],
            }
            ch_saved["last_update_meta"] = meta_record
            with _chronicle_lock:
                if _chronicle_epochs.get(story_id) == epoch:
                    _chronicle_last_meta[story_id] = meta_record
            save_story(latest)

        followup_deadline = time.monotonic() + 60.0
        extra_call_kw: dict[str, Any] = {}
        if ch_cfg != _active_endpoint():
            extra_call_kw["endpoint_cfg"] = ch_cfg
        if ch_slot is not None:
            extra_call_kw["id_slot"] = ch_slot

        try:
            # Follow-up Auto-Cards generation (KEYS:/ENTRY: with Chronicle dossier seeding + card_id linking)
            for req in (follow_up.get("new_card_requests") or [])[:1]:
                rem = followup_deadline - time.monotonic()
                if rem <= 1.0 or cancel_handle.cancel_event.is_set():
                    break
                with _chronicle_lock:
                    if _chronicle_epochs.get(story_id) != epoch:
                        return
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    ch = chronicle.ensure_chronicle_state(latest)
                    gen_msgs = chronicle.build_card_generation_messages(
                        latest, ch, req["title"], req.get("type", "Lore")
                    )
                entry_text = _call_llm_messages_oneshot(
                    gen_msgs, max_tokens=260, temperature=0.45, timeout=max(5, int(min(30, rem))), **extra_call_kw
                )
                keys_str, entry_clean = chronicle.parse_card_generation_output(entry_text, req["title"])
                if not entry_clean:
                    continue
                with get_story_lock(story_id):
                    with _chronicle_lock:
                        if _chronicle_epochs.get(story_id) != epoch:
                            return
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    if chronicle.find_story_card_by_name(latest, req["title"]) is None:
                        new_card_id = uuid.uuid4().hex[:10]
                        latest.story_cards.append(
                            StoryCard(
                                id=new_card_id,
                                title=req["title"],
                                card_type=req.get("type", "Lore"),
                                keys=keys_str,
                                entry=entry_clean,
                            )
                        )
                        if target_seg_id:
                            chronicle.record_checkpoint_created_card(latest, target_seg_id, new_card_id)
                        ch = chronicle.ensure_chronicle_state(latest)
                        ckey = chronicle._find_char_key(ch.get("characters") or {}, req["title"])
                        if ckey and isinstance(ch["characters"].get(ckey), dict):
                            ch["characters"][ckey]["card_id"] = new_card_id
                        ch["turns_since_card"] = 0
                        chronicle.append_log(ch, f"card:+{req['title']}")
                        _sync_rpg_chronicle(latest, origin_seg_id=target_seg_id, record_history=False)
                        save_story(latest)

            # Follow-up Auto-Cards memory compression
            for comp in (follow_up.get("compress_cards") or [])[:2]:
                rem = followup_deadline - time.monotonic()
                if rem <= 1.0 or cancel_handle.cancel_event.is_set():
                    break
                with _chronicle_lock:
                    if _chronicle_epochs.get(story_id) != epoch:
                        return
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    ch = chronicle.ensure_chronicle_state(latest)
                    if comp["card_id"] in set(ch["config"].get("locked_card_ids") or []):
                        continue
                    slot = ch["card_memories"].get(comp["card_id"])
                    if not isinstance(slot, dict) or not slot.get("memory"):
                        continue
                    ratio = int(ch["config"].get("card_compression_ratio", 25))
                    comp_msgs = chronicle.build_card_compression_messages(comp["title"], slot["memory"], ratio)
                compressed = _call_llm_messages_oneshot(
                    comp_msgs, max_tokens=300, temperature=0.2, timeout=max(5, int(min(30, rem))), **extra_call_kw
                )
                compressed_clean = (compressed or "").strip()
                if not compressed_clean:
                    continue
                with get_story_lock(story_id):
                    with _chronicle_lock:
                        if _chronicle_epochs.get(story_id) != epoch:
                            return
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    ch = chronicle.ensure_chronicle_state(latest)
                    if comp["card_id"] in set(ch["config"].get("locked_card_ids") or []):
                        continue
                    slot = ch["card_memories"].get(comp["card_id"])
                    if isinstance(slot, dict):
                        old_mem = str(slot.get("memory") or "")
                        if len(compressed_clean) < len(old_mem):
                            slot["memory"] = compressed_clean
                            slot.pop("compress_skip_until_len", None)
                            chronicle.append_log(ch, f"compressed:{comp['title']}")
                        else:
                            slot["compress_skip_until_len"] = len(old_mem) + 400
                            chronicle.append_log(ch, f"compress-skip:{comp['title']}")
                        _sync_rpg_chronicle(latest, origin_seg_id=target_seg_id, record_history=False)
                        save_story(latest)

            # Follow-up NPC memory reflection (distill aging memories into core_memories)
            for refl in (follow_up.get("reflect_npcs") or [])[:2]:
                rem = followup_deadline - time.monotonic()
                if rem <= 2.0 or cancel_handle.cancel_event.is_set():
                    break
                with _chronicle_lock:
                    if _chronicle_epochs.get(story_id) != epoch:
                        return
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    ch = chronicle.ensure_chronicle_state(latest)
                    npc = (ch.get("characters") or {}).get(refl["char_key"])
                    if not isinstance(npc, dict):
                        continue
                    refl_msgs = chronicle.build_npc_reflection_messages(
                        refl["name"],
                        refl["old_memories"],
                        npc.get("core_memories") or [],
                    )
                refl_out = _call_llm_messages_oneshot(
                    refl_msgs, max_tokens=160, temperature=0.25, timeout=max(5, int(min(25, rem))), **extra_call_kw
                )
                lines = [
                    re.sub(r"^[-*•\d.)\s]+", "", ln).strip()[:140]
                    for ln in (refl_out or "").splitlines()
                    if ln.strip()
                ][:2]
                if not lines:
                    continue
                with get_story_lock(story_id):
                    with _chronicle_lock:
                        if _chronicle_epochs.get(story_id) != epoch:
                            return
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    ch = chronicle.ensure_chronicle_state(latest)
                    npc = (ch.get("characters") or {}).get(refl["char_key"])
                    if isinstance(npc, dict):
                        core = list(npc.get("core_memories") or [])
                        for ln in lines:
                            if ln and not chronicle._is_near_duplicate(ln, core, threshold=0.60):
                                core.append(ln)
                        npc["core_memories"] = core[-5:]
                        chronicle.append_log(ch, f"reflected:{refl['name']}")
                        _sync_rpg_chronicle(latest, origin_seg_id=target_seg_id, record_history=False)
                        save_story(latest)

            # Follow-up Timeline chapter compression
            if follow_up.get("compress_timeline") and (followup_deadline - time.monotonic()) > 2.0 and not cancel_handle.cancel_event.is_set():
                with _chronicle_lock:
                    if _chronicle_epochs.get(story_id) != epoch:
                        return
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                    if latest is None or not chronicle.is_chronicle_active(latest):
                        return
                    ch = chronicle.ensure_chronicle_state(latest)
                    tl = ch.get("timeline") or []
                    if len(tl) > chronicle._MAX_TIMELINE_ENTRIES:
                        batch = tl[:15]
                        tl_msgs = chronicle.build_timeline_compression_messages(batch)
                    else:
                        batch = []
                        tl_msgs = []
                if batch and tl_msgs:
                    rem = followup_deadline - time.monotonic()
                    chap_sum = _call_llm_messages_oneshot(
                        tl_msgs, max_tokens=160, temperature=0.2, timeout=max(5, int(min(25, rem))), **extra_call_kw
                    )
                    chap_clean = (chap_sum or "").strip()[:280]
                    if chap_clean:
                        with get_story_lock(story_id):
                            with _chronicle_lock:
                                if _chronicle_epochs.get(story_id) != epoch:
                                    return
                            latest = load_story(story_id)
                            if latest is None or not chronicle.is_chronicle_active(latest):
                                return
                            ch = chronicle.ensure_chronicle_state(latest)
                            if len(ch.get("timeline") or []) > chronicle._MAX_TIMELINE_ENTRIES:
                                first_d = batch[0].get("day", 1)
                                last_d = batch[-1].get("day", first_d)
                                rng = f"D{first_d}" if first_d == last_d else f"D{first_d}-D{last_d}"
                                ch.setdefault("chapter_summaries", []).append({"range": rng, "summary": chap_clean})
                                ch["chapter_summaries"] = ch["chapter_summaries"][-8:]
                                ch["timeline"] = ch["timeline"][15:]
                                chronicle.append_log(ch, f"chapter:{rng}")
                                _sync_rpg_chronicle(latest, origin_seg_id=target_seg_id, record_history=False)
                                save_story(latest)
        except Exception as fu_err:
            if not cancel_handle.cancel_event.is_set():
                _log_server_error("Chronicle follow-up", fu_err)
    except Exception as e:
        if not cancel_handle.cancel_event.is_set():
            _log_server_error("Chronicle updater", e)
            if not is_preinit:
                if isinstance(e, urllib.error.HTTPError):
                    err_msg = f"Chronicle update failed (HTTP {e.code})"
                elif isinstance(e, TimeoutError):
                    err_msg = "Chronicle update timed out (90s)"
                else:
                    err_msg = f"Chronicle update failed ({type(e).__name__})"
                with _chronicle_lock:
                    if _chronicle_epochs.get(story_id) == epoch:
                        _chronicle_last_error[story_id] = err_msg
    finally:
        cancel_handle.clear_socket()
        _thread_generation_job.job = None
        with _chronicle_cond:
            if _chronicle_cancels.get(story_id) is cancel_handle:
                _chronicle_cancels.pop(story_id, None)
            if _chronicle_inflight.get(story_id) == epoch:
                _chronicle_inflight.pop(story_id, None)
                if story_id in _chronicle_deleted:
                    _chronicle_deleted.discard(story_id)
                    _chronicle_epochs.pop(story_id, None)
                    _chronicle_pending.pop(story_id, None)
                elif _chronicle_epochs.get(story_id) == epoch:
                    next_queued = _chronicle_pending.pop(story_id, None)
                    if next_queued is not None:
                        next_epoch = _chronicle_epochs.get(story_id, 0) + 1
                        _chronicle_epochs[story_id] = next_epoch
                        _chronicle_inflight[story_id] = next_epoch
                        _chronicle_last_error.pop(story_id, None)
                        next_queued["_epoch"] = next_epoch
            _chronicle_cond.notify_all()
        if next_queued is not None:
            threading.Thread(
                target=_run_chronicle_update,
                args=(
                    story_id,
                    next_queued["_epoch"],
                    next_queued["latest_ai_text"],
                    next_queued["recent_user_text"],
                    next_queued["target_seg_id"],
                    False,
                    bool(next_queued.get("offscreen_tick_hint", False)),
                    False,
                ),
                daemon=True,
            ).start()


def _schedule_memory_maintenance(story_id: str) -> None:
    with _maintenance_lock:
        if story_id in _maintenance_inflight:
            _maintenance_pending.add(story_id)
            return
        _maintenance_inflight.add(story_id)
    threading.Thread(
        target=_run_memory_maintenance,
        args=(story_id,),
        daemon=True,
    ).start()


def _run_memory_maintenance(story_id: str) -> None:
    """
    Run Memory Bank (every 6 actions starting at 12, keeping newest 6 unsummarized)
    and Auto Summarization (every 15 actions) per AI Dungeon's Memory System spec.
    """
    try:
        while True:
            _run_memory_maintenance_once(story_id)
            with _maintenance_lock:
                if story_id in _maintenance_pending:
                    _maintenance_pending.discard(story_id)
                    continue
                _maintenance_inflight.discard(story_id)
                return
    except Exception as e:
        print(f"[server] memory maintenance failed for {story_id}: {e}", file=sys.stderr)
        with _maintenance_lock:
            _maintenance_pending.discard(story_id)
            _maintenance_inflight.discard(story_id)


def _run_memory_maintenance_once(story_id: str) -> None:
    with get_story_lock(story_id):
        story = load_story(story_id)
        snap_epoch = _get_chronicle_epoch(story_id)
    if story is None:
        return
    n_segs = len(story.segments)

    # 1. Memory Bank: compress oldest unsummarized 6-segment chunk once >= 12 segments exist
    if story.settings.memory_bank_enabled:
        while n_segs - story.last_memory_bank_count >= 12:
            start = story.last_memory_bank_count
            end = start + 6
            chunk_sig = [(s.id, s.text) for s in story.segments[start:end]]
            chunk_text = "\n\n".join(s.text for s in story.segments[start:end] if s.text.strip())
            if not chunk_text:
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                    if latest is None or _get_chronicle_epoch(story_id) != snap_epoch:
                        return
                    if not latest.settings.memory_bank_enabled:
                        story = latest
                        break
                    if (
                        latest.last_memory_bank_count == start
                        and len(latest.segments) >= end
                        and [(s.id, s.text) for s in latest.segments[start:end]] == chunk_sig
                    ):
                        latest.last_memory_bank_count = end
                        save_story(latest)
                    story = latest
                    snap_epoch = _get_chronicle_epoch(story_id)
                n_segs = len(story.segments)
                continue
            try:
                mem_text = _call_llm_oneshot(
                    "Compress RPG events into a dense 1-3 sentence memory preserving specific names, items, locations, and promises.",
                    chunk_text,
                    max_tokens=160,
                )
            except urllib.error.HTTPError as e:
                e.close()
                break
            except Exception as e:
                print(f"[server] memory bank compression failed for {story_id}: {e}", file=sys.stderr)
                break
            if mem_text:
                with get_story_lock(story_id):
                    latest = load_story(story_id)
                    if latest is None or _get_chronicle_epoch(story_id) != snap_epoch:
                        return
                    if not latest.settings.memory_bank_enabled:
                        story = latest
                        break
                    if (
                        latest.last_memory_bank_count != start
                        or len(latest.segments) < end
                        or [(s.id, s.text) for s in latest.segments[start:end]] != chunk_sig
                    ):
                        return
                    latest.memories.append(
                        MemoryItem(
                            id=uuid.uuid4().hex[:10],
                            text=mem_text,
                            start_idx=start,
                            end_idx=end,
                        )
                    )
                    latest.last_memory_bank_count = end
                    save_story(latest)
                    story = latest
                    snap_epoch = _get_chronicle_epoch(story_id)
                    n_segs = len(story.segments)
            else:
                break

    # 2. Auto Summarization: update Story Summary every 15 actions
    with get_story_lock(story_id):
        story = load_story(story_id)
        snap_epoch = _get_chronicle_epoch(story_id)
    if story is None:
        return
    n_segs = len(story.segments)
    if story.settings.auto_summarize and n_segs >= 15 and (n_segs - story.last_summarized_count >= 15):
        last_sum_at_snap = story.last_summarized_count
        snap_seg_ids = [s.id for s in story.segments[last_sum_at_snap:n_segs]]
        snap_texts = [s.text for s in story.segments[last_sum_at_snap:n_segs] if s.text.strip()]
        existing_summary = story.story_summary.strip()
        ctx_limit = resolve_context_limit(story.settings.context_length, get_effective_max_context())
        recent_slice = _trim_transcript_for_summary(
            snap_texts, existing_summary, ctx_limit, response_tokens=220
        )
        if not recent_slice:
            return
        parts = []
        if existing_summary:
            parts.append(f"Current Story Summary (incorporate user edits):\n{existing_summary}")
        parts.append(f"New story events:\n{recent_slice}")
        parts.append(
            "Produce an updated, concise 3-5 sentence Story Summary capturing the overarching plot, goals, and key events."
        )
        try:
            new_summary = _call_llm_oneshot(
                "You summarize RPG adventures concisely and accurately.",
                "\n\n".join(parts),
                max_tokens=220,
            )
        except urllib.error.HTTPError as e:
            e.close()
            return
        except Exception as e:
            print(f"[server] auto-summarization failed for {story_id}: {e}", file=sys.stderr)
            return
        if new_summary:
            with get_story_lock(story_id):
                latest = load_story(story_id)
                if latest is None or _get_chronicle_epoch(story_id) != snap_epoch:
                    return
                if (
                    latest.settings.auto_summarize
                    and latest.last_summarized_count == last_sum_at_snap
                    and len(latest.segments) >= n_segs
                    and [s.id for s in latest.segments[last_sum_at_snap:n_segs]] == snap_seg_ids
                    and latest.story_summary.strip() == existing_summary
                ):
                    latest.story_summary = new_summary
                    latest.last_summarized_count = n_segs
                    save_story(latest)


def _get_tailscale_info() -> tuple[str | None, str | None]:
    """Return (tailscale_ipv4, tailscale_dns_name) if Tailscale CLI is connected."""
    ts_ip: str | None = None
    ts_dns: str | None = None
    try:
        out = subprocess.check_output(["tailscale", "ip", "-4"], timeout=2, stderr=subprocess.DEVNULL)
        lines = [line.strip() for line in out.decode("utf-8", errors="ignore").splitlines() if line.strip()]
        if lines:
            ts_ip = lines[0]
    except Exception:
        pass
    try:
        out = subprocess.check_output(["tailscale", "status", "--json"], timeout=2, stderr=subprocess.DEVNULL)
        data = json.loads(out.decode("utf-8", errors="ignore"))
        dns = str((data.get("Self") or {}).get("DNSName") or "").rstrip(".")
        if dns:
            ts_dns = dns
    except Exception:
        pass
    return ts_ip, ts_dns


def _is_loopback_host(host: str) -> bool:
    cleaned = str(host or "").strip().strip("[]").lower().rstrip(".")
    if cleaned == "localhost":
        return True
    try:
        return ipaddress.ip_address(cleaned.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _cleanup_story_uploads(story_id: str, referenced_names: set[str] | None = None) -> int:
    """Remove uploaded files belonging to a deleted story (referenced or story-prefixed)."""
    if not UPLOADS_DIR.exists():
        return 0
    removed = 0
    root = UPLOADS_DIR.resolve()
    candidates: set[Path] = set()
    for name in (referenced_names or set()):
        safe = Path(str(name)).name
        if safe:
            candidates.add(UPLOADS_DIR / safe)
    prefix = f"{story_id}_"
    with _upload_quota_lock:
        try:
            for p in UPLOADS_DIR.iterdir():
                if p.name.startswith(prefix):
                    candidates.add(p)
        except OSError:
            pass
        for path in candidates:
            try:
                resolved = path.resolve()
                if not resolved.is_relative_to(root):
                    continue
                if resolved.is_file() or path.is_symlink():
                    path.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                pass
    return removed


def _validate_bind_security(
    bind_hosts: list[str],
    env: Any | None = None,
    argv: list[str] | None = None,
) -> list[str]:
    env_map = os.environ if env is None else env
    args = sys.argv[1:] if argv is None else argv
    non_loopback = [h for h in bind_hosts if not _is_loopback_host(h)]
    if not non_loopback:
        return []
    token = str(env_map.get("APP_AUTH_TOKEN", "") or "").strip()
    allow_unauth = ("--allow-unauthenticated" in args) or (
        str(env_map.get("ALLOW_UNAUTHENTICATED_NON_LOOPBACK", "") or "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    hosts_str = ", ".join(non_loopback)
    if not token and not allow_unauth:
        raise RuntimeError(
            f"Refusing to bind beyond loopback ({hosts_str}) without APP_AUTH_TOKEN. "
            "Set APP_AUTH_TOKEN or pass --allow-unauthenticated "
            "(or ALLOW_UNAUTHENTICATED_NON_LOOPBACK=1) on a trusted private network."
        )
    if token and not allow_unauth and len(token) < MIN_AUTH_TOKEN_LEN:
        raise RuntimeError(
            f"Refusing to bind beyond loopback ({hosts_str}) with weak APP_AUTH_TOKEN "
            f"(minimum {MIN_AUTH_TOKEN_LEN} characters required; got {len(token)})."
        )
    return non_loopback


def _is_tailscale_ip(host: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(str(host or "").strip().strip("[]"))
        return isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in ipaddress.IPv4Network("100.64.0.0/10")
    except ValueError:
        return False


def main() -> None:
    ensure_scenarios_dir()
    use_tailscale = "--tailscale" in sys.argv[1:] or os.environ.get("TAILSCALE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    bind_hosts: list[str] = [APP_HOST]
    ts_ip, ts_dns = _get_tailscale_info() if (use_tailscale or APP_HOST in {"0.0.0.0", "::"}) else (None, None)

    if use_tailscale and APP_HOST in {"127.0.0.1", "localhost"}:
        if not ts_ip:
            raise RuntimeError("TAILSCALE requested, but no Tailscale IPv4 address was found.")
        bind_hosts = [APP_HOST, ts_ip]

    non_loopback = _validate_bind_security(bind_hosts, os.environ, sys.argv[1:])

    server_allowed_hosts: set[str] = {"127.0.0.1", "localhost", "::1"}
    for h in bind_hosts:
        norm = str(h or "").strip().strip("[]").lower().rstrip(".")
        if norm and norm not in {"0.0.0.0", "::"}:
            server_allowed_hosts.add(norm)
    if ts_ip:
        server_allowed_hosts.add(ts_ip.strip().lower())
    if ts_dns:
        server_allowed_hosts.add(ts_dns.strip().lower().rstrip("."))

    tls_cert = os.environ.get("TLS_CERT", "").strip()
    tls_key = os.environ.get("TLS_KEY", "").strip()
    if bool(tls_cert) != bool(tls_key):
        raise RuntimeError("Both TLS_CERT and TLS_KEY must be set to enable TLS.")
    ssl_ctx: ssl.SSLContext | None = None
    if tls_cert and tls_key:
        ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ssl_ctx.load_cert_chain(certfile=tls_cert, keyfile=tls_key)
    scheme = "https" if ssl_ctx is not None else "http"

    servers: list[ThreadingHTTPServer] = []
    for host in bind_hosts:
        try:
            srv = RPGHTTPServer((host, APP_PORT), RPGRequestHandler)
        except OSError as exc:
            for already in servers:
                already.server_close()
            if exc.errno == errno.EADDRINUSE:
                print(
                    f"Error: Port {APP_PORT} on {host} is already in use. "
                    "An instance of AI RPG Harness may already be running "
                    f"(try `./start.sh status`, `./start.sh stop`, or `PORT={APP_PORT + 1} ./start.sh`).",
                    file=sys.stderr,
                    flush=True,
                )
                sys.exit(1)
            raise
        if ssl_ctx is not None:
            srv.socket = ssl_ctx.wrap_socket(srv.socket, server_side=True)
        srv.allowed_hosts = set(server_allowed_hosts)
        servers.append(srv)
        print(f"AI RPG Harness listening on {scheme}://{host}:{APP_PORT}", flush=True)

    if ts_ip and ("0.0.0.0" in bind_hosts or ts_ip in bind_hosts):
        print(f"Tailscale IP URL:  {scheme}://{ts_ip}:{APP_PORT}", flush=True)
    if ts_dns and ("0.0.0.0" in bind_hosts or ts_ip in bind_hosts):
        print(f"Tailscale DNS URL: {scheme}://{ts_dns}:{APP_PORT}", flush=True)
    if non_loopback and ssl_ctx is None:
        non_ts_hosts = [h for h in non_loopback if h != ts_ip and not _is_tailscale_ip(h)]
        if non_ts_hosts:
            print(
                f"WARNING: Binding {', '.join(non_ts_hosts)} over cleartext HTTP without TLS. "
                "Tokens, API keys, and stories are unencrypted in transit. "
                "Set TLS_CERT/TLS_KEY or place behind a TLS reverse proxy / Tailscale Serve.",
                file=sys.stderr,
                flush=True,
            )
    if non_loopback and not os.environ.get("APP_AUTH_TOKEN", "").strip():
        print(
            f"Warning: Binding beyond loopback ({', '.join(non_loopback)}) without APP_AUTH_TOKEN set.",
            flush=True,
        )
    print(f"Expecting llama-server at {LLM_URL}", flush=True)

    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    def _handle_sigterm(_signum, _frame) -> None:
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        for srv in servers:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    main()
