"""Native Chronicle engine: Time awareness, Inner Self++ NPC brains, and Auto-Cards++."""

from __future__ import annotations

import copy
import json
import re
import time
import uuid
from collections import Counter
from typing import Any

NATIVE_CHRONICLE_ID = "native-chronicle"
NATIVE_CHRONICLE_NAME = "Chronicle (⏳🎭🎴)"
NATIVE_CHRONICLE_VERSION = "1.0"
NATIVE_CHRONICLE_DESCRIPTION = (
    "Native harness engine combining living time awareness & obligations, "
    "Inner Self++ NPC brains, and Auto-Cards++ lore memory."
)

DEFAULT_BANNED_TITLES: list[str] = [
    "North", "East", "South", "West",
    "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
    "Morning", "Afternoon", "Evening", "Night", "Midnight", "Noon", "Dawn", "Dusk",
    "Today", "Tomorrow", "Yesterday", "Now", "Here", "There",
    "Yes", "No", "Okay", "Well", "Hey", "Wait", "Stop", "Look", "Listen",
    "Perhaps", "Maybe", "Suddenly", "Finally", "Meanwhile", "However",
    "Chapter", "Part", "Scene", "Prologue", "Epilogue",
    "God", "Lord", "Lady", "Sir", "Madam", "Miss", "Mister", "Mr", "Mrs", "Ms", "Dr",
    "Mom", "Dad", "Mother", "Father", "Brother", "Sister", "Professor", "Captain",
    "The", "And", "But", "For", "Nor", "Yet", "She", "Her", "His", "Him", "They", "Them",
    "You", "Your", "Our", "Its", "Who", "What", "When", "Where", "Why", "How",
    "One", "Two", "Three", "Four", "Five", "First", "Second", "Third", "Last", "Next",
]

DEFAULT_CONFIG: dict[str, Any] = {
    "paused": False,
    "card_cooldown": 10,
    "card_memory_limit": 3200,
    "card_compression_ratio": 25,
    "detect_from_inputs": False,
    "ban_opening_titles": True,
    "ignore_all_caps": True,
    "min_lookback": 2,
    "echo_guard": True,
    "show_thoughts_in_ui": False,
    "time_style": "auto",  # auto | clock | period
    "banned_titles": list(DEFAULT_BANNED_TITLES),
    "locked_card_ids": [],
}

_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "that", "this",
    "these", "those", "with", "from", "into", "onto", "over", "under", "about",
    "around", "through", "between", "after", "before", "while", "during", "for",
    "of", "in", "on", "at", "to", "by", "as", "is", "are", "was", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "shall", "should", "can", "could", "may", "might", "must", "not", "no", "nor",
    "it", "its", "he", "him", "his", "she", "her", "hers", "they", "them", "their",
    "you", "your", "yours", "we", "us", "our", "i", "me", "my", "mine", "so", "too",
    "very", "just", "only", "also", "still", "even", "back", "out", "up", "down",
    "off", "again", "there", "here", "where", "when", "what", "who", "whom", "which",
})

_VALID_OBLIGATION_STATUSES = frozenset({"upcoming", "due_now", "late", "missed", "done", "cancelled"})
_VALID_OBLIGATION_KINDS = frozenset({"routine", "appointment", "duty", "deadline", "promise"})
_VALID_OBLIGATION_REPEATS = frozenset({"", "daily"})
_VALID_TEMPOS = frozenset({"calm", "rising", "tense", "climax", "aftermath", "stalling"})
_VALID_CARD_TYPES = frozenset({"Character", "Location", "Faction", "Item", "Lore", "Concept", "Custom", "class"})

_TITLE_WORD_RE = re.compile(r"\b([A-Z][a-z]+(?:['’][a-z]+)?(?:\s+(?:of|the|de|van|von)\s+)?(?:\s+[A-Z][a-z]+(?:['’][a-z]+)?){0,2})\b")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.I)

_MAX_CHARACTER_MEMORIES = 14
_MAX_TIMELINE_ENTRIES = 60
_MAX_HARD_FACTS = 40
_MAX_OBLIGATIONS = 30
_MAX_LOG_ENTRIES = 30
_MAX_PRESENT_CHARACTERS_IN_PROMPT = 6
_MAX_OFFSCREEN_CHARACTERS_IN_PROMPT = 8
_MAX_TIMELINE_IN_PREFIX = 16


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")
    return s[:48] or f"npc_{uuid.uuid4().hex[:6]}"


def _clean_str(value: Any, max_len: int = 300) -> str:
    if value is None:
        return ""
    s = " ".join(str(value).strip().split())
    return s[:max_len]


def _clean_str_list(items: Any, *, max_items: int = 12, max_len: int = 160) -> list[str]:
    if not isinstance(items, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        s = _clean_str(raw, max_len)
        if not s:
            continue
        k = s.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


def infer_period(minutes: int) -> str:
    m = minutes % 1440
    if m < 300:
        return "Late Night"
    if m < 420:
        return "Dawn"
    if m < 690:
        return "Morning"
    if m < 810:
        return "Midday"
    if m < 1020:
        return "Afternoon"
    if m < 1140:
        return "Dusk"
    if m < 1290:
        return "Evening"
    return "Night"


def format_hhmm(minutes: int) -> str:
    m = minutes % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def format_timestamp(
    day: int,
    minutes: int,
    *,
    time_style: str = "auto",
    date_label: str = "",
) -> str:
    d = max(1, int(day))
    m = int(minutes) % 1440
    period = infer_period(m)
    hhmm = format_hhmm(m)
    prefix = date_label.strip() if date_label.strip() else f"Day {d}"
    if time_style == "period":
        return f"{prefix} · {period}"
    return f"{prefix} · {hhmm} ({period})"


def format_short_stamp(day: int, minutes: int) -> str:
    return f"D{max(1, int(day))} {format_hhmm(int(minutes))}"


def advance_clock(clock: dict[str, Any], delta_minutes: int) -> int:
    """Advance clock dict in place by delta_minutes; returns applied delta."""
    delta = _clamp(_safe_int(delta_minutes, 0), -1440, 60 * 24 * 365)
    cur_total = (max(1, _safe_int(clock.get("day"), 1)) - 1) * 1440 + (_safe_int(clock.get("minutes"), 540) % 1440)
    new_total = max(0, cur_total + delta)
    clock["day"] = (new_total // 1440) + 1
    clock["minutes"] = new_total % 1440
    clock["period"] = infer_period(clock["minutes"])
    return new_total - cur_total


def _total_minutes(day: int, minutes: int) -> int:
    return (max(1, int(day)) - 1) * 1440 + (int(minutes) % 1440)


_PLACEHOLDER_VALUES = frozenset({"unknown", "n/a", "na", "none", "unspecified", "null", "tbd"})
_STAMP_SPLIT_RE = re.compile(r"(?=\[D\d+\s+\d{2}:\d{2}\])")


def _clean_optional_value(value: Any, max_len: int = 120) -> str:
    s = _clean_str(value, max_len)
    return "" if s.lower() in _PLACEHOLDER_VALUES else s


def _content_tokens(text: str) -> set[str]:
    clean = re.sub(r"^\[D\d+\s+\d{2}:\d{2}\]\s*", "", str(text or ""))
    out: set[str] = set()
    for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", clean):
        wl = re.sub(r"['’]s$", "", w.lower())
        if (len(wl) >= 3 or wl.isdigit()) and wl not in _STOPWORDS:
            out.add(wl)
    return out


def _is_near_duplicate(candidate: str, existing: list[str], *, threshold: float = 0.58) -> bool:
    cand_norm = re.sub(r"^\[D\d+\s+\d{2}:\d{2}\]\s*", "", str(candidate or "")).strip().lower()
    if not cand_norm:
        return True
    cand_toks = _content_tokens(cand_norm)
    for item in existing:
        item_norm = re.sub(r"^\[D\d+\s+\d{2}:\d{2}\]\s*", "", str(item or "")).strip().lower()
        if not item_norm:
            continue
        if cand_norm == item_norm or (len(cand_norm) >= 16 and (cand_norm in item_norm or item_norm in cand_norm)):
            return True
        if not cand_toks:
            continue
        item_toks = _content_tokens(item_norm)
        if not item_toks:
            continue
        overlap = len(cand_toks & item_toks)
        smaller = min(len(cand_toks), len(item_toks))
        union = len(cand_toks | item_toks)
        if (smaller >= 3 and overlap / smaller >= 0.75) or (union > 0 and overlap / union >= threshold):
            return True
    return False


def format_duration(minutes: int) -> str:
    """Format a positive duration in minutes (never collapses small deltas to 'now')."""
    abs_m = max(0, int(minutes))
    if abs_m < 60:
        return f"{abs_m}m"
    days = abs_m // 1440
    rem = abs_m % 1440
    hours = rem // 60
    mins = rem % 60
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if mins and not days:
        parts.append(f"{mins}m")
    return " ".join(parts) or f"{abs_m}m"


def format_relative_delta(diff_minutes: int) -> str:
    """Format signed minutes difference (due - now)."""
    if abs(diff_minutes) <= 5:
        return "now"
    span = format_duration(abs(diff_minutes))
    return f"in {span}" if diff_minutes > 0 else f"{span} late"


def _normalize_repeat(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in ("daily", "everyday", "every day", "each day"):
        return "daily"
    return raw if raw in _VALID_OBLIGATION_REPEATS else ""


def _parse_minutes(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value < 1440 else None


def _obligation_end_total(due_day: int, due_min: int, end_min: int | None) -> int:
    start_t = _total_minutes(due_day, due_min)
    if end_min is None:
        return start_t
    span = (end_min - due_min) % 1440
    return start_t + (span if span > 0 else 1440)


def _format_obligation_time_range(ob: dict[str, Any]) -> str:
    start_min = _parse_minutes(ob.get("due_minutes"))
    if start_min is None:
        return ""
    end_min = _parse_minutes(ob.get("end_minutes"))
    if end_min is not None:
        return f"{format_hhmm(start_min)}–{format_hhmm(end_min)}"
    return format_hhmm(start_min)


def _format_obligation_relative(ob: dict[str, Any], now_t: int) -> str:
    due_day = ob.get("due_day")
    due_min = _parse_minutes(ob.get("due_minutes"))
    if isinstance(due_day, int) and due_min is not None:
        start_t = _total_minutes(due_day, due_min)
        end_min = _parse_minutes(ob.get("end_minutes"))
        if end_min is not None:
            end_t = _obligation_end_total(due_day, due_min, end_min)
            if now_t < start_t - 5:
                return format_relative_delta(start_t - now_t)
            if now_t <= end_t:
                left = end_t - now_t
                return f"ends in {format_duration(left)}" if left > 5 else "ending now"
            return f"ended {format_duration(now_t - end_t)} ago"
        return format_relative_delta(start_t - now_t)
    return str(ob.get("due_label") or "")


def refresh_obligation_statuses(
    obligations: list[dict[str, Any]],
    day: int,
    minutes: int,
) -> None:
    now_t = _total_minutes(day, minutes)
    for ob in obligations:
        status = str(ob.get("status") or "upcoming")
        if status == "cancelled":
            continue
        repeat = _normalize_repeat(ob.get("repeat"))
        due_day = ob.get("due_day")
        due_min = _parse_minutes(ob.get("due_minutes"))
        end_min = _parse_minutes(ob.get("end_minutes"))

        if repeat == "daily":
            if status == "done":
                done_day = ob.get("done_day")
                if isinstance(done_day, int) and day > done_day:
                    ob["due_day"] = day
                    ob["status"] = "upcoming"
                    ob.pop("done_day", None)
                    due_day = day
                else:
                    continue
            elif isinstance(due_day, int) and due_day < day:
                if due_min is not None:
                    prev_end_t = _obligation_end_total(due_day, due_min, end_min)
                    if now_t > prev_end_t + 180:
                        ob["due_day"] = day
                        due_day = day
                else:
                    ob["due_day"] = day
                    due_day = day
            elif due_day is None:
                ob["due_day"] = day
                due_day = day
        elif status == "done":
            continue

        if not isinstance(due_day, int) or due_min is None:
            continue
        start_t = _total_minutes(due_day, due_min)
        if end_min is not None:
            end_t = _obligation_end_total(due_day, due_min, end_min)
            if now_t < start_t - 10:
                ob["status"] = "upcoming"
            elif now_t <= end_t:
                ob["status"] = "due_now"
            elif now_t <= end_t + 180:
                ob["status"] = "late"
            else:
                ob["status"] = "missed"
        else:
            diff = start_t - now_t
            if diff > 10:
                ob["status"] = "upcoming"
            elif diff >= -10:
                ob["status"] = "due_now"
            elif diff >= -180:
                ob["status"] = "late"
            else:
                ob["status"] = "missed"


def default_chronicle_state() -> dict[str, Any]:
    return {
        "version": 1,
        "initialized": False,
        "turn_count": 0,
        "turns_since_card": 0,
        "last_echoes": [],
        "clock": {
            "day": 1,
            "minutes": 540,
            "date_label": "",
            "period": "Morning",
            "weather": "",
            "location": "",
            "last_delta_minutes": 0,
            "last_delta_reason": "",
            "world_note": "",
        },
        "obligations": [],
        "player": {
            "location": "",
            "condition": "",
            "attire": "",
            "carrying": [],
            "focus": "",
        },
        "characters": {},
        "facts": [],
        "timeline": [],
        "director": {
            "tempo": "calm",
            "nudge": "",
        },
        "card_memories": {},
        "opening_banned": [],
        "last_update_log": [],
        "config": copy.deepcopy(DEFAULT_CONFIG),
    }


def _normalize_config(raw: Any) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if not isinstance(raw, dict):
        return cfg
    cfg["paused"] = bool(raw.get("paused", cfg["paused"]))
    cfg["card_cooldown"] = _clamp(_safe_int(raw.get("card_cooldown"), cfg["card_cooldown"]), 1, 200)
    cfg["card_memory_limit"] = _clamp(_safe_int(raw.get("card_memory_limit"), cfg["card_memory_limit"]), 400, 12000)
    cfg["card_compression_ratio"] = _clamp(_safe_int(raw.get("card_compression_ratio"), cfg["card_compression_ratio"]), 10, 75)
    cfg["detect_from_inputs"] = bool(raw.get("detect_from_inputs", cfg["detect_from_inputs"]))
    cfg["ban_opening_titles"] = bool(raw.get("ban_opening_titles", cfg["ban_opening_titles"]))
    cfg["ignore_all_caps"] = bool(raw.get("ignore_all_caps", cfg["ignore_all_caps"]))
    cfg["min_lookback"] = _clamp(_safe_int(raw.get("min_lookback"), cfg["min_lookback"]), 0, 20)
    cfg["echo_guard"] = bool(raw.get("echo_guard", cfg["echo_guard"]))
    cfg["show_thoughts_in_ui"] = bool(raw.get("show_thoughts_in_ui", cfg["show_thoughts_in_ui"]))
    ts = str(raw.get("time_style") or "auto").strip().lower()
    cfg["time_style"] = ts if ts in ("auto", "clock", "period") else "auto"
    if isinstance(raw.get("banned_titles"), list):
        cfg["banned_titles"] = _clean_str_list(raw["banned_titles"], max_items=300, max_len=60)
    if isinstance(raw.get("locked_card_ids"), list):
        cfg["locked_card_ids"] = _clean_str_list(raw["locked_card_ids"], max_items=500, max_len=64)
    return cfg


def ensure_chronicle_state(story: Any) -> dict[str, Any]:
    if not isinstance(getattr(story, "script_state", None), dict):
        story.script_state = {}
    existing = story.script_state.get("chronicle")
    if not isinstance(existing, dict):
        state = default_chronicle_state()
        story.script_state["chronicle"] = state
        return state
    base = default_chronicle_state()
    for k, v in base.items():
        if k not in existing:
            existing[k] = v
    if not isinstance(existing.get("clock"), dict):
        existing["clock"] = copy.deepcopy(base["clock"])
    else:
        for k, v in base["clock"].items():
            existing["clock"].setdefault(k, v)
    if not isinstance(existing.get("player"), dict):
        existing["player"] = copy.deepcopy(base["player"])
    else:
        for k, v in base["player"].items():
            existing["player"].setdefault(k, v)
    if not isinstance(existing.get("director"), dict):
        existing["director"] = copy.deepcopy(base["director"])
    if not isinstance(existing.get("characters"), dict):
        existing["characters"] = {}
    for list_key in ("obligations", "facts", "timeline", "opening_banned", "last_update_log", "last_echoes"):
        if not isinstance(existing.get(list_key), list):
            existing[list_key] = []
    if not isinstance(existing.get("card_memories"), dict):
        existing["card_memories"] = {}
    existing["config"] = _normalize_config(existing.get("config"))
    return existing


def is_chronicle_attached(story: Any) -> bool:
    for entry in getattr(story, "attached_scripts", None) or []:
        if isinstance(entry, dict) and entry.get("script_id") == NATIVE_CHRONICLE_ID and entry.get("enabled", True):
            return True
    return False


def is_chronicle_active(story: Any) -> bool:
    if not is_chronicle_attached(story):
        return False
    ch = story.script_state.get("chronicle") if isinstance(story.script_state, dict) else None
    if isinstance(ch, dict) and isinstance(ch.get("config"), dict) and ch["config"].get("paused"):
        return False
    return True


def native_script_descriptor() -> dict[str, Any]:
    now = time.time()
    return {
        "id": NATIVE_CHRONICLE_ID,
        "name": NATIVE_CHRONICLE_NAME,
        "description": NATIVE_CHRONICLE_DESCRIPTION,
        "version": NATIVE_CHRONICLE_VERSION,
        "library": "",
        "input": "",
        "context": "",
        "output": "",
        "native": True,
        "created_at": now,
        "updated_at": now,
    }


def _extract_title_candidates(text: str, *, ignore_all_caps: bool = True) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for seg in _SENTENCE_SPLIT_RE.split(text):
        seg = seg.strip()
        if not seg:
            continue
        for m in _TITLE_WORD_RE.finditer(seg):
            cand = " ".join(m.group(1).split()).strip(" '\".,;:!?()[]{}")
            if len(cand) < 2 or len(cand) > 48:
                continue
            if ignore_all_caps and cand.isupper():
                continue
            # Skip single capitalized word at the very start of a sentence (high false-positive rate)
            if m.start() == 0 and " " not in cand:
                continue
            found.append(cand)
    return found


def scan_card_candidates(
    story: Any,
    chronicle: dict[str, Any],
    *,
    lookback_segments: int = 6,
    max_candidates: int = 5,
) -> list[str]:
    """Ported Auto-Cards candidate scanner with banned/opening/cooldown/existing-card filters."""
    cfg = _normalize_config(chronicle.get("config"))
    segs = getattr(story, "segments", None) or []
    if len(segs) <= cfg["min_lookback"]:
        return []

    if cfg["ban_opening_titles"] and not chronicle.get("opening_banned") and segs:
        if segs[0].kind == "opening" and segs[0].text.strip():
            chronicle["opening_banned"] = _extract_title_candidates(
                segs[0].text, ignore_all_caps=cfg["ignore_all_caps"]
            )[:80]

    banned = {b.strip().lower() for b in cfg["banned_titles"] if b.strip()}
    if cfg["ban_opening_titles"]:
        banned.update(b.strip().lower() for b in chronicle.get("opening_banned", []) if b.strip())

    pc_name = str(getattr(story, "character_name", "") or "").strip().lower()
    if pc_name:
        banned.add(pc_name)
        for part in pc_name.split():
            if len(part) >= 2:
                banned.add(part)

    existing_terms: set[str] = set()
    for card in getattr(story, "story_cards", None) or []:
        t = str(getattr(card, "title", "") or "").strip().lower()
        if t:
            existing_terms.add(t)
        for k in str(getattr(card, "keys", "") or "").split(","):
            ks = k.strip().lower()
            if ks:
                existing_terms.add(ks)

    # Also skip names already tracked as NPC brains? No — NPCs may still deserve Story Cards if none exists.
    slice_end = len(segs)
    slice_start = max(0, slice_end - max(1, lookback_segments))
    counts: Counter[str] = Counter()
    display: dict[str, str] = {}
    for seg in segs[slice_start:slice_end]:
        if not cfg["detect_from_inputs"] and seg.kind in ("do", "say", "story"):
            continue
        for cand in _extract_title_candidates(seg.text, ignore_all_caps=cfg["ignore_all_caps"]):
            key = cand.lower()
            if key in banned or key in existing_terms:
                continue
            if any(part in _STOPWORDS for part in key.split()[:1]) and " " not in key:
                continue
            counts[key] += 1
            display.setdefault(key, cand)

    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))
    out = [display[k] for k, _ in ranked[:max_candidates]]
    # Always allow tracked NPCs that still lack a Story Card, even if introduced in the opening.
    out_lower = {x.lower() for x in out}
    for c in (chronicle.get("characters") or {}).values():
        if not isinstance(c, dict):
            continue
        cname = str(c.get("name") or "").strip()
        cl = cname.lower()
        if not cname or cl in existing_terms or cl in out_lower or (pc_name and cl == pc_name):
            continue
        out.insert(0, cname)
        out_lower.add(cl)
        if len(out) >= max_candidates + 2:
            break
    return out[: max_candidates + 2]


def _match_word(text_lower: str, term: str) -> bool:
    t = str(term or "").strip().lower()
    if not t:
        return False
    pat = r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])"
    return re.search(pat, text_lower) is not None


def detect_present_characters(
    chronicle: dict[str, Any],
    recent_text: str,
) -> tuple[list[tuple[str, dict[str, Any]]], list[tuple[str, dict[str, Any]]]]:
    """Split characters into (present_or_triggered, offscreen) lists."""
    text_lower = (recent_text or "").lower()
    chars = chronicle.get("characters") or {}
    present: list[tuple[str, dict[str, Any]]] = []
    offscreen: list[tuple[str, dict[str, Any]]] = []
    for cid, c in chars.items():
        if not isinstance(c, dict) or not c.get("name"):
            continue
        names = [c["name"]] + list(c.get("aliases") or [])
        mentioned = any(_match_word(text_lower, n) for n in names) if text_lower else False
        if c.get("present") or mentioned:
            present.append((cid, c))
        else:
            offscreen.append((cid, c))
    # Order by most recently seen
    sort_key = lambda pair: (_safe_int(pair[1].get("last_seen_day"), 0), _safe_int(pair[1].get("last_seen_minutes"), 0))
    present.sort(key=sort_key, reverse=True)
    offscreen.sort(key=sort_key, reverse=True)
    return present, offscreen


def _collect_ignore_tokens(story: Any, chronicle: dict[str, Any]) -> set[str]:
    terms: set[str] = set()
    pc = str(getattr(story, "character_name", "") or "").strip().lower()
    if pc:
        terms.update(pc.split())
    for c in (chronicle.get("characters") or {}).values():
        if isinstance(c, dict):
            for n in [c.get("name", "")] + list(c.get("aliases") or []):
                terms.update(str(n).lower().split())
    for card in getattr(story, "story_cards", None) or []:
        t = str(getattr(card, "title", "") or "").lower()
        terms.update(t.split())
    loc = str((chronicle.get("clock") or {}).get("location") or "").lower()
    if loc:
        terms.update(loc.split())
    return {t for t in terms if len(t) >= 2}


def detect_echoes(
    ai_texts: list[str],
    ignore_tokens: set[str] | None = None,
    *,
    max_items: int = 4,
) -> list[str]:
    """Conservative repetition detector for crutch phrases/openers across recent AI turns."""
    recent = [t.strip() for t in ai_texts if t and t.strip()][-5:]
    if len(recent) < 3:
        return []
    ignore = ignore_tokens or set()

    turn_ngrams: list[set[str]] = []
    total_counts: Counter[str] = Counter()
    for text in recent:
        words = [w.lower() for w in _WORD_RE.findall(text)]
        seen_in_turn: set[str] = set()
        for n in (4, 3):
            for i in range(0, max(0, len(words) - n + 1)):
                chunk = words[i : i + n]
                # Require meaningful non-stopword content and skip names/locations
                if any(w in ignore for w in chunk):
                    continue
                content = [w for w in chunk if w not in _STOPWORDS and len(w) >= 3]
                if len(content) < 2:
                    continue
                phrase = " ".join(chunk)
                total_counts[phrase] += 1
                seen_in_turn.add(phrase)
        turn_ngrams.append(seen_in_turn)

    turn_freq: Counter[str] = Counter()
    for s in turn_ngrams:
        for p in s:
            turn_freq[p] += 1

    # Only flag phrases appearing in 3+ distinct recent turns (or 4+ times across >=2 turns)
    candidates = [
        (p, turn_freq[p], total_counts[p])
        for p in turn_freq
        if turn_freq[p] >= 3 or (turn_freq[p] >= 2 and total_counts[p] >= 4)
    ]
    # Prefer longer, more frequent phrases; suppress substrings of already-selected phrases
    candidates.sort(key=lambda x: (-x[1], -len(x[0].split()), -x[2], x[0]))
    selected: list[str] = []
    for p, _, _ in candidates:
        if any(p in s or s in p for s in selected):
            continue
        selected.append(p)
        if len(selected) >= max_items:
            break
    return selected


def _compute_prompt_limits(prompt_budget: int | None) -> dict[str, int]:
    """Scale Chronicle prompt caps with the model's prompt budget (baseline at ~8k)."""
    if prompt_budget is None:
        return {
            "facts": _MAX_HARD_FACTS,
            "timeline": _MAX_TIMELINE_IN_PREFIX,
            "obligations": 10,
            "present": _MAX_PRESENT_CHARACTERS_IN_PROMPT,
            "offscreen": _MAX_OFFSCREEN_CHARACTERS_IN_PROMPT,
            "knows": 6,
            "does_not_know": 6,
            "memories": 4,
            "card_memories": 6,
            "carrying": 8,
        }
    ratio = max(0.75, min(4.0, float(prompt_budget) / 8192.0))
    return {
        "facts": max(20, min(_MAX_HARD_FACTS, int(round(40 * ratio)))),
        "timeline": max(10, min(_MAX_TIMELINE_ENTRIES, int(round(16 * ratio)))),
        "obligations": max(8, min(_MAX_OBLIGATIONS, int(round(10 * ratio)))),
        "present": max(4, min(16, int(round(6 * ratio)))),
        "offscreen": max(6, min(24, int(round(8 * ratio)))),
        "knows": max(4, min(16, int(round(6 * ratio)))),
        "does_not_know": max(4, min(16, int(round(6 * ratio)))),
        "memories": max(3, min(_MAX_CHARACTER_MEMORIES, int(round(4 * ratio)))),
        "card_memories": max(4, min(24, int(round(6 * ratio)))),
        "carrying": max(6, min(20, int(round(8 * ratio)))),
    }


def _format_character_dossier(
    c: dict[str, Any],
    *,
    full: bool = True,
    knows_limit: int = 6,
    does_not_know_limit: int = 6,
    memories_limit: int = 4,
) -> str:
    name = c.get("name", "Unknown")
    if not full:
        bits = [name]
        if c.get("role"):
            bits.append(f"({c['role']})")
        loc = c.get("location") or ""
        last_seen = c.get("last_seen") or ""
        status = c.get("offscreen_status") or c.get("goal") or ""
        tail = " | ".join(b for b in [f"last: {last_seen}" if last_seen else "", f"at: {loc}" if loc else "", status] if b)
        return f"- {' '.join(bits)}: {tail}" if tail else f"- {' '.join(bits)}"

    header = f"- **{name}**"
    if c.get("role"):
        header += f" ({c['role']})"
    lines = [header]
    if c.get("voice"):
        lines.append(f"  Voice: {c['voice']}")
    meta = []
    if c.get("mood"):
        meta.append(f"Mood: {c['mood']}")
    if c.get("relationship"):
        meta.append(f"Rel: {c['relationship']}")
    if meta:
        lines.append("  " + " | ".join(meta))
    if c.get("goal"):
        lines.append(f"  Wants: {c['goal']}")
    if c.get("thought"):
        lines.append(f"  Private thought: {c['thought']}")
    if c.get("knows"):
        lines.append(f"  Knows: {'; '.join(c['knows'][-knows_limit:])}")
    if c.get("does_not_know"):
        lines.append(f"  Does NOT know: {'; '.join(c['does_not_know'][-does_not_know_limit:])}")
    if c.get("memories"):
        lines.append(f"  Recent memory: {' / '.join(c['memories'][-memories_limit:])}")
    return "\n".join(lines)


def build_prompt_blocks(
    story: Any,
    *,
    triggered_card_ids: set[str] | None = None,
    prompt_budget: int | None = None,
) -> dict[str, str]:
    """Build cache-friendly prompt blocks: slow `static_prefix` and fast `volatile_tail`."""
    if not is_chronicle_active(story):
        return {"static_prefix": "", "volatile_tail": ""}

    ch = ensure_chronicle_state(story)
    cfg = ch["config"]
    clock = ch["clock"]
    day = _safe_int(clock.get("day"), 1)
    minutes = _safe_int(clock.get("minutes"), 540)
    refresh_obligation_statuses(ch["obligations"], day, minutes)
    limits = _compute_prompt_limits(prompt_budget)

    # --- 1. SLOW / PREFIX-STABLE BLOCK ---
    static_parts: list[str] = []
    facts = ch.get("facts") or []
    if facts:
        static_parts.append("## Established Facts\n" + "\n".join(f"- {f}" for f in facts[-limits["facts"]:]))
    timeline = ch.get("timeline") or []
    if timeline:
        tl_lines = []
        for item in timeline[-limits["timeline"]:]:
            stamp = item.get("stamp") or format_short_stamp(item.get("day", 1), item.get("minutes", 0))
            loc = f" @ {item['location']}" if item.get("location") else ""
            tl_lines.append(f"- [{stamp}{loc}] {item.get('summary', '')}")
        static_parts.append("## Timeline\n" + "\n".join(tl_lines))

    # --- 2. VOLATILE / PER-TURN TAIL BLOCK ---
    tail_parts: list[str] = []

    if ch.get("initialized") or ch.get("turn_count", 0) > 0:
        stamp = format_timestamp(day, minutes, time_style=cfg["time_style"], date_label=clock.get("date_label", ""))
        scene_bits = [f"Time: {stamp}"]
        delta = _safe_int(clock.get("last_delta_minutes"), 0)
        if delta > 0:
            reason = f" ({clock['last_delta_reason']})" if clock.get("last_delta_reason") else ""
            scene_bits.append(f"Elapsed: +{format_duration(delta)}{reason}")
        if clock.get("location"):
            scene_bits.append(f"Location: {clock['location']}")
        if clock.get("weather"):
            scene_bits.append(f"Weather: {clock['weather']}")
        block_lines = ["## Chronicle Scene", " | ".join(scene_bits)]
        if clock.get("world_note"):
            block_lines.append(f"World state: {clock['world_note']}")
        tail_parts.append("\n".join(block_lines))

    # Obligations & routines (upcoming within 24h, due_now, late, missed)
    now_t = _total_minutes(day, minutes)
    active_obs: list[str] = []
    for ob in ch.get("obligations") or []:
        st = ob.get("status", "upcoming")
        if st in ("done", "cancelled"):
            continue
        due_txt = ""
        repeat = _normalize_repeat(ob.get("repeat"))
        end_min = _parse_minutes(ob.get("end_minutes"))
        time_range = _format_obligation_time_range(ob)
        if isinstance(ob.get("due_day"), int) and _parse_minutes(ob.get("due_minutes")) is not None:
            diff = _total_minutes(ob["due_day"], ob["due_minutes"]) - now_t
            if st == "upcoming" and diff > 60 * 36:
                continue
            due_txt = _format_obligation_relative(ob, now_t)
        elif ob.get("due_label"):
            due_txt = ob["due_label"]
        label = ob.get("title", "").strip()
        if not label:
            continue
        note = f" — {ob['note']}" if ob.get("note") else ""
        meta_bits: list[str] = []
        if repeat == "daily":
            meta_bits.append(f"daily {time_range}".strip())
        elif end_min is not None and time_range:
            meta_bits.append(time_range)
        if due_txt:
            meta_bits.append(due_txt)
        tag = f" [{st.upper().replace('_', ' ')}{', ' + ', '.join(meta_bits) if meta_bits else ''}]" if (st != "upcoming" or meta_bits) else ""
        active_obs.append(f"- {label}{tag}{note}")
    if active_obs:
        tail_parts.append(
            "## Active Obligations & Routines\n"
            + "\n".join(active_obs[:limits["obligations"]])
            + "\n(Respect these naturally: characters feel the pull or fallout of being early, on time, late, or skipping.)"
        )

    # Light-touch Player Snapshot (only emit non-empty fields)
    p = ch.get("player") or {}
    p_bits: list[str] = []
    if p.get("attire"):
        p_bits.append(f"Wearing: {p['attire']}")
    if p.get("condition"):
        p_bits.append(f"State: {p['condition']}")
    if p.get("carrying"):
        p_bits.append(f"Carrying: {', '.join(p['carrying'][:limits['carrying']])}")
    if p.get("focus"):
        p_bits.append(f"Focus: {p['focus']}")
    if p_bits:
        tail_parts.append("## Protagonist Snapshot\n" + " | ".join(p_bits))

    # Present vs Offscreen NPC Brains
    recent_text = "\n".join(s.text for s in (story.segments or [])[-4:] if getattr(s, "text", "").strip())
    present, offscreen = detect_present_characters(ch, recent_text)
    if present:
        tail_parts.append(
            "## Active Characters (stay true to voice, goals, and knowledge limits)\n"
            + "\n".join(
                _format_character_dossier(
                    c,
                    full=True,
                    knows_limit=limits["knows"],
                    does_not_know_limit=limits["does_not_know"],
                    memories_limit=limits["memories"],
                )
                for _, c in present[:limits["present"]]
            )
        )
    if offscreen:
        tail_parts.append(
            "## Elsewhere / Offscreen\n"
            + "\n".join(_format_character_dossier(c, full=False) for _, c in offscreen[:limits["offscreen"]])
        )

    # Triggered Auto-Card timestamped memories (also include current clock.location card)
    mem_card_ids = set(triggered_card_ids or ())
    cur_loc = str(clock.get("location") or "").strip().lower()
    if cur_loc:
        for c in (story.story_cards or []):
            if c.title.strip().lower() == cur_loc:
                mem_card_ids.add(c.id)
    if mem_card_ids:
        mem_lines: list[str] = []
        card_map = {c.id: c.title for c in (story.story_cards or [])}
        for cid, info in (ch.get("card_memories") or {}).items():
            if cid not in mem_card_ids or not isinstance(info, dict):
                continue
            mem = str(info.get("memory") or "").strip()
            if mem:
                entries = [e.strip() for e in _STAMP_SPLIT_RE.split(mem) if e.strip()]
                snippet = " ".join(entries[-limits["card_memories"]:]) if entries else mem
                mem_lines.append(f"- {card_map.get(cid, cid)}: {snippet}")
        if mem_lines:
            tail_parts.append("## Card Memories\n" + "\n".join(mem_lines))

    # Living-world nudge
    director = ch.get("director") or {}
    nudge = str(director.get("nudge") or "").strip()
    if nudge:
        tail_parts.append(f"[Living-World Cue: {nudge}]")

    # Soft anti-echo whisper
    if cfg["echo_guard"]:
        echoes = ch.get("last_echoes") or []
        if echoes:
            tail_parts.append(
                "[Style note: vary phrasing if natural; recent turns repeated: "
                + ", ".join(f'"{e}"' for e in echoes[:4])
                + ".]"
            )

    return {
        "static_prefix": "\n\n".join(static_parts),
        "volatile_tail": "\n\n".join(tail_parts),
    }


def parse_json_object(raw: str) -> dict[str, Any] | None:
    """Extract a JSON object from raw LLM text (handles code fences & surrounding prose)."""
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    candidates = [text]
    m = _JSON_FENCE_RE.search(text)
    if m:
        candidates.insert(0, m.group(1).strip())
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(text[first_brace : last_brace + 1])
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            # Retry after stripping trailing commas before } or ]
            fixed = re.sub(r",\s*([}\]])", r"\1", cand)
            try:
                obj = json.loads(fixed)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    return None


def build_updater_messages(
    story: Any,
    chronicle: dict[str, Any],
    latest_ai_text: str,
    *,
    recent_user_text: str = "",
    card_candidates: list[str] | None = None,
) -> list[dict[str, str]]:
    """Build single-pass structured JSON updater prompt for Time + IS++ + AC++."""
    clock = chronicle["clock"]
    cfg = chronicle["config"]
    day = _safe_int(clock.get("day"), 1)
    minutes = _safe_int(clock.get("minutes"), 540)
    stamp = format_timestamp(day, minutes, time_style="clock", date_label=clock.get("date_label", ""))

    # Compact snapshot of existing state
    chars_summary = {}
    for cid, c in (chronicle.get("characters") or {}).items():
        if not isinstance(c, dict):
            continue
        chars_summary[c.get("name", cid)] = {
            "role": c.get("role", ""),
            "mood": c.get("mood", ""),
            "goal": c.get("goal", ""),
            "relationship": c.get("relationship", ""),
            "present": bool(c.get("present")),
            "location": c.get("location", ""),
            "knows": (c.get("knows") or [])[-4:],
            "does_not_know": (c.get("does_not_know") or [])[-4:],
        }

    obs_summary = [
        {
            "id": ob.get("id"),
            "title": ob.get("title"),
            "due_day": ob.get("due_day"),
            "due_minutes": ob.get("due_minutes"),
            "end_minutes": ob.get("end_minutes"),
            "repeat": _normalize_repeat(ob.get("repeat")),
            "status": ob.get("status"),
            "kind": ob.get("kind"),
            "note": ob.get("note", ""),
        }
        for ob in (chronicle.get("obligations") or [])
        if ob.get("status") not in ("done", "cancelled")
    ]

    is_init = bool(chronicle.get("initialized"))
    locked_ids = set(cfg.get("locked_card_ids") or [])
    cards_summary: list[dict[str, Any]] = []
    for c in (story.story_cards or [])[:25]:
        item: dict[str, Any] = {
            "id": c.id,
            "title": c.title,
            "type": c.card_type,
            "locked": c.id in locked_ids,
        }
        if not is_init:
            entry_text = _clean_str(getattr(c, "entry", ""), 280)
            desc_text = _clean_str(getattr(c, "description", ""), 200)
            if entry_text:
                item["entry"] = entry_text
            if desc_text and desc_text.lower() != entry_text.lower():
                item["description"] = desc_text
        cards_summary.append(item)

    segs = getattr(story, "segments", None) or []
    if is_init:
        prior_context = "\n\n".join(
            s.text.strip()[:550] for s in segs[-4:-1] if getattr(s, "text", "").strip()
        )
    else:
        # On Turn 1, include the full opening scene so time-of-day, setting, and obligations aren't truncated.
        opening_parts: list[str] = []
        if segs and segs[0].kind == "opening" and segs[0].text.strip():
            opening_parts.append(segs[0].text.strip()[:2400])
        for s in segs[1:-1][-3:]:
            if getattr(s, "text", "").strip():
                opening_parts.append(s.text.strip()[:600])
        prior_context = "\n\n".join(opening_parts)

    cand_note = ""
    if card_candidates:
        cand_note = (
            "\nAuto-Cards cooldown is ready. Optional new-card candidates (including tracked NPCs missing cards): "
            + ", ".join(card_candidates)
            + ". Only emit `new_card_requests` for genuinely plot-important entities (max 1)."
        )

    system_prompt = (
        "You are Chronicle, the backstage state tracker for a living-world interactive fiction GM.\n"
        "It works for ANY genre (modern slice-of-life, college, maid/period drama, knightly fantasy, sci-fi, mystery).\n"
        "Return ONLY a single valid JSON object matching the schema below. Omit unchanged keys or use empty arrays.\n\n"
        "Rules:\n"
        "1. TIME: Estimate realistic elapsed `delta_minutes` for this beat (dialogue 1-5m, meal/task 15-45m, travel 20-120m, sleep 360-540m, montage/skip accurately). Never blindly add 5m if nothing moved or hours clearly passed.\n"
        "   - On Turn 1 (`current_clock=UNSET`), you MUST infer `set_day` (int>=1) and `set_minutes` (0-1439) from scene cues! E.g. 'night', 'after dark', 'wine', 'dinner', 'bedtime', 'work tomorrow' -> 1200-1380 (20:00-23:00); 'sunrise', 'breakfast', 'morning class' -> 420-570 (07:00-09:30); 'afternoon' -> 780-960. Do NOT default to 09:00 for evening/night scenes.\n"
        "   - Leave `weather`, `location`, `date_label` empty `\"\"` if not stated (never write 'unknown' or 'n/a').\n"
        "   - Set `world_note` concisely only when time affects the world (e.g. 'Morning lecture starts soon', 'Market closing in 20m', 'Night watch rotating').\n"
        "2. OBLIGATIONS (natural routines/deadlines): Track real commitments mentioned or implied — e.g. 'work tomorrow at 7am' -> `due_day=2, due_minutes=420`, 'work every day 9-5' -> `due_day=1, due_minutes=540, end_minutes=1020, repeat=\"daily\"`, 'moving in tomorrow' -> `due_day=2`, 'class at 9' -> `due_minutes=540`. Keep active if skipped/delayed so lateness causes natural consequences.\n"
        "   - `due_minutes` / `end_minutes` are minutes since midnight (07:00 = 420, 09:00 = 540, 17:00 = 1020, 21:30 = 1290). Leave `end_minutes: null` for point-in-time events and `repeat: \"\"` for one-offs.\n"
        "3. PLAYER: Keep light-touch & genre-agnostic. Only fill fields that are actually notable right now (omit generic fluff).\n"
        "4. CHARACTERS (Inner Self++): Track named NPCs (never the protagonist). Record `voice` (1 short line), `goal`, `mood`, private `thought`, `relationship` to protagonist, `knows` vs `does_not_know` (enforce anti-omniscience!), `present` (true/false), `location`, `offscreen_status`, and brief `memory_add` (1 crisp NEW fact only; leave empty if nothing meaningfully new happened). Do NOT repeat facts already in `knows` or prior memories. Use `op`: `upsert`, `rename` (with `old_name`), or `delete`. **CRITICAL**: If a previously unnamed NPC (e.g. 'Unknown', 'Stranger', generic descriptor) reveals their real name, use `op: \"rename\"` with `old_name` set to the existing entry's name to preserve their history, memories, and relationship — do NOT create a duplicate via `upsert`.\n"
        "5. FACTS: Add ONLY settled hard truths (deaths, unique item ownership, revealed secrets, major status changes). Remove invalidated ones via `facts_remove`.\n"
        "6. LIVING-WORLD NUDGE: Assess `tempo` (`calm|rising|tense|climax|aftermath|stalling`) and an optional 1-sentence `nudge` ONLY when useful (e.g. stalling scene, overdue obligation, offscreen ripple). Leave empty if the scene flows naturally.\n"
        "7. TIMELINE: Add `timeline_entry` (1 sentence) only when a scene ends, location changes notably, a relationship milestone occurs, or a big time skip happens.\n"
        "8. CARD MEMORIES: Leave `card_memory_adds` EMPTY `[]` on ordinary back-and-forth turns! ONLY append a note for a genuinely new, concrete, durable event at/about that card (object broken, deal made, person moving in, secret revealed). NEVER paraphrase mood, tension, or atmosphere.\n"
        "9. EXISTING CARDS ON INIT: When `initialized=false`, `Existing cards` may include `entry`/`description` lore. Use them to seed accurate roles, voices, relationships, routines/obligations, and settled facts — but only set `present: true` for NPCs actually present in the opening or latest turn.\n"
    )

    schema_hint = (
        '{"time":{"delta_minutes":3,"reason":"brief conversation","set_day":null,"set_minutes":null,'
        '"date_label":"","weather":"","location":"","world_note":""},'
        '"obligations_upsert":[{"id":"","title":"","kind":"routine|appointment|duty|deadline|promise",'
        '"due_day":1,"due_minutes":540,"end_minutes":null,"repeat":"|daily","due_label":"","status":"upcoming|due_now|late|missed|done|cancelled","note":""}],'
        '"player":{"attire":"","condition":"","carrying":[],"focus":""},'
        '"characters":[{"op":"upsert|rename|delete","old_name":"","name":"","aliases":[],"role":"","voice":"",'
        '"goal":"","mood":"","thought":"","relationship":"","knows_add":[],"does_not_know_add":[],'
        '"present":true,"location":"","offscreen_status":"","memory_add":""}],'
        '"facts_add":[],"facts_remove":[],"card_memory_adds":[{"card_title":"","note":""}],'
        '"new_card_requests":[{"title":"","type":"Character|Location|Faction|Item|Lore"}],'
        '"timeline_entry":"","director":{"tempo":"calm","nudge":""}}'
    )

    clock_display = stamp if is_init else "UNSET (infer starting day & time of day from scene cues)"
    user_prompt = (
        f"initialized={is_init} | current_clock={clock_display} | "
        f"location={clock.get('location') or ''} | weather={clock.get('weather') or ''}\n"
        f"Protagonist: {story.character_name or 'Player'}\n"
        f"Existing facts: {json.dumps((chronicle.get('facts') or [])[-12:])}\n"
        f"Active obligations: {json.dumps(obs_summary)}\n"
        f"Tracked NPCs: {json.dumps(chars_summary)}\n"
        f"Existing cards: {json.dumps(cards_summary)}\n"
        f"{cand_note}\n\n"
        + (f"Recent prior context:\n{prior_context}\n\n" if prior_context else "")
        + (f"Latest player input:\n{recent_user_text.strip()[:800]}\n\n" if recent_user_text.strip() else "")
        + f"Latest narrative turn:\n{latest_ai_text.strip()[:2600]}\n\n"
        + f"Schema:\n{schema_hint}\nOutput JSON only:"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def build_card_generation_messages(
    story: Any,
    chronicle: dict[str, Any],
    title: str,
    card_type: str = "Lore",
) -> list[dict[str, str]]:
    """Ported Auto-Cards grounded prose card generator."""
    recent = "\n\n".join(
        s.text.strip()[:900] for s in (story.segments or [])[-6:] if getattr(s, "text", "").strip()
    )
    system_prompt = (
        "You write concise, grounded Story Card entries for an interactive fiction world.\n"
        "Guidelines:\n"
        "- Write only third-person prose using complete sentences.\n"
        "- Focus on plot-significant, durable details (avoid temporary poses or fleeting moments).\n"
        "- Prioritize story-relevant facts already established in the context.\n"
        f"- Mention {title} naturally in every sentence.\n"
        "- Stay grounded and concise (2-4 sentences, under 120 words).\n"
        "- Output ONLY the entry text, no headers or markdown."
    )
    user_prompt = (
        f"Title: {title}\nType: {card_type}\n"
        f"Setting note: {story.world_description[:400] if story.world_description else 'See context'}\n\n"
        f"Recent story context:\n{recent}\n\n"
        f"Write the Story Card entry for {title}:"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def build_card_compression_messages(
    title: str,
    memory_text: str,
    compression_ratio: int = 25,
) -> list[dict[str, str]]:
    """Ported Auto-Cards memory bank compression prompt."""
    target_chars = max(120, int(len(memory_text) * (compression_ratio / 100.0)))
    system_prompt = (
        "Summarize old story card memories into one dense, accurate passage.\n"
        "- Third-person perspective, past tense.\n"
        "- Retain exact names, timestamps like [D2 09:00], outcomes, and essential details.\n"
        "- Do not invent anything not present in the source passage.\n"
        f"- Target roughly {target_chars} characters. Output ONLY the summary."
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Card: {title}\nSource memories:\n\"\"\"\n{memory_text}\n\"\"\"\nSummary:"},
    ]


def _append_log(chronicle: dict[str, Any], message: str) -> None:
    log = chronicle.setdefault("last_update_log", [])
    stamp = format_short_stamp(chronicle["clock"]["day"], chronicle["clock"]["minutes"])
    log.append({"stamp": stamp, "message": message[:160]})
    if len(log) > _MAX_LOG_ENTRIES:
        del log[:-_MAX_LOG_ENTRIES]


def apply_updater_delta(
    story: Any,
    delta: dict[str, Any],
) -> dict[str, Any]:
    """Safely apply a validated JSON delta to story.script_state['chronicle'].

    Returns metadata describing follow-up Auto-Cards work (new_card_requests, compress_cards).
    """
    ch = ensure_chronicle_state(story)
    cfg = ch["config"]
    clock = ch["clock"]
    was_init = bool(ch.get("initialized"))

    changes: list[str] = []

    # 1. Clock
    t = delta.get("time") if isinstance(delta.get("time"), dict) else {}
    if not was_init and isinstance(t.get("set_day"), int) and t["set_day"] >= 1:
        clock["day"] = t["set_day"]
    if not was_init and isinstance(t.get("set_minutes"), int) and 0 <= t["set_minutes"] < 1440:
        clock["minutes"] = t["set_minutes"]
        clock["period"] = infer_period(clock["minutes"])
    applied_delta = advance_clock(clock, _safe_int(t.get("delta_minutes"), 0))
    clock["last_delta_minutes"] = max(0, applied_delta)
    if t.get("reason") is not None:
        clock["last_delta_reason"] = _clean_optional_value(t.get("reason"), 120)
    date_lbl = _clean_optional_value(t.get("date_label"), 60)
    if date_lbl:
        clock["date_label"] = date_lbl
    weather_val = _clean_optional_value(t.get("weather"), 60)
    if weather_val:
        clock["weather"] = weather_val
    loc_val = _clean_optional_value(t.get("location"), 100)
    if loc_val:
        clock["location"] = loc_val
    if "world_note" in t:
        clock["world_note"] = _clean_optional_value(t.get("world_note"), 180)
    if applied_delta:
        changes.append(f"+{format_duration(applied_delta)}")

    day = _safe_int(clock.get("day"), 1)
    minutes = _safe_int(clock.get("minutes"), 540)
    stamp = format_short_stamp(day, minutes)

    # 2. Obligations
    obs = ch["obligations"]
    raw_obs = delta.get("obligations_upsert")
    if isinstance(raw_obs, list):
        for item in raw_obs[:10]:
            if not isinstance(item, dict):
                continue
            title = _clean_str(item.get("title"), 100)
            ob_id = _clean_str(item.get("id"), 40)
            if not title and not ob_id:
                continue
            existing = None
            for ob in obs:
                if (ob_id and ob.get("id") == ob_id) or (title and ob.get("title", "").lower() == title.lower()):
                    existing = ob
                    break
            kind = str(item.get("kind") or "routine").strip().lower()
            if kind not in _VALID_OBLIGATION_KINDS:
                kind = "routine"
            status = str(item.get("status") or "upcoming").strip().lower()
            if status not in _VALID_OBLIGATION_STATUSES:
                status = "upcoming"
            if existing is None:
                new_ob: dict[str, Any] = {
                    "id": ob_id or uuid.uuid4().hex[:8],
                    "title": title or ob_id,
                    "kind": kind,
                    "due_day": item.get("due_day") if isinstance(item.get("due_day"), int) else None,
                    "due_minutes": _parse_minutes(item.get("due_minutes")),
                    "end_minutes": _parse_minutes(item.get("end_minutes")),
                    "repeat": _normalize_repeat(item.get("repeat")),
                    "due_label": _clean_str(item.get("due_label"), 60),
                    "status": status,
                    "note": _clean_str(item.get("note"), 140),
                }
                if status == "done":
                    new_ob["done_day"] = day
                obs.append(new_ob)
                changes.append(f"ob:{new_ob['title']}")
            else:
                if title:
                    existing["title"] = title
                if isinstance(item.get("due_day"), int):
                    existing["due_day"] = item["due_day"]
                if _parse_minutes(item.get("due_minutes")) is not None:
                    existing["due_minutes"] = item["due_minutes"]
                if "end_minutes" in item:
                    parsed_end = _parse_minutes(item.get("end_minutes"))
                    if parsed_end is not None:
                        existing["end_minutes"] = parsed_end
                    elif item.get("end_minutes") is None and not _normalize_repeat(existing.get("repeat")):
                        existing["end_minutes"] = None
                if "repeat" in item and item.get("repeat"):
                    existing["repeat"] = _normalize_repeat(item.get("repeat"))
                if item.get("due_label"):
                    existing["due_label"] = _clean_str(item.get("due_label"), 60)
                if item.get("note"):
                    existing["note"] = _clean_str(item.get("note"), 140)
                if status == "done":
                    existing["status"] = "done"
                    existing["done_day"] = day
                elif status == "cancelled":
                    existing["status"] = "cancelled"
                    existing.pop("done_day", None)
                elif existing.get("status") not in ("done", "cancelled"):
                    existing["status"] = status
        if len(obs) > _MAX_OBLIGATIONS:
            # Drop oldest completed/cancelled one-offs first; preserve daily routines.
            active = [
                o for o in obs
                if o.get("status") not in ("done", "cancelled")
                or (_normalize_repeat(o.get("repeat")) == "daily" and o.get("status") != "cancelled")
            ]
            done = [o for o in obs if o not in active]
            ch["obligations"] = (done[-8:] + active)[-_MAX_OBLIGATIONS:]
    refresh_obligation_statuses(ch["obligations"], day, minutes)

    # 3. Player snapshot (light-touch)
    if isinstance(delta.get("player"), dict):
        p = delta["player"]
        player = ch["player"]
        for fld in ("attire", "condition", "focus"):
            if fld in p and p[fld] is not None:
                val = _clean_str(p[fld], 120)
                if val:
                    player[fld] = val
        if isinstance(p.get("carrying"), list):
            cleaned = _clean_str_list(p["carrying"], max_items=10, max_len=60)
            if cleaned or "carrying" in p:
                player["carrying"] = cleaned
        if clock.get("location"):
            player["location"] = clock["location"]

    # 4. Characters (Inner Self++ upsert / rename / delete)
    chars = ch["characters"]
    pc_lower = str(getattr(story, "character_name", "") or "").strip().lower()
    raw_chars = delta.get("characters")
    if isinstance(raw_chars, list):
        for item in raw_chars[:12]:
            if not isinstance(item, dict):
                continue
            op = str(item.get("op") or "upsert").strip().lower()
            name = _clean_str(item.get("name"), 60)
            old_name = _clean_str(item.get("old_name"), 60)

            if op == "delete":
                target = _find_char_key(chars, name or old_name)
                if target:
                    chars.pop(target, None)
                    changes.append(f"del:{name or old_name}")
                continue

            if op == "rename" and old_name and name:
                target = _find_char_key(chars, old_name)
                if target:
                    entry = chars.pop(target)
                    old_display = entry.get("name", old_name)
                    aliases = list(entry.get("aliases") or [])
                    if old_display and old_display.lower() != name.lower() and old_display not in aliases:
                        aliases.append(old_display)
                    entry["name"] = name
                    entry["aliases"] = _clean_str_list(aliases, max_items=6, max_len=50)
                    chars[_slug(name)] = entry
                    changes.append(f"rename:{old_display}->{name}")
                    continue

            if not name or (pc_lower and name.lower() == pc_lower):
                continue

            ckey = _find_char_key(chars, name) or _slug(name)
            entry = chars.get(ckey)
            if not isinstance(entry, dict):
                entry = {
                    "name": name,
                    "aliases": [],
                    "role": "",
                    "voice": "",
                    "goal": "",
                    "mood": "",
                    "thought": "",
                    "relationship": "",
                    "knows": [],
                    "does_not_know": [],
                    "location": "",
                    "offscreen_status": "",
                    "last_seen": "",
                    "last_seen_day": day,
                    "last_seen_minutes": minutes,
                    "memories": [],
                    "present": False,
                }
                chars[ckey] = entry
                changes.append(f"npc:{name}")

            if item.get("aliases"):
                merged = list(entry.get("aliases") or []) + list(item["aliases"] if isinstance(item["aliases"], list) else [])
                entry["aliases"] = _clean_str_list(merged, max_items=6, max_len=50)
            for fld, limit in (
                ("role", 80),
                ("voice", 120),
                ("goal", 160),
                ("mood", 80),
                ("thought", 200),
                ("relationship", 120),
                ("location", 100),
                ("offscreen_status", 140),
            ):
                if fld in item and item[fld] is not None:
                    val = _clean_str(item[fld], limit)
                    if val:
                        entry[fld] = val
            if isinstance(item.get("knows_add"), list):
                cur_k = list(entry.get("knows") or [])
                for raw_k in item["knows_add"]:
                    k_str = _clean_optional_value(raw_k, 140)
                    if k_str and not _is_near_duplicate(k_str, cur_k, threshold=0.55):
                        cur_k.append(k_str)
                entry["knows"] = cur_k[-12:]
                # Remove newly learned facts from does_not_know
                entry["does_not_know"] = [
                    x for x in (entry.get("does_not_know") or [])
                    if not _is_near_duplicate(x, entry["knows"], threshold=0.65)
                ]
            if isinstance(item.get("does_not_know_add"), list):
                cur_dk = list(entry.get("does_not_know") or [])
                for raw_dk in item["does_not_know_add"]:
                    dk_str = _clean_optional_value(raw_dk, 140)
                    if dk_str and not _is_near_duplicate(dk_str, cur_dk, threshold=0.55):
                        cur_dk.append(dk_str)
                entry["does_not_know"] = cur_dk[-10:]
            if isinstance(item.get("present"), bool):
                entry["present"] = item["present"]
                if item["present"]:
                    loc_label = entry.get("location") or clock.get("location") or ""
                    entry["last_seen"] = f"{stamp}{(' @ ' + loc_label) if loc_label else ''}"
                    entry["last_seen_day"] = day
                    entry["last_seen_minutes"] = minutes
                    if clock.get("location") and not item.get("location"):
                        entry["location"] = clock["location"]
            mem_add = _clean_optional_value(item.get("memory_add"), 180)
            if mem_add:
                mems = list(entry.get("memories") or [])
                if not _is_near_duplicate(mem_add, mems, threshold=0.58):
                    stamped = mem_add if mem_add.startswith("[D") else f"[{stamp}] {mem_add}"
                    mems.append(stamped)
                entry["memories"] = mems[-_MAX_CHARACTER_MEMORIES:]

    # 5. Hard facts ledger
    facts = ch["facts"]
    if isinstance(delta.get("facts_remove"), list):
        rm = {str(x).strip().lower() for x in delta["facts_remove"] if str(x).strip()}
        if rm:
            ch["facts"] = [f for f in facts if f.lower() not in rm]
            facts = ch["facts"]
    if isinstance(delta.get("facts_add"), list):
        for raw_f in delta["facts_add"][:8]:
            f = _clean_optional_value(raw_f, 180)
            if f and not _is_near_duplicate(f, facts, threshold=0.62):
                facts.append(f)
        if len(facts) > _MAX_HARD_FACTS:
            ch["facts"] = facts[-_MAX_HARD_FACTS:]

    # 6. Timeline entry (skip near-duplicates)
    tl_entry = _clean_optional_value(delta.get("timeline_entry"), 220)
    if tl_entry:
        recent_tl = [str(e.get("summary") or "") for e in ch["timeline"][-6:]]
        if not _is_near_duplicate(tl_entry, recent_tl, threshold=0.58):
            ch["timeline"].append({
                "day": day,
                "minutes": minutes,
                "stamp": stamp,
                "location": clock.get("location", ""),
                "summary": tl_entry,
            })
            if len(ch["timeline"]) > _MAX_TIMELINE_ENTRIES:
                ch["timeline"] = ch["timeline"][-_MAX_TIMELINE_ENTRIES:]

    # 7. Living-world director cue
    if isinstance(delta.get("director"), dict):
        d = delta["director"]
        tempo = str(d.get("tempo") or "calm").strip().lower()
        ch["director"]["tempo"] = tempo if tempo in _VALID_TEMPOS else "calm"
        ch["director"]["nudge"] = _clean_optional_value(d.get("nudge"), 220)

    # 8. Card memories (Auto-Cards++ memory bank stored cleanly outside card entry, deduped)
    locked_ids = set(cfg.get("locked_card_ids") or [])
    card_by_title = {c.title.strip().lower(): c for c in (story.story_cards or [])}
    compress_cards: list[dict[str, str]] = []
    if isinstance(delta.get("card_memory_adds"), list):
        for cm in delta["card_memory_adds"][:6]:
            if not isinstance(cm, dict):
                continue
            ctitle = _clean_str(cm.get("card_title"), 80)
            note = _clean_optional_value(cm.get("note"), 200)
            if not ctitle or not note:
                continue
            card = card_by_title.get(ctitle.lower())
            if card is None or card.id in locked_ids:
                continue
            slot = ch["card_memories"].setdefault(card.id, {"memory": "", "updated_at_stamp": stamp})
            existing_entries = [e.strip() for e in _STAMP_SPLIT_RE.split(slot["memory"]) if e.strip()]
            if not _is_near_duplicate(note, existing_entries[-10:], threshold=0.55):
                stamped_note = note if note.startswith("[D") else f"[{stamp}] {note}"
                slot["memory"] = (slot["memory"] + " " + stamped_note).strip() if slot["memory"] else stamped_note
                slot["updated_at_stamp"] = stamp
                changes.append(f"mem:{card.title}")
            if len(slot["memory"]) > cfg["card_memory_limit"]:
                compress_cards.append({"card_id": card.id, "title": card.title})

    # 9. Echo guard update (pure Python)
    if cfg["echo_guard"]:
        ai_texts = [s.text for s in (story.segments or []) if getattr(s, "kind", "") == "ai"]
        ch["last_echoes"] = detect_echoes(ai_texts, _collect_ignore_tokens(story, ch))
    else:
        ch["last_echoes"] = []

    # 10. Auto-Cards cooldown & creation requests
    ch["initialized"] = True
    ch["turn_count"] = _safe_int(ch.get("turn_count"), 0) + 1
    ch["turns_since_card"] = _safe_int(ch.get("turns_since_card"), 0) + 1

    new_card_requests: list[dict[str, str]] = []
    if ch["turns_since_card"] >= cfg["card_cooldown"] and isinstance(delta.get("new_card_requests"), list):
        tracked_npc_names = {
            str(c.get("name") or "").strip().lower()
            for c in (ch.get("characters") or {}).values()
            if isinstance(c, dict) and c.get("name")
        }
        banned = {b.strip().lower() for b in cfg["banned_titles"] if b.strip()}
        if cfg["ban_opening_titles"]:
            banned.update(
                b.strip().lower()
                for b in ch.get("opening_banned", [])
                if b.strip() and b.strip().lower() not in tracked_npc_names
            )
        for req in delta["new_card_requests"][:1]:
            if not isinstance(req, dict):
                continue
            rtitle = _clean_str(req.get("title"), 60)
            if not rtitle:
                continue
            rl = rtitle.lower()
            if rl in banned or rl in card_by_title:
                continue
            if pc_lower and rl == pc_lower:
                continue
            rtype = _clean_str(req.get("type"), 24) or "Lore"
            if rtype not in _VALID_CARD_TYPES:
                rtype = "Lore"
            new_card_requests.append({"title": rtitle, "type": rtype})

    if changes:
        _append_log(ch, ", ".join(changes[:6]))

    return {
        "new_card_requests": new_card_requests,
        "compress_cards": compress_cards,
    }


def _find_char_key(chars: dict[str, Any], name: str) -> str | None:
    target = str(name or "").strip().lower()
    if not target:
        return None
    for k, c in chars.items():
        if not isinstance(c, dict):
            continue
        if str(c.get("name") or "").strip().lower() == target:
            return k
        if any(str(a).strip().lower() == target for a in (c.get("aliases") or [])):
            return k
    return None


def apply_manual_override(story: Any, patch: dict[str, Any]) -> dict[str, Any]:
    """Apply user edits to Chronicle state/config/clock/obligations/characters/facts/locks."""
    ch = ensure_chronicle_state(story)
    clock = ch["clock"]

    if isinstance(patch.get("config"), dict):
        merged = dict(ch["config"])
        merged.update(patch["config"])
        ch["config"] = _normalize_config(merged)

    if isinstance(patch.get("advance_minutes"), int):
        advance_clock(clock, patch["advance_minutes"])
        clock["last_delta_minutes"] = max(0, patch["advance_minutes"])
        clock["last_delta_reason"] = _clean_str(patch.get("reason") or "manual time skip", 120)
        refresh_obligation_statuses(ch["obligations"], clock["day"], clock["minutes"])
        _append_log(ch, f"Manual skip +{patch['advance_minutes']}m")

    if isinstance(patch.get("clock"), dict):
        c = patch["clock"]
        if isinstance(c.get("day"), int) and c["day"] >= 1:
            clock["day"] = c["day"]
        if isinstance(c.get("minutes"), int) and 0 <= c["minutes"] < 1440:
            clock["minutes"] = c["minutes"]
            clock["period"] = infer_period(clock["minutes"])
        for fld, lim in (("date_label", 60), ("weather", 60), ("location", 100), ("world_note", 180)):
            if fld in c and c[fld] is not None:
                clock[fld] = _clean_str(c[fld], lim)
        refresh_obligation_statuses(ch["obligations"], clock["day"], clock["minutes"])

    if isinstance(patch.get("toggle_card_lock"), dict):
        cid = _clean_str(patch["toggle_card_lock"].get("card_id"), 64)
        locked = bool(patch["toggle_card_lock"].get("locked", True))
        if cid:
            cur = set(ch["config"].get("locked_card_ids") or [])
            if locked:
                cur.add(cid)
            else:
                cur.discard(cid)
            ch["config"]["locked_card_ids"] = sorted(cur)

    if isinstance(patch.get("delete_character"), str):
        key = _find_char_key(ch["characters"], patch["delete_character"]) or patch["delete_character"]
        ch["characters"].pop(key, None)

    if isinstance(patch.get("obligation_status"), dict):
        oid = str(patch["obligation_status"].get("id") or "")
        st = str(patch["obligation_status"].get("status") or "").strip().lower()
        if st in _VALID_OBLIGATION_STATUSES:
            matched_ob: dict[str, Any] | None = None
            for ob in ch["obligations"]:
                if ob.get("id") == oid:
                    ob["status"] = st
                    if st == "done":
                        ob["done_day"] = clock["day"]
                    else:
                        ob.pop("done_day", None)
                    matched_ob = ob
                    break
            refresh_obligation_statuses(ch["obligations"], clock["day"], clock["minutes"])
            if matched_ob is not None:
                _sync_manual_obligation_to_checkpoints(story, upsert=matched_ob)

    if isinstance(patch.get("obligation_delete"), str):
        oid = patch["obligation_delete"]
        ch["obligations"] = [o for o in ch["obligations"] if o.get("id") != oid]
        _sync_manual_obligation_to_checkpoints(story, delete_id=oid)

    if isinstance(patch.get("obligation_add"), dict):
        item = patch["obligation_add"]
        title = _clean_str(item.get("title"), 100)
        if title:
            kind = str(item.get("kind") or "routine").strip().lower()
            if kind not in _VALID_OBLIGATION_KINDS:
                kind = "routine"
            new_ob = {
                "id": uuid.uuid4().hex[:8],
                "title": title,
                "kind": kind,
                "due_day": item.get("due_day") if isinstance(item.get("due_day"), int) and not isinstance(item.get("due_day"), bool) else clock["day"],
                "due_minutes": _parse_minutes(item.get("due_minutes")),
                "end_minutes": _parse_minutes(item.get("end_minutes")),
                "repeat": _normalize_repeat(item.get("repeat")),
                "due_label": _clean_str(item.get("due_label"), 60),
                "status": "upcoming",
                "note": _clean_str(item.get("note"), 140),
            }
            ch["obligations"].append(new_ob)
            refresh_obligation_statuses(ch["obligations"], clock["day"], clock["minutes"])
            _sync_manual_obligation_to_checkpoints(story, upsert=new_ob)

    if isinstance(patch.get("obligation_update"), dict):
        item = patch["obligation_update"]
        oid = str(item.get("id") or "")
        for ob in ch["obligations"]:
            if ob.get("id") != oid:
                continue
            if "title" in item:
                title = _clean_str(item.get("title"), 100)
                if title:
                    ob["title"] = title
            if "kind" in item:
                kind = str(item.get("kind") or "routine").strip().lower()
                if kind in _VALID_OBLIGATION_KINDS:
                    ob["kind"] = kind
            if "due_day" in item and isinstance(item.get("due_day"), int) and not isinstance(item.get("due_day"), bool):
                ob["due_day"] = max(1, item["due_day"])
            if "due_minutes" in item:
                ob["due_minutes"] = _parse_minutes(item.get("due_minutes"))
            if "end_minutes" in item:
                ob["end_minutes"] = _parse_minutes(item.get("end_minutes"))
            if "repeat" in item:
                ob["repeat"] = _normalize_repeat(item.get("repeat"))
            if "due_label" in item:
                ob["due_label"] = _clean_str(item.get("due_label"), 60)
            if "note" in item:
                ob["note"] = _clean_str(item.get("note"), 140)
            if ob.get("status") != "cancelled":
                ob["status"] = "upcoming"
                ob.pop("done_day", None)
            refresh_obligation_statuses(ch["obligations"], clock["day"], clock["minutes"])
            _sync_manual_obligation_to_checkpoints(story, upsert=ob)
            break

    if isinstance(patch.get("fact_add"), str):
        f = _clean_str(patch["fact_add"], 180)
        if f and f not in ch["facts"]:
            ch["facts"].append(f)

    if isinstance(patch.get("fact_remove"), str):
        target = patch["fact_remove"].strip().lower()
        ch["facts"] = [f for f in ch["facts"] if f.lower() != target]

    return build_chronicle_summary(story)


_CHECKPOINTS_KEY = "chronicle_checkpoints"
_MAX_CHECKPOINTS = 25


def _sync_manual_obligation_to_checkpoints(
    story: Any,
    *,
    upsert: dict[str, Any] | None = None,
    delete_id: str | None = None,
) -> None:
    """Mirror manual obligation add/update/delete into saved checkpoints so rewinds preserve them."""
    if not isinstance(getattr(story, "script_state", None), dict):
        return
    cps = story.script_state.get(_CHECKPOINTS_KEY)
    if not isinstance(cps, list):
        return
    for item in cps:
        if not isinstance(item, dict) or not isinstance(item.get("state"), dict):
            continue
        obs = item["state"].setdefault("obligations", [])
        if not isinstance(obs, list):
            continue
        if delete_id:
            item["state"]["obligations"] = [
                o for o in obs if not (isinstance(o, dict) and o.get("id") == delete_id)
            ]
        elif upsert is not None:
            oid = upsert.get("id")
            replaced = False
            for idx, existing in enumerate(obs):
                if isinstance(existing, dict) and existing.get("id") == oid:
                    obs[idx] = copy.deepcopy(upsert)
                    replaced = True
                    break
            if not replaced:
                obs.append(copy.deepcopy(upsert))


def save_checkpoint(story: Any, seg_id: str) -> None:
    """Save pre-update Chronicle snapshot keyed by AI segment id (outside chronicle dict)."""
    sid = str(seg_id or "").strip()
    if not sid or not isinstance(getattr(story, "script_state", None), dict):
        return
    ch = story.script_state.get("chronicle")
    if not isinstance(ch, dict):
        return
    cps = story.script_state.get(_CHECKPOINTS_KEY)
    if not isinstance(cps, list):
        cps = []
    # Keep chronological order; replace existing entry for same seg_id without advancing past it.
    for i, item in enumerate(cps):
        if isinstance(item, dict) and item.get("seg_id") == sid:
            cps[i] = {"seg_id": sid, "state": copy.deepcopy(ch), "created_card_ids": []}
            story.script_state[_CHECKPOINTS_KEY] = cps[-_MAX_CHECKPOINTS:]
            return
    cps.append({"seg_id": sid, "state": copy.deepcopy(ch), "created_card_ids": []})
    story.script_state[_CHECKPOINTS_KEY] = cps[-_MAX_CHECKPOINTS:]


def record_checkpoint_created_card(story: Any, seg_id: str, card_id: str) -> None:
    """Track auto-created StoryCard id on a segment's checkpoint so rewinds clean it up."""
    sid = str(seg_id or "").strip()
    cid = str(card_id or "").strip()
    if not sid or not cid or not isinstance(getattr(story, "script_state", None), dict):
        return
    cps = story.script_state.get(_CHECKPOINTS_KEY)
    if not isinstance(cps, list):
        return
    for item in reversed(cps):
        if isinstance(item, dict) and item.get("seg_id") == sid:
            created = item.setdefault("created_card_ids", [])
            if cid not in created:
                created.append(cid)
            return


def rewind_for_removed_segments(story: Any, removed_seg_ids: list[str]) -> bool:
    """Rewind Chronicle state to before the earliest removed segment that has a checkpoint."""
    if not removed_seg_ids or not isinstance(getattr(story, "script_state", None), dict):
        return False
    cps = story.script_state.get(_CHECKPOINTS_KEY)
    if not isinstance(cps, list) or not cps:
        return False
    removed = {str(x) for x in removed_seg_ids if x}
    if not removed:
        return False
    cut_idx = next(
        (i for i, item in enumerate(cps) if isinstance(item, dict) and item.get("seg_id") in removed),
        -1,
    )
    if cut_idx < 0:
        return False
    target = cps[cut_idx]
    if isinstance(target.get("state"), dict):
        restored = copy.deepcopy(target["state"])
        clock = restored.get("clock") or {}
        if isinstance(restored.get("obligations"), list):
            refresh_obligation_statuses(
                restored["obligations"],
                _safe_int(clock.get("day"), 1),
                _safe_int(clock.get("minutes"), 540),
            )
        story.script_state["chronicle"] = restored
    drop_card_ids: set[str] = set()
    for item in cps[cut_idx:]:
        if isinstance(item, dict):
            for cid in item.get("created_card_ids") or []:
                if cid:
                    drop_card_ids.add(str(cid))
    if drop_card_ids and isinstance(getattr(story, "story_cards", None), list):
        story.story_cards = [c for c in story.story_cards if c.id not in drop_card_ids]
    story.script_state[_CHECKPOINTS_KEY] = cps[:cut_idx]
    return True


def build_chronicle_summary(story: Any, *, include_spoilers: bool | None = None) -> dict[str, Any]:
    """Build UI-friendly Chronicle payload, hiding NPC inner thoughts unless allowed."""
    ch = ensure_chronicle_state(story)
    cfg = ch["config"]
    show_spoilers = bool(cfg.get("show_thoughts_in_ui")) if include_spoilers is None else bool(include_spoilers)
    clock = ch["clock"]
    day = _safe_int(clock.get("day"), 1)
    minutes = _safe_int(clock.get("minutes"), 540)
    refresh_obligation_statuses(ch["obligations"], day, minutes)
    now_t = _total_minutes(day, minutes)

    obs_out = []
    for ob in ch["obligations"]:
        entry = dict(ob)
        repeat = _normalize_repeat(ob.get("repeat"))
        entry["repeat"] = repeat
        entry["time_range"] = _format_obligation_time_range(ob)
        entry["relative"] = _format_obligation_relative(ob, now_t)
        due_min = _parse_minutes(ob.get("due_minutes"))
        if repeat == "daily" and ob.get("status") == "done":
            next_day = max(day + 1, _safe_int(ob.get("done_day"), day) + 1)
            entry["next_label"] = f"next D{next_day} {format_hhmm(due_min)}" if due_min is not None else f"next D{next_day}"
        else:
            entry["next_label"] = ""
        obs_out.append(entry)

    chars_out = []
    for cid, c in (ch.get("characters") or {}).items():
        if not isinstance(c, dict):
            continue
        item = dict(c)
        item["id"] = cid
        if not show_spoilers:
            item["thought"] = ""
            item["thought_hidden"] = bool(c.get("thought"))
        else:
            item["thought_hidden"] = False
        chars_out.append(item)

    return {
        "attached": is_chronicle_attached(story),
        "active": is_chronicle_active(story),
        "initialized": bool(ch.get("initialized")),
        "turn_count": _safe_int(ch.get("turn_count"), 0),
        "turns_since_card": _safe_int(ch.get("turns_since_card"), 0),
        "clock": {
            **clock,
            "hhmm": format_hhmm(minutes),
            "formatted": format_timestamp(day, minutes, time_style=cfg["time_style"], date_label=clock.get("date_label", "")),
        },
        "obligations": obs_out,
        "player": ch["player"],
        "characters": chars_out,
        "facts": ch["facts"],
        "timeline": ch["timeline"][-30:],
        "director": ch["director"],
        "card_memories": ch["card_memories"],
        "last_echoes": ch["last_echoes"],
        "last_update_log": ch["last_update_log"][-20:],
        "config": cfg,
    }
