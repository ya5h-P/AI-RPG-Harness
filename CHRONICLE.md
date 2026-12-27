# Chronicle Engine (`chronicle.py`)

**Chronicle (`⏳🎭🎴`)** is the built-in, pure-Python storytelling engine for AI RPG Harness. It tracks world time, obligations, NPC knowledge/state, hard facts, timeline events, prose echoes, and Auto-Cards++ lore memory—running asynchronously after each AI turn and feeding compact, KV-cache-friendly blocks back into the prompt.

---

## How a Turn Flows

```mermaid
sequenceDiagram
    participant U as User / UI
    participant S as server.py
    participant H as harness.py
    participant C as chronicle.py
    participant L as LLM Endpoint

    U->>S: POST /api/stories/<id>/generate
    S-->>U: 409 if Chronicle update already in flight
    S->>H: build_context_plan()
    H->>C: build_prompt_blocks(triggered_card_ids)
    C-->>H: static_prefix + volatile_tail
    S->>L: Stream main narrative reply
    L-->>U: SSE chunks + done (chronicle_updating: bool)
    Note over S,C: Background daemon thread (unless cancelled or replaced_wholesale)
    S->>C: build_updater_messages()
    S->>L: One-shot JSON updater (thinking off)
    L-->>S: JSON delta
    S->>C: save_checkpoint(seg_id) + apply_updater_delta()
    opt Auto-Cards cooldown ready & request emitted
        S->>L: One-shot card generation
        S->>C: record_checkpoint_created_card()
    end
    opt Card memory > card_memory_limit
        S->>L: One-shot card compression
    end
```

---

## Activation & Mutual Exclusions

| Field / Function | Value / Behavior |
| :--- | :--- |
| Descriptor ID | `native-chronicle` (`NATIVE_CHRONICLE_ID`) |
| Display name | `Chronicle (⏳🎭🎴)` (`NATIVE_CHRONICLE_NAME`) |
| Version | `1.0` (`native: true`, empty JS hooks) |
| Registry injection | Always prepended at index `0` in `harness.list_scripts()` and returned synthetically by `harness.load_script("native-chronicle")` |
| `is_chronicle_attached(story)` | `True` when `story.attached_scripts` contains `{"script_id": "native-chronicle", "enabled": True}` (default `True` if `enabled` omitted) |
| `is_chronicle_active(story)` | `True` when attached **and** `config.paused` is falsy |

When `native-chronicle` is enabled in `harness.reconcile_community_scripts()`, it takes priority and disables all overlapping community JS scripts listed in `SCRIPT_MUTUAL_EXCLUSIONS`:

- `community-inner-self`
- `community-inner-self-ac`
- `community-auto-cards`
- `community-lola-ac`
- `community-mms-v5`

Non-overlapping scripts (`community-living-characters`, `community-sce`, `community-toolbox`) remain compatible alongside Chronicle.

---

## Prompt Injection & KV-Cache Layout

`build_prompt_blocks(story, triggered_card_ids=..., prompt_budget=...)` splits Chronicle output into two strings so slowly changing lore stays in the prompt prefix while volatile turn data sits near the end, dynamically scaling section limits via `_compute_prompt_limits(prompt_budget)` (baseline `8192` tokens, ratio clamped to `[0.15, 4.0]`):

| Block | Where `harness.py` Inserts It | Contents |
| :--- | :--- | :--- |
| `static_prefix` | Appended to `system_parts` (after `World Description` and `Plot Essentials`) | `## Established Facts` (scaled up to `40`) and `## Timeline` (scaled up to `60`, baseline `16`, formatted `[stamp @ location] summary`) |
| `volatile_tail` | Appended to `tail_additions` (after `World Lore`, `## Memories`, and `[Author's Note]`; before `Guide`, `Retry`, and `Front Memory`) | `## Chronicle Scene`, `## Active Obligations & Routines`, `## Protagonist Snapshot`, `## Active Characters`, `## Elsewhere / Offscreen`, `## Card Memories`, `[Living-World Cue: ...]`, and `[Style note: ...]` |

- Context Viewer exposes them as `chronicle_static` (*"Chronicle (Facts & Timeline)"*) and `chronicle_state` (*"Chronicle (Clock, NPCs & Cues)"*).
- When `is_chronicle_active(story)` is `False`, both strings are `""`.
- `## Chronicle Scene` is emitted only once `initialized` is `True` or `turn_count > 0`.

---

## Subsystems

### 1. Living Clock & Time Periods

`advance_clock(clock, delta_minutes)` clamps `delta_minutes` to `[-1440, 525600]` (`-1 day` to `+365 days`), clamps total elapsed time at `>= 0` (minimum `Day 1`, `00:00`), recomputes `day`, `minutes` (`0–1439`), and `period`, and returns the actually applied delta.

| Minute Range | Clock Time | `infer_period()` |
| :--- | :--- | :--- |
| `0 – 299` | `00:00 – 04:59` | `Late Night` |
| `300 – 419` | `05:00 – 06:59` | `Dawn` |
| `420 – 689` | `07:00 – 11:29` | `Morning` |
| `690 – 809` | `11:30 – 13:29` | `Midday` |
| `810 – 1019` | `13:30 – 16:59` | `Afternoon` |
| `1020 – 1139` | `17:00 – 18:59` | `Dusk` |
| `1140 – 1289` | `19:00 – 21:29` | `Evening` |
| `1290 – 1439` | `21:30 – 23:59` | `Night` |

- `format_timestamp()` returns `<date_label or "Day N"> · <HH:MM> (<period>)` for `time_style` `"auto"` or `"clock"`, and `<date_label or "Day N"> · <period>` for `"period"`.
- `format_short_stamp()` returns `D<day> <HH:MM>`.
- `format_relative_delta(diff_minutes)` (`due - now`) returns `"now"` when `abs(diff_minutes) <= 5`, `"in <span>"` when positive, or `"<span> late"` when negative.
- On Turn 1 (`initialized=False`), `apply_updater_delta()` honors `time.set_day` (`int >= 1`) and `time.set_minutes` (`0 <= int < 1440`) before applying `delta_minutes`. Once initialized, `set_day` and `set_minutes` are ignored by the updater (manual edits use `PATCH`).

### 2. Obligations & Routines

- Valid `kind`: `routine`, `appointment`, `duty`, `deadline`, `promise` (unknown values default to `routine`).
- Valid `status`: `upcoming`, `due_now`, `late`, `missed`, `done`, `cancelled` (unknown values default to `upcoming`).
- **Time ranges & daily routines:** Obligations support optional `end_minutes` (`0–1439`, including overnight spans such as `22:00–06:00` when `end_minutes < due_minutes`) and `repeat: "" | "daily"` (accepts `"everyday"`, `"every day"`, `"each day"`).
- `refresh_obligation_statuses()` leaves `cancelled` and one-off `done` entries untouched; daily routines roll over automatically on the next day (or after an overnight shift ends, and reset if the clock moves backward before `done_day`). For point-in-time events (`end_minutes` unset or equal to `due_minutes`), `diff = start_total - now_total`:

| `diff` (minutes) | Resulting `status` |
| :--- | :--- |
| `> 10` | `upcoming` |
| `-10` to `10` | `due_now` |
| `-180` to `-11` | `late` |
| `< -180` | `missed` |

- For ranged obligations (`end_minutes != due_minutes`), status is `upcoming` (`now < start - 10`), `due_now` (`start - 10 <= now <= end`), `late` (`end < now <= end + 180`), or `missed` (`now > end + 180`).
- **Matching & cap:** Updater upserts match by `id` or case-insensitive `title` (max `10` items per delta). Total stored obligations cap at `30`; `_prune_obligations()` preserves daily routines first, then active one-offs, then up to `8` recent completed/cancelled entries.
- **Checkpoint sync:** Manual `obligation_add`, `obligation_update`, `obligation_status`, and `obligation_delete` calls mirror into saved `chronicle_checkpoints` via `_sync_manual_obligation_to_checkpoints()` so rewinds preserve user edits.
- **Prompt inclusion:** Excludes `done`/`cancelled`, skips `upcoming` obligations more than **36 hours** (`60 * 36` minutes) away, and injects up to `limits["obligations"]` entries (baseline `10`).

### 3. Protagonist Snapshot

Light-touch optional state (`condition`, `attire`, `carrying`, `focus`). `player.carrying` stores up to `10` items (`60` chars each) and prints up to `limits["carrying"]` (baseline `8`) in `## Protagonist Snapshot`. The block is omitted completely when `attire`, `condition`, `carrying`, and `focus` are all empty.

### 4. Inner Self++ NPC Brains

- Supports `op`: `"upsert"` (default), `"rename"` (uses `old_name`, preserves previous display name in `aliases`, re-keys under `_slug(name)`), and `"delete"`.
- Ignores entries matching `story.character_name` (case-insensitive).
- Tracks `aliases` (max `6`), `role`, `voice`, `goal`, `mood`, private `thought`, `relationship`, `knows` (last `12`), `does_not_know` (last `10`), `location`, `offscreen_status`, `last_seen` / `last_seen_day` / `last_seen_minutes`, `memories` (last `14`, timestamped `[D<d> <HH:MM>]`), and `present`.
- **Anti-omniscience pruning:** When `knows_add` adds facts, matching entries are removed from `does_not_know` (near-duplicate threshold `0.65`).
- **Presence & prompt routing:** `detect_present_characters()` scans the last `4` story segments using word-boundary regex (`_match_word`) against `name` and `aliases`. Characters with `present=True` **or** mentioned recently go into `## Active Characters` (full dossier, max `6`, sorted by most recently seen; shows up to `6` `knows`, `6` `does_not_know`, and last `4` `memories`). Others go into `## Elsewhere / Offscreen` (compact one-liner, max `8`).
- **Spoiler hiding:** `build_chronicle_summary()` blanks `thought` and sets `thought_hidden: true` when `show_thoughts_in_ui` is `False` (unless overridden via `?spoilers=1`).

### 5. Auto-Cards++ (Scanning, Generation, Memories & Locks)

- **Candidate scanner (`scan_card_candidates`):**
  - Runs only when `turns_since_card + 1 >= config.card_cooldown`.
  - Returns `[]` if `len(story.segments) <= config.min_lookback`.
  - Extracts capitalized phrases (`_TITLE_WORD_RE`, length `2–48`) across the last `6` segments (default `lookback_segments=6`), skipping single capitalized sentence-opening words, optional ALL-CAPS (`ignore_all_caps`), `banned_titles`, protagonist name & word parts, and existing Story Card titles/comma-separated keys.
  - When `ban_opening_titles` is `True` and `opening_banned` is empty, records up to `80` title candidates from `segments[0]` if `segments[0].kind == "opening"`.
  - Skips player input kinds (`do`, `say`, `story`) unless `detect_from_inputs` is `True`.
  - Always prepends tracked NPCs that still lack a Story Card (even if they appeared in the opening), capped at `max_candidates + 2` (`7` total with default `max_candidates=5`).
- **Card creation:** At most `1` entry from `delta.new_card_requests` is processed per turn (`req[:1]`), and only when `turns_since_card >= config.card_cooldown`. Valid `card_type` values: `Character`, `Location`, `Faction`, `Item`, `Lore`, `Concept`, `Custom`, `class` (fallback `Lore`). Created cards receive `keys = title`, generate grounded third-person prose, reset `turns_since_card = 0`, and register their ID on the turn's checkpoint.
- **Card memories:** Stored separately from `card.entry` under `chronicle.card_memories[card_id] = {"memory": "...", "updated_at_stamp": "..."}`. Up to `6` notes processed per delta; locked cards (`config.locked_card_ids`) are skipped for both appends and compression. Notes are deduped against the last `10` timestamped entries (`threshold=0.55`).
- **Prompt injection:** `## Card Memories` injects the last `6` timestamped entries for each card in `triggered_card_ids` **plus** any Story Card whose title matches `clock.location` (case-insensitive).
- **Compression:** Queued when `len(slot["memory"]) > config.card_memory_limit`; target length is `max(120, int(len(memory_text) * (card_compression_ratio / 100.0)))` characters.

### 6. Echo Guard

`detect_echoes()` inspects up to the last `5` non-empty AI segments (returns `[]` if fewer than `3` exist):

- Extracts 3-word and 4-word n-grams containing at least `2` non-stopword tokens of length `>= 3`.
- Ignores any n-gram containing tokens from the protagonist name, NPC names/aliases, Story Card titles, or `clock.location` (tokens of length `>= 2`).
- Flags phrases appearing in **`>= 3` distinct turns**, or **`>= 2` turns with `>= 4` total occurrences**.
- Suppresses overlapping substrings, keeping longer/more frequent phrases (max `4`).
- Injected as a soft hint: `[Style note: vary phrasing if natural; recent turns repeated: "...".]`.

### 7. Director Cue

`director` stores `tempo` (`calm`, `rising`, `tense`, `climax`, `aftermath`, `stalling`; invalid values default to `calm`) and optional `nudge` (up to `220` chars). When non-empty, `nudge` is injected as `[Living-World Cue: <nudge>]`.

### 8. Deduplication & Placeholder Filtering

- `_PLACEHOLDER_VALUES`: `unknown`, `n/a`, `na`, `none`, `unspecified`, `null`, `tbd` (case-insensitive) are stripped to `""` by `_clean_optional_value()`.
- `_is_near_duplicate(candidate, existing, threshold=0.58)` strips leading `[D<day> <HH:MM>]` stamps and flags a duplicate when:
  - exact lowercase match, **or**
  - `len(cand_norm) >= 16` and one string is a substring of the other, **or**
  - smaller content-token set has `>= 3` tokens and `overlap / smaller >= 0.75`, **or**
  - Jaccard overlap `overlap / union >= threshold`.
- Thresholds used: `0.55` (`knows_add`, `does_not_know_add`, `card_memory_adds`), `0.58` (NPC `memory_add`, `timeline_entry`), `0.62` (`facts_add`), `0.65` (pruning `does_not_know` when learned in `knows`).

---

## Background One-Shot LLM Calls

All three calls use `server._call_llm_messages_oneshot()`, which sends `stream=False`, `enable_thinking=False`, and `reasoning_effort="off"`:

| Stage | Builder | `max_tokens` | `temperature` | `timeout` | Trigger |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Updater JSON** | `build_updater_messages()` | `1100` | `0.2` | `90s` | After AI turn completes (or manual `POST .../update`) |
| **Card Generation** | `build_card_generation_messages()` | `220` | `0.45` | `60s` | `new_card_requests` emitted & cooldown ready |
| **Card Compression** | `build_card_compression_messages()` | `300` | `0.2` | `60s` | `len(card_memories[id]["memory"]) > card_memory_limit` |

`parse_json_object()` tries fenced ```` ```json ```` blocks first, then raw text, then the outermost `{...}` slice, retrying each candidate after removing trailing commas before `}` or `]`. Invalid JSON records `"Chronicle updater returned invalid JSON"` in `_chronicle_last_error[story_id]` (if the epoch is still current) and leaves story state unmodified.

**Updater context windows:**
- Turn 1 (`initialized=False`): `segments[0]` (`opening`, up to `2400` chars) + up to `3` subsequent prior segments (`600` chars each), or up to `4` prior segments when no opening exists; existing Story Cards also include `entry`/`description` lore on Turn 1 only for initial seeding.
- Later turns (`initialized=True`): up to `3` prior segments (`550` chars each) excluding the trailing player/AI segments already sent verbatim, omitting Turn-1-only rules and `set_day`/`set_minutes`.
- Plus latest player input (`800` chars), latest AI turn (`2600` chars), last `12` facts, active obligations, top `20` prioritized tracked NPCs (present/mentioned/recently seen, with remaining names listed compactly), and top `30` prioritized Story Cards (mentioned/current-location/with-memories first).

---

## Checkpoints, Rewind & Epoch Concurrency

Pre-update snapshots are stored outside `story.script_state["chronicle"]` in `story.script_state["chronicle_checkpoints"]` (capped at the last `25` entries):

```json
[
  {
    "seg_id": "abc123",
    "state": { "...deep copy of pre-update chronicle dict..." },
    "created_card_ids": ["def456"]
  }
]
```

- `save_checkpoint(story, seg_id)` replaces an existing entry for the same `seg_id` (resetting `created_card_ids` to `[]`) or appends a new entry.
- `rewind_for_removed_segments(story, removed_seg_ids)` finds the earliest checkpoint whose `seg_id` is in `removed_seg_ids`, restores its `state`, removes every card listed in `created_card_ids` from that checkpoint onward, and truncates `chronicle_checkpoints[:cut_idx]`.
- `story.undo_stack` / `story.redo_stack` deep-copy `script_state` and `story_cards` (`harness._capture_story_snapshot()`), so Undo and Redo restore Chronicle state, checkpoints, and auto-created cards together.

### Mutation & Concurrency Matrix

| Operation | Rewinds Checkpoint? | Bumps Epoch? | Notes |
| :--- | :---: | :---: | :--- |
| `erase_last_segment()` (`POST .../erase-last`) | Yes (`[removed.id]`) | Yes | Preserves fixed opening |
| `erase_to_here()` (`POST .../erase-to-here`) | Yes (`removed_ids`) | Yes | Preserves fixed opening when targeting index `0` |
| `rewind_to_cursor()` (`POST .../rewind-to-cursor`) | Yes (includes `seg_id` only if `text_changed`; delegates to `erase_to_here` if empty) | Yes (when `rewound > 0`) | Truncates atomically at cursor |
| Retry (`POST .../generate` with `retry: true`) | Yes (`[popped_retry_seg.id]`) | Yes | Restores full undo snapshot (segment, Chronicle state, checkpoints & auto-cards) on failure/cancel |
| `POST .../chronicle/update` | Yes (in-memory preview before LLM; commits rewind only after valid JSON delta) | Via `_try_schedule_chronicle_update` | Re-processes latest AI turn without losing state on LLM failure |
| `undo` / `redo` | Via snapshot restore (and checkpoint rewind on empty-stack fallback) | Yes | Restores deep-copied `script_state` & `story_cards` |
| `retry-cycle` | No | Yes | Switches between existing variants |
| `PATCH /api/stories/<id>/segments/<seg_id>` | Only if text is `/erase-to-here` or `/eth` | Yes (both normal edits and `/erase-to-here`/`/eth`) | Updates segment text/kind |
| `PATCH /api/stories/<id>/chronicle` & Chronicle fields on `PATCH /api/stories/<id>` | No | Yes | Invalidates in-flight updaters and prunes orphaned card state on `story_cards` edits |
| `DELETE /api/stories/<id>/segments/<seg_id>` (`delete_segment_by_id`) | Yes (`[removed.id]`) | Yes | Pushes undo snapshot, rewinds Chronicle, remaps memory indices |
| `DELETE /api/stories/<id>` | N/A | Yes | Also clears `_chronicle_last_error[story_id]` |

### `409 Conflict` & Epoch Guards

- `POST /api/stories/<id>/generate` returns `409` (`"Background generation is running, please wait"`) if `_is_chronicle_updating(story_id)` is `True`.
- `POST /api/stories/<id>/chronicle/update` returns `409` if either main generation or a Chronicle update is already running for that story.
- Only one Chronicle background job can run per story at a time (`_chronicle_inflight[story_id] = epoch`). Before every state write (main delta, card creation, card compression), `_run_chronicle_update()` verifies `_chronicle_epochs.get(story_id) == epoch` and silently drops stale results.
- Generation skips scheduling Chronicle when `cancelled` is `True`, `ai_seg` is `None`, Chronicle is inactive, or `replaced_wholesale` is `True`.

---

## State & Configuration Schema (`story.script_state["chronicle"]`)

| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `version` | `int` | `1` | Schema version |
| `initialized` | `bool` | `false` | Flips `true` after first delta |
| `turn_count` | `int` | `0` | Incremented per applied delta |
| `turns_since_card` | `int` | `0` | Reset to `0` when Auto-Card is created |
| `last_echoes` | `list[str]` | `[]` | Max `4` echoed phrases |
| `clock` | `dict` | `{day: 1, minutes: 540, date_label: "", period: "Morning", weather: "", location: "", last_delta_minutes: 0, last_delta_reason: "", world_note: ""}` | Default `09:00` |
| `obligations` | `list[dict]` | `[]` | Max `30` entries |
| `player` | `dict` | `{condition: "", attire: "", carrying: [], focus: ""}` | `carrying` max `10` |
| `characters` | `dict[str, dict]` | `{}` | Keyed by `_slug(name)`; pruned past `80` absent minor NPCs |
| `facts` | `list[str]` | `[]` | Max `40` entries |
| `timeline` | `list[dict]` | `[]` | Max `60` stored (`16` in prompt prefix, `30` in UI summary) |
| `director` | `dict` | `{tempo: "calm", nudge: ""}` | Valid tempos enforced |
| `card_memories` | `dict[str, dict]` | `{}` | `{card_id: {memory, updated_at_stamp}}` |
| `opening_banned` | `list[str]` | `[]` | First `80` title candidates from `opening` |
| `last_update_log` | `list[dict]` | `[]` | Max `30` stored (`20` in UI summary) |
| `config` | `dict` | See below | Normalized on every load |

### `DEFAULT_CONFIG` & `_normalize_config()`

| Key | Default | Bounds / Values | Purpose |
| :--- | :--- | :--- | :--- |
| `paused` | `false` | `bool` | Keeps Chronicle attached while disabling injection & updates |
| `card_cooldown` | `10` | `1 – 200` | Minimum turns between Auto-Card creations |
| `card_memory_limit` | `3200` | `400 – 12000` | Character threshold triggering card memory compression |
| `card_compression_ratio` | `25` | `10 – 75` | Target compressed percentage (`min 120 chars`) |
| `detect_from_inputs` | `false` | `bool` | Scan `do`/`say`/`story` segments for Auto-Card candidates |
| `ban_opening_titles` | `true` | `bool` | Ban non-NPC capitalized phrases from `opening` |
| `ignore_all_caps` | `true` | `bool` | Skip ALL-CAPS tokens in candidate scanner |
| `min_lookback` | `2` | `0 – 20` | Minimum total segments before scanning for cards |
| `echo_guard` | `true` | `bool` | Enable conservative prose echo detection |
| `show_thoughts_in_ui` | `false` | `bool` | Show private NPC `thought` in UI summary |
| `time_style` | `"auto"` | `"auto"`, `"clock"`, `"period"` | Timestamp display mode |
| `banned_titles` | `DEFAULT_BANNED_TITLES` | max `300` items, `60` chars each | Common words/titles excluded from card scanning |
| `locked_card_ids` | `[]` | max `500` items, `64` chars each | Cards protected from memory appends & compression |

---

## Updater JSON Delta Schema

`build_updater_messages()` requests a single JSON object (all keys optional):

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
      "end_minutes": null,
      "repeat": "|daily",
      "due_label": "",
      "status": "upcoming|due_now|late|missed|done|cancelled",
      "note": ""
    }
  ],
  "player": { "attire": "", "condition": "", "carrying": [], "focus": "" },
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
  "director": { "tempo": "calm", "nudge": "" }
}
```

Per-delta batch caps enforced by `apply_updater_delta()`: `obligations_upsert[:10]`, `characters[:12]`, `facts_add[:8]`, `card_memory_adds[:6]`, `new_card_requests[:1]`.

---

## HTTP API Reference

### `GET /api/stories/<id>/chronicle`
- Query params:
  - `wait=1` (or `true`/`yes`) — blocks up to `30.0s` if a Chronicle update is running.
  - `spoilers=0|1` (or `true`/`yes`) — overrides `config.show_thoughts_in_ui` for this response.
- Responses: `200` `{"chronicle": <summary>, "updating": bool, "last_error": str}` · `404` if story missing.
- `GET /api/stories/<id>` also includes `"chronicle_updating": bool`.

### `POST /api/stories/<id>/chronicle/update`
- Atomically verifies no generation or Chronicle update is active, builds the updater prompt against an in-memory pre-turn rewind preview, and commits the rewind + new delta only after valid JSON is parsed.
- Responses: `202` `{"updating": bool}` · `400` if Chronicle is inactive or no AI segment exists · `404` if story missing · `409` if main generation or a Chronicle update is already running.

### `PATCH /api/stories/<id>/chronicle`
Applies `apply_manual_override(story, body)`, bumps the Chronicle epoch, and saves immediately. Supported patch keys (combinable in one request):

| Key | Type | Effect |
| :--- | :--- | :--- |
| `config` | `dict` | Partial merge into `config`, re-normalized |
| `advance_minutes` | `int` | Advances clock (optional `reason` string; default `"manual time skip"`) and refreshes obligations |
| `clock` | `dict` | Sets `day` (`>= 1`), `minutes` (`0–1439`), `date_label`, `weather`, `location`, `world_note` |
| `toggle_card_lock` | `dict` | `{"card_id": str, "locked": bool}` updates `config.locked_card_ids` |
| `delete_character` | `str` | Removes NPC by name, alias, or key |
| `obligation_status` | `dict` | `{"id": str, "status": str}` updates status if valid (synced to checkpoints) |
| `obligation_delete` | `str` | Deletes obligation by `id` (synced to checkpoints) |
| `obligation_add` | `dict` | Adds obligation (`title` required; optional `kind`, `due_day`, `due_minutes`, `end_minutes`, `repeat`, `due_label`, `note`; synced to checkpoints) |
| `obligation_update` | `dict` | Edits existing obligation fields by `id`, re-evaluates status against current clock, and syncs to checkpoints |
| `fact_add` / `fact_remove` | `str` | Adds (case-insensitive dedupe, capped at `40`) or removes (case-insensitive) a hard fact |

- Responses: `200` `{"chronicle": <summary>, "updating": bool, "story": <client_dict>}` · `404` if story missing.

---

## Web UI

- **Toolbar pill:** `#btn-chronicle` displays the compact clock stamp (plus an alert count such as `· 1!` when obligations are urgent) when Chronicle is attached.
- **Drawer tabs:** `Clock`, `NPCs`, `World`, and `Cards` (`#chronicle-pane-clock`, `#chronicle-pane-npcs`, `#chronicle-pane-world`, `#chronicle-pane-cards`).
- **Manual refresh:** `#btn-chronicle-refresh` (`↻ Update`) calls `POST /api/stories/<id>/chronicle/update`.
- **Spoiler toggle:** NPC private thoughts remain hidden unless `show_thoughts_in_ui` is enabled.

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/chronicle-clock.png" alt="Chronicle Clock tab" width="100%" />
      <sub><strong>Clock tab</strong> — day/time, tempo badge, location, weather, world note, director cue, quick time skips, and obligations.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/chronicle-npcs.png" alt="Chronicle NPCs tab" width="100%" />
      <sub><strong>NPCs tab</strong> — Inner Self++ dossiers with voice, mood, goal, spoiler-gated thoughts, and <em>knows / doesn't know</em> tracking.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/chronicle-world.png" alt="Chronicle World tab" width="100%" />
      <sub><strong>World tab</strong> — established hard facts, chronological timeline entries, and soft echo hints.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/chronicle-cards.png" alt="Chronicle Cards tab" width="100%" />
      <sub><strong>Cards tab</strong> — Auto-Cards settings, card cooldown, time style, memory locks, and recent update log.</sub>
    </td>
  </tr>
</table>

---

## Hard Limits & Constants

| Constant | Value |
| :--- | :---: |
| `_MAX_CHARACTER_MEMORIES` | `14` |
| `_MAX_TIMELINE_ENTRIES` | `60` |
| `_MAX_TIMELINE_IN_PREFIX` | `16` |
| `_MAX_HARD_FACTS` | `40` |
| `_MAX_OBLIGATIONS` | `30` |
| `_MAX_LOG_ENTRIES` | `30` |
| `_MAX_PRESENT_CHARACTERS_IN_PROMPT` | `6` |
| `_MAX_OFFSCREEN_CHARACTERS_IN_PROMPT` | `8` |
| `_MAX_CHARACTERS_IN_UPDATER` | `20` |
| `_MAX_TRACKED_CHARACTERS` | `80` |
| `_MAX_CARDS_IN_UPDATER` | `30` |
| `_MAX_CHECKPOINTS` | `25` |
| `build_chronicle_summary()` slices | `timeline[-30:]`, `last_update_log[-20:]` |

---

## Test Coverage (`test_chronicle.py`)

Run with `python3 -m unittest -v test_chronicle.py` (also included in `npm test` and `python3 -m unittest discover -v -p "test_*.py"`):

- **`TestChronicleCore`:**
  - `test_clock_and_obligations_natural_progression`
  - `test_daily_time_range_routine_rollover_and_update`
  - `test_inner_self_characters_ops_and_anti_omniscience`
  - `test_auto_cards_scanner_cooldown_and_locks`
  - `test_echo_guard_conservative`
  - `test_player_snapshot_omitted_when_empty`
  - `test_context_plan_cache_friendly_and_undo_rewinds`
  - `test_mutual_exclusions_and_registry`
  - `test_playtest_regressions_fixes`
  - `test_unnamed_character_rename_prevents_duplicate_present_entries`
  - `test_checkpoint_rewind_on_erase_and_erase_to_here`
  - `test_existing_card_descriptions_seeded_only_on_init`
  - `test_prompt_limits_scale_with_budget_and_keep_newest_knowledge`
  - `test_manual_obligations_preserved_across_rewind`
  - Plus regression tests for `#86`–`#92` (`characters` bounds, `rename` merge/PC guard/sibling fields, daily/overnight rollover & bool guards, Auto-Cards aliases/banned/compression/orphans, JSON recovery & spoiler/read purity)
- **`TestChronicleServerIntegration`:**
  - `test_409_guard_and_chronicle_endpoints`
  - `test_stale_updater_discarded_after_epoch_bump`
  - Plus regression tests for `#85`–`#87` & `#91` (retry failure restore, `/eth` & segment delete rewind/epoch bump, `POST /chronicle/update` failure safety, `PATCH /chronicle` epoch bump, compression shrink check)
