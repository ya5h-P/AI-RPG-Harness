# Chronicle Engine (`chronicle.py`)

**Chronicle (`⏳🎭🎴`)** is the built-in, pure-Python storytelling engine for AI RPG Harness. It replaces overlapping JavaScript community scripts with a single native backend that runs asynchronously after each AI turn and injects cache-friendly world state back into the prompt.

| Property | Value |
| :--- | :--- |
| Script ID | `native-chronicle` |
| Display Name | `Chronicle (⏳🎭🎴)` |
| Version | `1.0` |
| Module | [chronicle.py](chronicle.py) |
| Server integration | [server.py](server.py) |
| Core / prompt integration | [harness.py](harness.py) |
| Tests | [test_chronicle.py](test_chronicle.py) |
| Storage | `story.script_state["chronicle"]` and `story.script_state["chronicle_checkpoints"]` inside `data/ai_dungeon.db` |
| External dependencies | None (Python stdlib only) |

---

## Core Capabilities

1. **Living Clock & Obligations:** Tracks in-world day, clock time (`HH:MM`), time-of-day period, weather, location, elapsed deltas, and deadlines/routines (`upcoming` → `due_now` → `late` → `missed`).
2. **Inner Self++ NPC Brains:** Tracks named NPCs with voice, goal, mood, private thought (spoiler-gated in UI), relationship, `knows` vs `does_not_know` anti-omniscience lists, present/offscreen status, aliases, and timestamped memories.
3. **Auto-Cards++ Lore Memory:** Scans recent turns for recurring entities, enforces cooldowns and banned/opening-title filters, generates grounded Story Card entries on demand, stores timestamped card memories outside `card.entry`, and compresses old memories past a configurable character limit.
4. **Hard Facts Ledger & Timeline:** Keeps settled truths and notable milestone events in a prefix-stable block to maximize LLM KV-cache hits.
5. **Living-World Director & Echo Guard:** Tracks scene tempo and optional one-sentence nudges, plus a pure-Python repetition detector that whispers soft style notes when recent AI turns overuse crutch phrases.
6. **Checkpoints & Rewind:** Saves pre-update snapshots per AI segment so `erase`, `erase_to_here`, retry replacement, and manual re-runs rewind Chronicle state and drop auto-created Story Cards from removed turns.

---

## Mutual Exclusions & Activation

Chronicle is registered as the first item in `list_scripts()` via `native_script_descriptor()` (`native: true`).

- **Attached:** `story.attached_scripts` contains `{"script_id": "native-chronicle", "enabled": true}`.
- **Active:** Attached **and** `config.paused` is `false`.
- **Mutual exclusions (`SCRIPT_MUTUAL_EXCLUSIONS`):** When `native-chronicle` is enabled, conflicting JS scripts are automatically disabled:
  - `community-inner-self`
  - `community-inner-self-ac`
  - `community-auto-cards`
  - `community-lola-ac`
  - `community-mms-v5`
- Non-overlapping scripts (such as `community-living-characters`, `community-sce`, and `community-toolbox`) remain allowed alongside Chronicle.

---

## Architecture & Turn Lifecycle

```mermaid
sequenceDiagram
    participant Client as Web UI
    participant Server as server.py
    participant Engine as chronicle.py
    participant LLM as Active LLM

    Client->>Server: Send turn / Continue / Retry
    Server->>Engine: build_prompt_blocks(story, triggered_card_ids)
    Engine-->>Server: static_prefix + volatile_tail
    Server->>LLM: Stream story response (SSE)
    LLM-->>Server: Completed AI segment
    Server-->>Client: done (chronicle_updating: true)
    Server->>Engine: Spawn daemon thread (epoch = N)
    Engine->>LLM: One-shot JSON updater call
    LLM-->>Engine: Structured JSON delta
    Note over Server,Engine: If epoch changed (undo/redo/erase/edit/delete), discard delta
    Server->>Engine: save_checkpoint(story, target_seg_id)
    Server->>Engine: apply_updater_delta(story, delta)
    opt Auto-Cards cooldown ready & entity requested
        Engine->>LLM: One-shot card entry generation
        Server->>Engine: Append StoryCard + record_checkpoint_created_card()
    end
    opt Card memory > card_memory_limit
        Engine->>LLM: One-shot memory compression
        Server->>Engine: Replace unlocked card memory with summary
    end
    Server-->>Client: GET /api/stories/<id>/chronicle (poll / wait=1)
```

### One-Shot Background LLM Calls

| Step | Function | `max_tokens` | `temperature` | `timeout` |
| :--- | :--- | :---: | :---: | :---: |
| State updater | `build_updater_messages()` | `1100` | `0.2` | `90s` |
| Card entry generator | `build_card_generation_messages()` | `220` | `0.45` | `60s` |
| Card memory compressor | `build_card_compression_messages()` | `300` | `0.2` | `60s` |

All calls route through `_call_llm_messages_oneshot()` using the active LLM endpoint. `parse_json_object()` strips Markdown code fences and falls back to locating the outermost `{...}` object if needed. Invalid JSON records `"Chronicle updater returned invalid JSON"` in `_chronicle_last_error[story_id]`.

---

## Prompt Injection & KV-Cache Strategy

`build_prompt_blocks(story, triggered_card_ids=...)` splits injected context into two parts for `build_context_plan()` in [harness.py](harness.py):

1. **`static_prefix`** (slow-changing; appended to system prompt; Context Viewer key `chronicle_static`, label `Chronicle (Facts & Timeline)`):
   - `## Established Facts` — last `40` hard facts
   - `## Timeline` — last `16` timeline entries formatted as `[D{day} HH:MM @ {location}] {summary}`
2. **`volatile_tail`** (per-turn; appended to tail context; Context Viewer key `chronicle_state`, label `Chronicle (Clock, NPCs & Cues)`):
   - `## Chronicle Scene` — timestamp, elapsed delta (when `> 0`), location, weather, optional `World state:` note (emitted once `initialized` or `turn_count > 0`)
   - `## Active Obligations & Routines` — up to `10` active obligations (`due_now`, `late`, `missed`, or `upcoming` within `36h`), annotated with relative delta (`in 2h 30m`, `now`, `45m late`)
   - `## Protagonist Snapshot` — `Wearing`, `State`, `Carrying` (up to `8`), `Focus`; **omitted completely when all fields are empty**
   - `## Active Characters` — full dossiers for up to `6` present NPCs (role, voice, goal, mood, private thought, relationship, `knows`, `does_not_know`, recent memories)
   - `## Elsewhere / Offscreen` — compact dossiers for up to `8` offscreen NPCs
   - `## Card Memories` — last `6` timestamped entries for each triggered Story Card (plus any Story Card whose title matches `clock.location`)
   - `[Living-World Cue: ...]` — emitted only when `director.nudge` is non-empty
   - `[Style note: vary phrasing if natural; recent turns repeated: ...]` — emitted only when `echo_guard` is enabled and `last_echoes` is non-empty

---

## Subsystems in Detail

### 1. Living Clock & Time Periods

- Default unset clock: `Day 1`, `540` minutes (`09:00`, `Morning`).
- On Turn 1 (`initialized=false`), the updater must infer `set_day` and `set_minutes` from scene cues (evening/night scenes map to `1200–1380`, morning to `420–570`, afternoon to `780–960`). Once initialized, `set_day`/`set_minutes` are ignored and time progresses via `delta_minutes`.
- `advance_clock()` clamps deltas to `[-1440, 525600]` minutes and floors total elapsed time at `0` (`Day 1 00:00`).
- **Period boundaries (`infer_period`):**

| Minutes since midnight | Clock range | Period |
| :--- | :--- | :--- |
| `0–299` | `00:00–04:59` | `Late Night` |
| `300–419` | `05:00–06:59` | `Dawn` |
| `420–689` | `07:00–11:29` | `Morning` |
| `690–809` | `11:30–13:29` | `Midday` |
| `810–1019` | `13:30–16:59` | `Afternoon` |
| `1020–1139` | `17:00–18:59` | `Dusk` |
| `1140–1289` | `19:00–21:29` | `Evening` |
| `1290–1439` | `21:30–23:59` | `Night` |

- `time_style`:
  - `auto` / `clock` → `Day 2 · 07:30 (Morning)` (or `{date_label} · 07:30 (Morning)`)
  - `period` → `Day 2 · Morning`
- `format_relative_delta(due - now)`: `abs(diff) <= 5` → `"now"`, positive → `"in <duration>"`, negative → `"<duration> late"`.
- `format_duration(minutes)`: positive spans formatted as `Xm`, `Xh Ym`, or `Xd Yh` (never collapses small deltas to `"now"`).

### 2. Obligations & Routines

- Valid `kind`: `routine`, `appointment`, `duty`, `deadline`, `promise`.
- Valid `status`: `upcoming`, `due_now`, `late`, `missed`, `done`, `cancelled`.
- `refresh_obligation_statuses()` automatically recomputes non-terminal statuses whenever `due_day` and `due_minutes` are integers:
  - `due - now > 10m` → `upcoming`
  - `-10m <= due - now <= 10m` → `due_now`
  - `-180m <= due - now < -10m` → `late`
  - `due - now < -180m` → `missed`
- Terminal statuses (`done`, `cancelled`) are preserved across automatic updates.
- Storage cap: `30` obligations (when trimming, retains the latest `8` done/cancelled entries first, then active ones).

### 3. Inner Self++ NPC Brains

- Supports `op`: `upsert`, `rename` (moves old name into `aliases` and re-keys by `_slug(new_name)`), and `delete`.
- Protagonist name (`story.character_name`) is skipped from NPC tracking.
- Existing entries are resolved by exact slug, exact display name, or alias (`_find_char_key()`).
- **Anti-omniscience pruning:** When new items are added to `knows`, matching items in `does_not_know` are automatically removed (`_is_near_duplicate(..., threshold=0.65)`).
- **Presence detection (`detect_present_characters`):** Scans the last `4` segments using word-boundary regex matching (`_match_word`) against NPC name and aliases. Matches are placed in `Active Characters`; others appear in `Elsewhere / Offscreen`.
- **Spoiler hiding:** `build_chronicle_summary()` clears `thought` and sets `thought_hidden: true` unless `config.show_thoughts_in_ui` is `true` or `?spoilers=1` is passed.
- Per-character caps: `6` aliases, `12` `knows`, `10` `does_not_know`, `14` timestamped `memories`.

### 4. Auto-Cards++ (Detection, Generation, Memories & Locks)

- **Candidate scanner (`scan_card_candidates`):**
  - Runs only once `len(segments) > min_lookback` and `turns_since_card + 1 >= card_cooldown`.
  - Scans the last `6` segments (skipping `do`/`say`/`story` unless `detect_from_inputs=true`) for capitalized title-case phrases (`_TITLE_WORD_RE`).
  - Optionally ignores ALL-CAPS words (`ignore_all_caps=true`).
  - Captures capitalized phrases from `segments[0]` (`opening`) into `opening_banned` (up to `80`) when `ban_opening_titles=true`.
  - Filters out `DEFAULT_BANNED_TITLES`, custom `banned_titles`, `opening_banned`, protagonist name parts, and existing Story Card titles/keys.
  - Always promotes tracked NPCs that still lack a Story Card (even if they debuted in the opening).
  - Returns up to `max_candidates + 2` (`7`) candidates.
- **Card creation:** At most `1` card request per updater pass, only when `turns_since_card >= card_cooldown`. Valid `type` values: `Character`, `Location`, `Faction`, `Item`, `Lore`, `Concept`, `Custom`, `class`. Creating a card resets `turns_since_card` to `0` and logs `card:+{title}`.
- **Card memories:** Stored in `chronicle["card_memories"][card_id] = {"memory": "...", "updated_at_stamp": "D1 09:00"}`—never mutating `StoryCard.entry`. Appends only non-duplicate timestamped notes (`[D1 09:00] ...`).
- **Compression:** When `len(slot["memory"]) > card_memory_limit`, schedules a compression call targeting `max(120, int(len(memory) * card_compression_ratio / 100))` characters.
- **Card locks (`locked_card_ids`):** Locked cards reject both automatic memory appends and compression overwrites.

### 5. Echo Guard

- Pure-Python repetition detector (`detect_echoes`) examining the last `5` AI turns (requires at least `3`).
- Extracts 3- and 4-word n-grams containing at least `2` non-stopword tokens of length `>= 3`, ignoring protagonist name, NPC names/aliases, Story Card titles/keys, and current clock location (`_collect_ignore_tokens`).
- Flags phrases appearing in `>= 3` distinct turns, or `>= 2` turns with `>= 4` total occurrences.
- Suppresses substrings of longer selected phrases and caps output at `4` echoes.

### 6. Deduplication & Placeholder Filtering

- `_clean_optional_value()` strips placeholder strings: `unknown`, `n/a`, `na`, `none`, `unspecified`, `null`, `tbd`.
- `_is_near_duplicate()` strips `[D# HH:MM]` prefixes, checks exact/substring containment (length `>= 16`), then checks stopword-filtered content token overlap:
  - Duplicate if `smaller >= 3` and `overlap / smaller >= 0.75`, **or** Jaccard `overlap / union >= threshold`.
  - Default threshold `0.58` (memories & timeline), `0.55` (`knows`/`does_not_know`/card memories), `0.62` (hard facts), `0.65` (pruning `does_not_know` against `knows`).

---

## Checkpoints, Rewind & Epoch Concurrency

### Per-Segment Checkpoints

Stored under `story.script_state["chronicle_checkpoints"]` (outside `script_state["chronicle"]` so snapshots never nest recursively), capped at `25` entries:

```json
[
  {
    "seg_id": "a1b2c3",
    "state": { "...deep copy of pre-update chronicle dict..." },
    "created_card_ids": ["f4e5d6"]
  }
]
```

- `save_checkpoint(story, target_seg_id)` runs right before `apply_updater_delta()` (replacing in place if `seg_id` already exists).
- `record_checkpoint_created_card(story, target_seg_id, new_card_id)` attaches auto-created Story Card IDs to that segment's checkpoint.
- `rewind_for_removed_segments(story, removed_seg_ids)` restores `story.script_state["chronicle"]` to the snapshot before the earliest removed checkpointed segment, deletes all `created_card_ids` from that checkpoint onward from `story.story_cards`, and truncates `chronicle_checkpoints` at that index.
- Triggered automatically by:
  - `erase_last_segment()` ([harness.py](harness.py))
  - `erase_to_here()` ([harness.py](harness.py))
  - Retry segment replacement ([server.py](server.py))
  - Manual `POST /api/stories/<id>/chronicle/update` (rewinds `last_ai_seg.id` before re-running)

### Epoch Cancellation & 409 Guards

[server.py](server.py) coordinates background updates with `_chronicle_lock`, `_chronicle_cond`, `_chronicle_epochs`, `_chronicle_inflight`, and `_chronicle_last_error`:

- Every mutating edit (segment edit, undo, redo, erase, erase-to-here, retry variant cycle, story delete, retry replacement) calls `_bump_chronicle_epoch(story_id)`.
- Before writing delta, card creation, or memory compression, the background thread checks `_chronicle_epochs.get(story_id) == epoch` and silently discards stale work if the epoch advanced.
- `POST /api/stories/<id>/chronicle/update` returns `409 Conflict` if story generation or a Chronicle update is already in flight.

---

## State Schema (`story.script_state["chronicle"]`)

```json
{
  "version": 1,
  "initialized": false,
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
    "world_note": ""
  },
  "obligations": [],
  "player": {
    "location": "",
    "condition": "",
    "attire": "",
    "carrying": [],
    "focus": ""
  },
  "characters": {},
  "facts": [],
  "timeline": [],
  "director": {
    "tempo": "calm",
    "nudge": ""
  },
  "card_memories": {},
  "opening_banned": [],
  "last_update_log": [],
  "config": { ... }
}
```

### Configuration (`DEFAULT_CONFIG` & `_normalize_config`)

| Key | Type | Default | Clamped / Allowed Values |
| :--- | :--- | :--- | :--- |
| `paused` | `bool` | `false` | `true` / `false` |
| `card_cooldown` | `int` | `10` | `1–200` turns |
| `card_memory_limit` | `int` | `3200` | `400–12000` chars |
| `card_compression_ratio` | `int` | `25` | `10–75` percent |
| `detect_from_inputs` | `bool` | `false` | `true` / `false` |
| `ban_opening_titles` | `bool` | `true` | `true` / `false` |
| `ignore_all_caps` | `bool` | `true` | `true` / `false` |
| `min_lookback` | `int` | `2` | `0–20` segments |
| `echo_guard` | `bool` | `true` | `true` / `false` |
| `show_thoughts_in_ui` | `bool` | `false` | `true` / `false` |
| `time_style` | `str` | `"auto"` | `"auto"`, `"clock"`, `"period"` |
| `banned_titles` | `list[str]` | `DEFAULT_BANNED_TITLES` | up to `300` items, `60` chars each |
| `locked_card_ids` | `list[str]` | `[]` | up to `500` items, `64` chars each |

---

## Updater JSON Delta Schema

Expected response shape from the one-shot updater LLM (`build_updater_messages()`):

```json
{
  "time": {
    "delta_minutes": 3,
    "reason": "brief conversation",
    "set_day": null,
    "set_minutes": null,
    "date_label": "",
    "weather": "",
    "location": "",
    "world_note": ""
  },
  "obligations_upsert": [
    {
      "id": "",
      "title": "",
      "kind": "routine|appointment|duty|deadline|promise",
      "due_day": 1,
      "due_minutes": 540,
      "due_label": "",
      "status": "upcoming|due_now|late|missed|done|cancelled",
      "note": ""
    }
  ],
  "player": {
    "attire": "",
    "condition": "",
    "carrying": [],
    "focus": ""
  },
  "characters": [
    {
      "op": "upsert|rename|delete",
      "old_name": "",
      "name": "",
      "aliases": [],
      "role": "",
      "voice": "",
      "goal": "",
      "mood": "",
      "thought": "",
      "relationship": "",
      "knows_add": [],
      "does_not_know_add": [],
      "present": true,
      "location": "",
      "offscreen_status": "",
      "memory_add": ""
    }
  ],
  "facts_add": [],
  "facts_remove": [],
  "card_memory_adds": [{ "card_title": "", "note": "" }],
  "new_card_requests": [{ "title": "", "type": "Character|Location|Faction|Item|Lore" }],
  "timeline_entry": "",
  "director": { "tempo": "calm|rising|tense|climax|aftermath|stalling", "nudge": "" }
}
```

---

## HTTP API Reference

### `GET /api/stories/<id>/chronicle`

Returns the UI summary payload plus live background status.

- **Query parameters:**
  - `wait=1` (`true`/`yes`) — wait up to `30.0s` for any in-flight update to finish before responding.
  - `spoilers=1` / `0` — override `config.show_thoughts_in_ui` for this response.
- **Response (`200`):**
  ```json
  {
    "chronicle": { "attached": true, "active": true, "clock": {}, "obligations": [], "characters": [], "...": "..." },
    "updating": false,
    "last_error": ""
  }
  ```

### `POST /api/stories/<id>/chronicle/update`

Rewinds the latest AI segment's checkpoint (if present) and schedules an immediate background Chronicle updater run.

- **Responses:**
  - `202` — `{ "updating": true }`
  - `400` — Chronicle inactive or no AI narrative segment exists yet
  - `404` — Story not found
  - `409` — Story generation or Chronicle update already in progress

### `PATCH /api/stories/<id>/chronicle`

Applies synchronous manual overrides via `apply_manual_override()` and persists the story.

- **Supported body fields (any combination):**
  - `config`: partial dict merged into `config` and normalized
  - `advance_minutes` (`int`) + optional `reason` (`str`): manual time skip
  - `clock`: partial dict (`day`, `minutes`, `date_label`, `weather`, `location`, `world_note`)
  - `toggle_card_lock`: `{ "card_id": "...", "locked": true }`
  - `delete_character`: name or character key string
  - `obligation_status`: `{ "id": "...", "status": "..." }`
  - `obligation_delete`: obligation ID string
  - `obligation_add`: `{ "title": "...", "kind": "...", "due_day": 1, "due_minutes": 540, "due_label": "...", "note": "..." }`
  - `fact_add`: string
  - `fact_remove`: string
- **Response (`200`):** `{ "chronicle": summary, "updating": bool, "story": story.to_client_dict() }`

Story SSE `done` events and `GET /api/stories/<id>` also expose `"chronicle_updating": bool` so the frontend knows when to poll.

---

## Web UI

- **Play utility toolbar (`#play-toolbar`):** Displays the **Chronicle** pill (`#btn-chronicle`) whenever `native-chronicle` is attached.
- **Pill states:** Pulse animation when `.updating`; alert indicator when `.has-alert` (due/late/missed obligations or error).
- **Right-hand Chronicle drawer (`#drawer-chronicle`):**
  - Header **↻ Update** trigger (`POST .../update`) and close button.
  - Status bar for in-progress updates and `last_error` messages.
  - Four tabs:
    - **Clock** — live timestamp, manual day/time/location/weather edits, time-skip buttons, obligations list (add/complete/cancel/delete).
    - **NPCs** — present/offscreen badges, voice, goal, relationship, `knows` / `does_not_know`, recent memories, spoiler-gated private thoughts, delete button.
    - **World** — established facts (add/remove), timeline entries, soft echo hints.
    - **Cards** — turn/cooldown counter, config toggles (`paused`, `echo_guard`, `show_thoughts_in_ui`, `card_cooldown`, `time_style`), per-card Auto-Cards lock toggles, recent update log.

---

## Limits & Constants

| Constant | Value |
| :--- | :---: |
| `_MAX_CHARACTER_MEMORIES` | `14` |
| `_MAX_TIMELINE_ENTRIES` | `60` (`30` returned in summary, `16` in `static_prefix`) |
| `_MAX_HARD_FACTS` | `40` |
| `_MAX_OBLIGATIONS` | `30` (`10` emitted in `volatile_tail`) |
| `_MAX_LOG_ENTRIES` | `30` (`20` returned in summary) |
| `_MAX_PRESENT_CHARACTERS_IN_PROMPT` | `6` |
| `_MAX_OFFSCREEN_CHARACTERS_IN_PROMPT` | `8` |
| `_MAX_CHECKPOINTS` | `25` |

---

## Test Coverage

Run only Chronicle tests:

```bash
python3 -m unittest -v test_chronicle.py
```

Test cases in [test_chronicle.py](test_chronicle.py):
- `TestChronicleCore`
  - `test_clock_and_obligations_natural_progression`
  - `test_inner_self_characters_ops_and_anti_omniscience`
  - `test_auto_cards_scanner_cooldown_and_locks`
  - `test_echo_guard_conservative`
  - `test_player_snapshot_omitted_when_empty`
  - `test_context_plan_cache_friendly_and_undo_rewinds`
  - `test_mutual_exclusions_and_registry`
  - `test_playtest_regressions_fixes`
  - `test_checkpoint_rewind_on_erase_and_erase_to_here`
- `TestChronicleServerIntegration`
  - `test_409_guard_and_chronicle_endpoints`
  - `test_stale_updater_discarded_after_epoch_bump`
