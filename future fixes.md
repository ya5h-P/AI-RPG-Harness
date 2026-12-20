# Full Application Audit — AI RPG Harness

- **Date:** 2026-12-03
- **Scope:** `server.py`, `harness.py`, `script_runner.py`, `aidungeon_importer.mjs`, `start.sh`, `test_harness.py`, `static/index.html`, `static/style.css`, `static/app.js`
- **Baseline Tests:** `python3 -m unittest test_harness.py` — **30/30 passed** (16.547s)
- **DOM Hygiene Note:** No frontend XSS vulnerabilities were found; `static/app.js` renders user/model strings via `textContent` and `createElement`.

---

## Medium

### Backend, Importer & Core Engine

- [ ] **Unhandled `ValueError` / `AttributeError` on malformed IDs, non-dict JSON bodies, and bad ints (500s)**
  - **Locations:** `server.py:642-649, 717, 733, 747, 777, 821, 989, 1018-1019, 1051, 1070, 1113, 1201, 1210, 1220`; `harness.py:1778-1782`
  - **Issue:** `_safe_id` strips characters and raises `ValueError` uncaught; `_read_json_body()` doesn't validate `Content-Length` ints or `isinstance(body, dict)`; `retry-cycle` calls unguarded `int(...)`.
  - **Fix:** Validate IDs against `^[A-Za-z0-9_-]+$` (400 on mismatch), validate JSON body types, and handle `ValueError`/`TypeError`.

- [ ] **SSE backend streaming & retry bugs**
  - **Locations:** `server.py:1568-1577, 1705-1785, 1833-1844`
  - **Issue:**
    1. Only reads `delta.get("reasoning_content")`, dropping `delta.get("reasoning")` (OpenRouter/Ollama).
    2. Ignores mid-stream `data: {"error": {...}}` chunks when `choices` is empty.
    3. `retry=True` pops/persists removal of the last AI segment before confirming the LLM is reachable.
    4. Client disconnect (`BrokenPipeError`) persists partial `full_text` without running `output` scripts, `remove_repeated_leading_sentences`, `push_undo_snapshot`, or preserving `prior_variants`.
    5. Error message hardcodes boot-time `LLM_URL` instead of `active_url`; raw `http.client` ignores redirects/proxies.
  - **Fix:** Support `delta.get("reasoning")`, emit SSE `error` on chunk errors, defer/restore retry pop on failure, apply consistent post-processing/variant handling on disconnect, and report `active_url` in error messages.

- [ ] **Orphaned headless Firefox processes & unbounded concurrency in URL importer**
  - **Locations:** `aidungeon_importer.mjs:224-266`; `harness.py:2050-2064`; `server.py:894-909`
  - **Issue:** Each `/api/scenarios/import-url` call spawns Firefox with no concurrency limit; a 75s `SIGKILL` kills only `node`, skipping `browser.close()` and leaking Firefox processes.
  - **Fix:** Add an import semaphore, run `node` in a new process group and kill the group on timeout, and add an overall wall-clock budget inside `aidungeon_importer.mjs`.

- [ ] **`import_aidungeon_json` & `apply_placeholders` fidelity gaps**
  - **Locations:** `harness.py:1970-1975, 2142-2196, 2393-2395, 2453`
  - **Issue:** `import_aidungeon_json` drops `character_name`, `builtin_script`, `attached_scripts`, `adv.get("storyCards")`, and `sc_obj.get("choices")`; `apply_placeholders` turns `None` into `"None"` and skips `card.description` / `scenario.description`.
  - **Fix:** Map the extra scenario/adventure fields on import, guard `answers[key] is not None`, and apply placeholders to `card.description` and `scenario.description`.

### Frontend UI, UX & Features

- [ ] **Missing loading/disabled states & `try/catch` on remaining async click handlers**
  - **Locations:** `static/app.js:988-1004, 1279, 1305-1308, 1558, 1605-1612, 1857-1869, 3268-3285, 3402-3412, 3506-3514, 3668-3688`
  - **Issue:** Save Scenario, Save & Play, Confirm Import, Export Cards, Clear Logs, Delete Card/Story/Scenario, Quickstart, and Name Change handlers lack loading disable states and/or `try/catch`.
  - **Fix:** Disable trigger buttons during in-flight requests and wrap async handlers in `try/catch` reporting errors to the UI.

- [ ] **Accessibility: missing labels, non-semantic clickable divs, broken ARIA roles, missing `:focus-visible`, and no modal focus trapping**
  - **Locations:** `static/index.html:17-19, 60-67, 100-142, 149-177, 202-313, 354, 501-536, 583-710, 804-884, 945`; `static/style.css:101-106, 333-339, 1274-1309`; `static/app.js:467-511, 694-716, 801-832, 1127-1155, 1277-1279, 1555-1559, 1898-1909, 2028-2038, 2117-2144`
  - **Issue:** Missing `<label for>` / `aria-label` on inputs, textareas, selects, and icon-only buttons; `#llm-pill`, `.home-card.clickable`, and `.segment` are clickable `<div>`s without keyboard support; `role="tablist"` lacks `role="tab"`/`aria-selected` (and contains `#btn-mode-collapse`); `.effort-stops` duplicates the `<input type="range">` control; error banners lack `role="alert"`; `.toggle-switch` and buttons lack `:focus-visible` outlines; modals/drawers don't trap or restore focus.
  - **Fix:** Add semantic `<button>` / `<label>` / `aria-label` attributes, fix `tablist`/`radiogroup` ARIA, add `:focus-visible` styles (including `.toggle-switch input:focus-visible + .toggle-slider`), and implement a shared modal focus-management helper.

---

## Low & Cleanup

### Frontend UI & UX

- [ ] **Dead/orphaned CSS, HTML, and JS from removed UI** (`style.css:307-312, 341-409, 982, 1046-1048, 1079-1132, 1462-1465, 1643-1667, 2060-2079, 2519-2549`; `index.html:40, 43, 306-313`; `app.js:1543-1627` `!isHome` branch)

---

## Test Coverage Gaps (`test_harness.py`)

- [ ] Add persistence & validation tests: corrupt JSON handling in `load_*` / `list_*` / `_read_settings_doc`, explicit `null` fields in `from_dict`, `_safe_id` invalid-input rejection, and concurrent file writes.
- [ ] Add context & history tests: `max_context_limit < 1024`, `req_used_tokens > ctx_limit`, truncation of `ai_instructions` / `plot_essentials` / `authors_note`, `frontMemory`/`authorsNote` script overrides, `find_triggered_story_cards` with `card_budget_tokens > 500`, whitespace-only segments, multi-turn context script modification, `erase_to_here` no-op `redo_stack` preservation, 25-entry undo/redo cap, and undo/erase vs `last_summarized_count`/`last_memory_bank_count`/`memories`.
- [ ] Add text, script & preset tests: `remove_repeated_leading_sentences` `\n\n` preservation, `format_player_text` (`"me"`, `"I'm"` in third-person, unbalanced quotes), multi-script chaining & error logging, `save_endpoint_config` presets (`save_preset_name`, `activate_preset_id`, `delete_preset_id`, `clear_api_key`), and pinned-card import without `keys`.

---

## Community Scripts Audit (Inner Self & Auto-Cards)

- [ ] **Give script outputs a separate/unlimited output token budget**
  - **Locations:** `harness.py:1942-1948`; `server.py:291-304`, `server.py:2126-2276` (`_build_chat_payload`, `_run_generation_job`, `_stream_llm_turn`)
  - **Issue:** Script-generated outputs currently share the story's `settings.max_tokens` limit. Wholesale script turns (e.g., Auto-Cards card/memory generation) can be cut short by a small story response limit, and inline script prefixes (e.g., Inner Self's leading `(key = \`thought\`) `) eat into the story prose token budget.
  - **Fix:**
    - For wholesale script turns (`replaced_wholesale = True`): pass `max_tokens=None` (or a configurable `script_max_tokens` setting) to `_build_chat_payload()`, `max_content_tokens=None` to `_stream_llm_turn()`, and skip `trim_incomplete_sentence()`.
    - For inline script prefix turns (e.g., Inner Self): omit upstream `max_tokens` (as thinking mode does) and start counting `content_tokens_seen` against `settings.max_tokens` in `_stream_llm_turn()` only after the script prefix closes (e.g., closing `)`), so script overhead is uncapped while story prose keeps its full `settings.max_tokens` budget. Note: on cloud APIs (OpenRouter/OpenAI) that apply a default cap when `max_tokens` is omitted, optionally allow an explicit high `script_max_tokens` override.

- [ ] **Auto-seed `Configure \nInner Self` from story character, POV, and existing Story Cards**
  - **Locations:** `harness.py` (`create_story` / `run_story_scripts`), `scripts/community-inner-self.json`, `scripts/community-inner-self-ac.json`
  - **Issue:** Inner Self initializes `Configure \nInner Self` with `First name of player character: "Example"`, `Adventure in 1st, 2nd, or 3rd person: 2nd`, and an empty NPC list in `description` (Notes). Until the user manually edits that Story Card, `agents` is empty and Inner Self performs zero operations (`ops: 0`, `agent: ""`, no `🎭​ <NPC>` brain cards).
  - **Fix:** When `Configure \nInner Self` is created or first detected with default/empty values, populate `First name of player character` from `story.character_name`, POV from `story.third_person`, and seed the bottom of `description` (Notes) with first names from existing character Story Cards (excluding config cards).

---

## User-Reported UI & Mobile Bugs (`Journal.pdf`)

- [ ] **Chat Setup optional placeholder prompts disable `Next →` when left blank**
  - **Locations:** `static/app.js:2699-2840`
  - **Issue:** Placeholder prompts labeled `(Optional)` (e.g., *"Additional information such as looks, personality, backstory, etc. (Optional)"*) still require non-empty text before enabling `Next →`, preventing users from skipping optional fields.
  - **Fix:** Detect optional placeholder prompts (e.g., `/\(\s*optional\s*\)/i` or optional flag) and allow `Next →` / `Enter` to advance with an empty answer.

- [ ] **Chat Setup input & controls sit too high above the mobile keyboard**
  - **Locations:** `static/style.css:1676-1750, 3393-3415`
  - **Issue:** When the mobile virtual keyboard opens during Chat Setup, the text input, `← Back` / `Next →` row, and `Inner Self` / `Auto-Cards` / `Cancel` bar float high up with large empty dead space between the controls and the keyboard.
  - **Fix:** Anchor/position `.chat-setup-stage` lower toward the bottom of the visible viewport on mobile (`dvh` / `justify-content: flex-end` or bottom-weighted padding) so controls sit comfortably near the keyboard.

- [ ] **Thinking Limit slider/input is not grayed out or disabled when Thinking Mode is off**
  - **Locations:** `static/index.html:633-658`; `static/app.js:951, 4141-4180`; `static/style.css`
  - **Issue:** Unchecking `Enable Thinking Mode` (or setting `Reasoning Effort` to `off`) leaves `#setting-thinking-limit-control`, its slider, and its number input bright and interactive.
  - **Fix:** Disable `#setting-thinking-limit-slider` and `#setting-thinking-limit` and apply a muted/grayed-out disabled style to `#setting-thinking-limit-control` whenever thinking is off.

- [ ] **Collapsed composer mode button (`Say ▾` / `Do ▾`) is difficult to hit on mobile**
  - **Locations:** `static/index.html:166-203`; `static/style.css:846-940, 3259-3280`
  - **Issue:** On mobile, the collapsed `.mode-switcher` pill (`💬 Say ▾`) has a cramped touch target, making it hard to tap accurately.
  - **Fix:** Increase the mobile touch target size (`min-height`, horizontal padding, hit area) of the collapsed `.mode-switcher .mode-btn.active` button.

- [ ] **Swap `Continue` and `Erase` button order in the composer toolbar**
  - **Locations:** `static/index.html:219-225`
  - **Issue:** `Erase` is currently on the far right next to `Continue`; user requested swapping their positions so `Erase` comes before `Continue` (putting `Continue` on the outer edge for easier tapping and fewer accidental erasures).
  - **Fix:** Swap `#btn-continue` and `#btn-erase` in `.quick-actions`.

- [ ] **Chat Setup `"Choose your path"` heading is clipped/cut off at the top under the topbar**
  - **Locations:** `static/style.css:1676-1695, 3393-3405`; `static/app.js:2657, 2699`
  - **Issue:** On multiple-choice Chat Setup screens with several options, `"Choose your path"` is cut off along its top edge under the topbar (flex vertical-centering overflow on scrollable container).
  - **Fix:** Avoid clipping the top of `.chat-setup-stage` when overflowing (use `justify-content: flex-start` + `margin: auto 0` on inner content or `justify-content: safe center` with top padding).

---

# Harness Layer Technical Audit

## Feature Inventory & End-to-End Data Flow

### Middleware / Harness Components
- **Player Input Formatting**: `format_player_text` (`harness.py:95-159`), `_convert_first_person_to_second` (`harness.py:70-92`) — normalizes `say`/`do`/`story` modes and 1st-to-2nd or 3rd-person phrasing.
- **Script Hook Sandbox**: `_active_scripts_for_story`, `run_story_scripts` (`harness.py:1504-1639`), `NODE_SANDBOX_SCRIPT`, `run_js_hook` (`script_runner.py:8-498`) — runs `input`, `context`, and `output` JS hooks sequentially in isolated `node --permission` VM subprocesses, syncing `text`, `stop`, `state`, `storyCards`, and `quests`.
- **Context Assembly, Story Cards & Memory**: `resolve_context_limit` (`harness.py:220-230`), `estimate_tokens` / `_trim_to_token_budget` (`harness.py:1032-1059`), `rank_memories` (`harness.py:1242-1280`), `find_triggered_story_cards` (`harness.py:1283-1334`), `build_context_plan` / `build_chat_messages` / `inspect_story_context` (`harness.py:1642-2149`), `_count_tokens` / `_build_context_report` (`server.py:1685-1719`).
- **Endpoint Validation, Model Discovery & Payload Builder**: `validate_llm_url`, `load_endpoint_config`, `save_endpoint_config` (`harness.py:409-632`), `normalize_reasoning_effort`, `_normalize_thinking_max_tokens` (`harness.py:233-263`), `_SafeRedirectHandler`, `_safe_urlopen`, `get_effective_max_context`, `check_llm_status`, `_resolve_supported_effort`, `_effective_upstream_max_tokens`, `_build_chat_payload` (`server.py:127-359, 456-811`).
- **Generation Jobs, SSE Streaming & Cancellation**: `_GenerationJob`, `_generation_jobs`, `get_story_lock` (`server.py:385-454`), `_stream_job_sse` (`server.py:980-1025`), `_handle_generate_stream`, `_run_generation_job`, `_stream_llm_turn` (`server.py:1941-2402`).
- **Response Post-Processing & State Synchronization**: `trim_incomplete_sentence`, `join_ai_continuation`, `_strip_suffix_prefix_overlap`, `remove_repeated_leading_sentences` (`harness.py:1062-1239`), `_sync_memory_bounds`, `push_undo_snapshot`, `undo_story`, `redo_story`, `erase_last_segment`, `cycle_retry_variant`, `erase_to_here` (`harness.py:1337-1423`), `_atomic_write_text`, `save_story`, `load_story` (`harness.py:338-363, 2787-2803`).
- **One-Shot LLM & Background Memory Maintenance**: `_handle_summarize` (`server.py:1721-1777`), `_handle_generate_story_card` (`server.py:1890-1928`), `_call_llm_oneshot` (`server.py:2405-2435`), `_schedule_memory_maintenance` / `_run_memory_maintenance` (`server.py:2614-2719`).

### End-to-End Turn Pipeline
1. **Input**: `POST /api/stories/<id>/generate` (`server.py:1941`) checks `_is_story_generating`, acquires `get_story_lock`, dismisses prior `script_state.message`, runs `format_player_text` + `run_story_scripts("input")`, and either appends a user `Segment` (or pops the last AI segment on `retry=True`) and saves.
2. **Context Assembly**: Resolves `ctx_limit` and model/effort, runs `build_context_plan(..., apply_context_scripts=True)` (allocating required context, triggered Story Cards, ranked Memory Bank items, and newest-first segments into chat `messages`, then running `context` hooks), persists `last_generation_context`, and releases `get_story_lock`.
3. **LLM Stream**: Registers `_GenerationJob`, spawns `_run_generation_job`, opens a raw `http.client` stream to `/chat/completions`, emits `reasoning`/`token` SSE events (buffering the first 100 chars on continue-AI to strip leading repeats).
4. **Commit & Maintenance**: Re-acquires `get_story_lock`, reloads `Story`, runs `trim_incomplete_sentence` (on `finish_reason == "length"`), `remove_repeated_leading_sentences`, and `run_story_scripts("output")`, appends the `ai` `Segment`, bumps `MemoryItem.uses`, saves, and schedules `_run_memory_maintenance`.

---

## Audit Findings (Bugs, Edge Cases, Resilience & Technical Debt)

### High

- **Area / Feature**: Generation Start TOCTOU Race & Concurrent Mutation Handling (`server.py:1584-1680, 1793-1939, 1941-2086, 2338-2390`)
- **Implementation Summary**: `_handle_generate_stream` checks `_is_story_generating` outside `_generation_jobs_lock`, mutates and saves `story` under `get_story_lock`, releases it, and only registers `_GenerationJob` afterward. Story mutation routes (`undo`, `redo`, `erase`, `erase-to-here`, `append`, `retry-cycle`, segment `PATCH`/`DELETE`, story `DELETE`) acquire `get_story_lock` without checking `_is_story_generating`.
- **Issue / Bug**: Two concurrent `POST /generate` calls can both pass `_is_story_generating` (`L1942`) and serialize on `get_story_lock`, so Request B appends a duplicate user segment or pops a second AI segment on disk before failing with HTTP 409 at `L2083`. Any mutation performed while a stream is in-flight alters `story.segments` before `_run_generation_job` commits (`L2338`), appending the new AI segment onto an undone/modified timeline or emitting a stale story dict after deletion.
- **Severity**: High
- **Suggested Fix**: Reserve the `_generation_jobs[story_id]` slot atomically under `_generation_jobs_lock` before mutating `story` (cleaning up on early error), and reject or cancel in-flight generation on concurrent story mutations (or guard commit with a story revision token).

- **Area / Feature**: Retry Rollback Failure, Double Undo Snapshot & Mid-Stream Loss (`server.py:1998-2007, 2206-2212, 2261-2268, 2308-2390`)
- **Implementation Summary**: On `retry=True`, `_handle_generate_stream` pushes an undo snapshot, pops the last `ai` segment into `prior_variants`, and saves `story` before starting `_run_generation_job`. When `_run_generation_job` finishes with `user_seg is None`, it pushes a second undo snapshot before appending the new `ai` segment; on upstream error or exception, it returns early without restoring `popped`.
- **Issue / Bug**: (1) A failed retry (HTTP != 200, socket error, or exception at `L2399`) permanently deletes the retried AI segment and all its `prior_variants` from `story.segments` on disk. (2) A successful retry pushes two undo snapshots (`[with_old_ai, without_ai]`), so clicking Undo once reverts to an empty post-pop state instead of the prior AI response. (3) Mid-stream socket drops after partial tokens discard streamed text without saving or emitting `done`.
- **Severity**: High
- **Suggested Fix**: Keep the retried segment on disk (or restore `popped` under `get_story_lock` on failure), push only a single undo snapshot per retry, and persist/emit partial output on mid-stream disconnect when non-empty.

- **Area / Feature**: Upstream SSE Mid-Stream Error Swallowing (`server.py:2222-2240`)
- **Implementation Summary**: `_stream_llm_turn` parses `data:` SSE JSON chunks and skips any chunk where `chunk.get("choices")` is empty (`if not choices: continue`).
- **Issue / Bug**: Providers (OpenRouter, OpenAI, llama.cpp) send mid-stream errors after HTTP 200 headers as `data: {"error": {"message": "..."}}` (with no `choices`) or `choices[0].get("error")` / `finish_reason == "error"`. These are silently skipped at `L2234`, causing `_stream_llm_turn` to return `ok=True` and emit `done` with empty or truncated output instead of `error`.
- **Severity**: High
- **Suggested Fix**: Inspect `chunk.get("error")`, `choices[0].get("error")`, and `finish_reason == "error"` in `_stream_llm_turn`, emit an SSE `error` event with the upstream message, and return `(False, "error", False)`.

- **Area / Feature**: SSRF & Redirect Validation Gaps in LLM HTTP Clients (`server.py:1699, 1760, 2198, 2431`; `harness.py:423-472`)
- **Implementation Summary**: `_safe_urlopen` (`server.py:171-173`) enforces `validate_llm_url` and strips `Authorization` headers across cross-origin redirects via `_SafeRedirectHandler`.
- **Issue / Bug**: `_count_tokens` (`L1699`), `_handle_summarize` (`L1760`), and `_call_llm_oneshot` (`L2431`) call raw `urllib.request.urlopen`, bypassing redirect validation and cross-origin `Authorization` stripping. `_stream_llm_turn` (`L2198`) uses `http.client` without per-request `validate_llm_url`, and `validate_llm_url` (`harness.py:440-470`) does not block AWS IPv6 IMDS (`fd00:ec2::254`) or pin resolved IPs against DNS rebinding.
- **Severity**: High
- **Suggested Fix**: Route `_count_tokens`, `_handle_summarize`, and `_call_llm_oneshot` through `_safe_urlopen`; call `validate_llm_url` in `_stream_llm_turn`; block `fd00:ec2::254` / ULA metadata ranges and connect to the validated IP where feasible.

- **Area / Feature**: Blocking Socket Calls Delay `/stop` Cancellation (`server.py:1431-1436, 2198-2219`)
- **Implementation Summary**: `POST /api/stories/<id>/stop` sets `job.cancel_event`, which `_stream_llm_turn` checks before and after `resp.readline()`.
- **Issue / Bug**: `conn = conn_cls(host, port, timeout=180)` blocks synchronously in `conn.getresponse()` (`L2205`) and `resp.readline()` (`L2217`). Clicking Stop during prompt prefill, long reasoning pauses, or a stalled upstream hangs until the next chunk arrives or the 180s socket timeout expires, keeping `_is_story_generating == True` (HTTP 409 on new turns).
- **Severity**: High
- **Suggested Fix**: Store the active `conn`/socket on `_GenerationJob` and close/shutdown it inside `/stop` (or poll with short socket timeouts checking `cancel_event`).

- **Area / Feature**: Context Script Hook Timing & Message Reconstruction (`harness.py:1666-1668, 1734-1736, 1937-2035`)
- **Implementation Summary**: `build_context_plan` reads `script_state.memory`, selects triggered `story_cards`, and constructs chat `messages` *before* running `run_story_scripts(story, "context", ...)`, then attempts to splice `modified_ctx` back into `messages` using substring `find()`.
- **Issue / Bug**: (1) `context`-hook mutations to `state.memory.frontMemory`, `state.memory.authorsNote`, `state.memory.context` (without editing `text`), or `storyCards` are ignored for the current turn and only take effect on the next turn. (2) When `used_plot` is empty and a script prepends lore before `"Recent Story:\n"`, `L1992`/`L2014` miss and inject `"Recent Story:\n"` literally into `messages[1]`. (3) When `len(messages) > 2` and a script trims/edits earlier turns, `L2032` collapses all `user`/`assistant` turns into a single `user` message. (4) Editing both head and tail trips `replaced_wholesale` (`L1983-1989`) and drops the entire system prompt (`messages[0]`).
- **Severity**: High
- **Suggested Fix**: Re-read `script_state.memory` and re-select/merge `story_cards` after `context` hooks (or run a pre-assembly pass), preserve turn boundaries instead of collapsing `messages[1:]` on string mismatch, and never drop `messages[0]` unless explicitly requested.

- **Area / Feature**: Token Budgeting & Context Window Overflow (`harness.py:1657-1724, 1801-1833, 1962-2035`; `server.py:2029-2038, 2276-2307`)
- **Implementation Summary**: `build_context_plan` computes `prompt_budget = ctx_limit - settings.max_tokens - overhead` (`overhead <= 64`), reserves `frontMemory + last_seg_text + guide_block + retry_block` uncapped, and later appends headers, `## Response Budget`, `format_pending`, and `context`-script output.
- **Issue / Bug**: (1) When thinking is active, `thinking_max_tokens` (or reasoning headroom) is not subtracted from `prompt_budget`, risking overflow when `_run_generation_job` requests `thinking_max_tokens + max_tokens`. (2) Uncapped `reserved_req` (`L1689-L1694`) can exhaust `prompt_budget`, dropping `AI Instructions` (priority #5 at `L1712`) and overflowing `ctx_limit`. (3) `overhead <= 64` undercounts `## Response Budget`, `format_pending` wrappers, and chat-message framing. (4) `info.maxChars` (`L1592, L1973`) uses `ctx_limit * 4` instead of remaining budget, and `modified_ctx` is never re-trimmed to `ctx_limit`.
- **Severity**: High
- **Suggested Fix**: Subtract thinking budget when `thinking_active=True`, compute actual framing overhead, cap `reserved_req` while prioritizing `AI Instructions`, set `info.maxChars` from remaining budget, and enforce a final token budget trim after `context` scripts.

- **Area / Feature**: JS Script Runner State Corruption, Trailing-Expression Clobbering & Crashes (`script_runner.py:89-92, 141-142, 252-291`; `harness.py:670-672, 1600-1631`)
- **Implementation Summary**: `vm.runInContext` passes its last statement's completion value to `finish(result)`, which overwrites `outText` on any string or `{text}` object. `fail()` returns mutated `state`/`storyCards`/`quests`, which `run_story_scripts` applies before checking `res.get("ok")`.
- **Issue / Bug**: (1) Trailing expressions evaluating to a string or `.text` object (e.g., `state.last = "ok";` or `history[0];`) silently overwrite `globalThis.text`. (2) Failed hooks (`ok: False`) persist half-mutated `state`/`storyCards`/`quests` onto `story` (`harness.py:1611-1616`). (3) Sparse holes in `storyCards` (`delete storyCards[0]`) serialize to `null` and crash `StoryCard.from_dict(None)` (`TypeError`). (4) Setting `state.memory = null` crashes `cleanupMemory()` (`Object.keys(null)`) inside both `finish()` and `fail()`; circular refs in `state` also crash both. (5) `makeCompatCard` lacks synced getters/setters for `isPinned` and `useForCharacterCreation`, so script writes to those camelCase fields are silently discarded by `serializeCompatCard` (`src.is_pinned ?? src.isPinned`).
- **Severity**: High
- **Suggested Fix**: Apply `state`/`storyCards`/`quests` in `run_story_scripts` only when `res.get("ok", True)` is True; guard `state.memory !== null`, circular refs, and sparse `storyCards` holes in `script_runner.py`; add getter/setter pairs for `isPinned` and `useForCharacterCreation`; stop treating arbitrary trailing expression values as `text` overrides.

- **Area / Feature**: Undo/Redo & Segment Deletion Desync with Memory Bank and Script State (`harness.py:1337-1423`; `server.py:1665-1680`)
- **Implementation Summary**: `push_undo_snapshot` records only `story.segments`; `undo_story`/`erase_last_segment`/`erase_to_here` call `_sync_memory_bounds` to delete out-of-range `memories` and clamp counters; `DELETE /api/stories/<id>/segments/<seg_id>` removes a segment directly.
- **Issue / Bug**: (1) `redo_story` (`harness.py:1369-1377`) restores `segments` but cannot restore `MemoryItem`s pruned by `_sync_memory_bounds` during `undo_story`, leaving counters clamped low and causing duplicate summarization/memories. (2) `DELETE /segments/<seg_id>` (`server.py:1665-1680`) never calls `_sync_memory_bounds` or shifts `MemoryItem.start_idx`/`end_idx`, leaving out-of-bounds indices and stalled auto-memory. (3) `script_state`, `story_cards`, and `quests` mutated by hooks are excluded from undo snapshots and desync on undo/erase.
- **Severity**: High
- **Suggested Fix**: Snapshot `memories` and memory counters (and optionally `script_state`/`quests`/`story_cards`) in `undo_stack`/`redo_stack`, and run `_sync_memory_bounds` + index remapping on arbitrary segment deletion.

---

### Medium

- **Area / Feature**: Thinking `"on"` Level Coercion & Partial Settings Merge (`harness.py:233-246, 290-306`; `server.py:250-271, 308-359, 507-518, 1575-1577`)
- **Implementation Summary**: `check_llm_status` exposes `thinking_levels: ["off", "on"]` for toggle models, while `REASONING_EFFORT_LEVELS` and `_CANONICAL_EFFORT_ORDER` omit `"on"`. `PATCH /api/stories/<id>` merges `{**story.settings.__dict__, **body["settings"]}` before `StorySettings.from_dict`.
- **Issue / Bug**: (1) Partial `PATCH` with `{"enable_thinking": true/false}` alone is overridden by the existing `reasoning_effort` (`harness.py:240-243`), and `{"reasoning_effort": "on"}` alone normalizes to `"off"`. (2) `_resolve_supported_effort` returns `"on"`, which `_build_chat_payload` (`L308-310`) rejects and converts to `"medium"`, sending `reasoning_effort: "medium"` to toggle-only models that reject effort strings.
- **Severity**: Medium
- **Suggested Fix**: Support `"on"` explicitly (sending `enable_thinking` without `reasoning_effort` for toggle models), and resolve precedence cleanly when a partial settings `PATCH` updates only one of `enable_thinking` or `reasoning_effort`.

- **Area / Feature**: Unbounded Thinking `max_tokens`, Client Cutoff Drift & OpenAI Reasoning Params (`server.py:274-288, 317-337, 2254-2258, 2279-2307`)
- **Implementation Summary**: When `thinking_on` is True, `_run_generation_job` sets `exact_max_tokens=True` and passes `max_tokens=None` for `llama_cpp` or when `thinking_max_tokens is None`, relying on client-side chunk counting (`max_content_tokens`) to break the stream.
- **Issue / Bug**: (1) Omitting `max_tokens`/`max_completion_tokens` fails on strict APIs (e.g., Anthropic / OpenRouter-Claude) and leaves upstream generation unbounded; `_effective_upstream_max_tokens` (`L274-287`) is bypassed by `exact_max_tokens=True`. (2) Client-side cutoff (`L2255`) counts multi-token deltas `<=16` chars as 1 token, overshooting `max_tokens`. (3) `_build_chat_payload` unconditionally sends `temperature` (`L317`), which OpenAI `o1`/`o3`/`o4`/`gpt-5` reasoning models reject with HTTP 400.
- **Severity**: Medium
- **Suggested Fix**: Always send a bounded `max_tokens`/`max_completion_tokens` (using `_effective_upstream_max_tokens` as fallback), estimate client cutoff from cumulative chars/usage, and omit `temperature`/penalties for OpenAI reasoning models.

- **Area / Feature**: Auto-Summarization & Memory Maintenance Races and Transcript Overflow (`server.py:1721-1777, 2614-2719`)
- **Implementation Summary**: `_handle_summarize` sends the full transcript synchronously without locking on read; `_run_memory_maintenance` runs in a background thread gated by `_maintenance_inflight`, releasing `get_story_lock` during `_call_llm_oneshot`.
- **Issue / Bug**: (1) `_run_memory_maintenance` snapshots `story.segments[last_sum_at_snap:]` (length `n_segs`) but writes `latest.last_summarized_count = len(latest.segments)` (`L2715`), permanently skipping segments added during the LLM call. (2) `_schedule_memory_maintenance` drops triggers while `_maintenance_inflight` contains `story_id` (`L2616`), missing thresholds crossed mid-run. (3) Neither `_handle_summarize` (`L1726`) nor `_run_memory_maintenance` (`L2690`) trims transcripts to `ctx_limit`, failing on long stories. (4) `_handle_summarize` never updates `last_summarized_count`, allowing background maintenance to overwrite manual summaries.
- **Severity**: Medium
- **Suggested Fix**: Set `last_summarized_count = n_segs` (snapshot length), add a `_maintenance_pending` re-run flag, chunk/trim transcripts to `ctx_limit`, and update `last_summarized_count` under `get_story_lock` in `_handle_summarize`.

- **Area / Feature**: Streamed vs Persisted Output Divergence & Overlap/Trimming Corruption (`server.py:2164-2180, 2249-2258, 2329-2350`; `harness.py:1062-1239`)
- **Implementation Summary**: `_flush_continue_prefix` buffers 100 chars on `is_continue_ai` to strip repeated leading sentences before streaming; on completion, `trim_incomplete_sentence`, `remove_repeated_leading_sentences`, and `output` scripts run before saving.
- **Issue / Bug**: (1) Streamed tokens diverge from the saved segment whenever `trim_incomplete_sentence`, `output` scripts, or post-stream `remove_repeated_leading_sentences` (for >100-char repeats or non-continue turns) modify text; cancelling `is_continue_ai` before 100 chars skips `_flush_continue_prefix` and saves un-streamed, un-deduplicated text. (2) `_strip_suffix_prefix_overlap` (`harness.py:1144-1155`) checks word boundary before the match in `prev` but not at `s[ln]`, slicing mid-word (e.g., `"in the"` + `"in their eyes"` -> `"ir eyes"`). (3) `trim_incomplete_sentence` (`harness.py:1062-1070`) omits closing curly quotes `”`/`’` and `)]`, truncating `Wait!”` to `Wait!`. (4) `remove_repeated_leading_sentences` (`harness.py:1218-1232`) skips the final/single sentence (`while idx < len(starts) - 1`).
- **Severity**: Medium
- **Suggested Fix**: Check `ln == len(s) or not s[ln].isalnum()` in `_strip_suffix_prefix_overlap`; include closing quotes/brackets in `trim_incomplete_sentence`; check single/final sentences in `remove_repeated_leading_sentences`; flush continue prefixes on cancel and emit a reconciled text event when post-processing changes streamed text.

- **Area / Feature**: `input` / `output` Script Hook Edge Cases (`server.py:1815-1827, 1963-1997, 2350-2390`)
- **Implementation Summary**: `_handle_generate_stream` runs `input` scripts on player actions and `guide` text; `_run_generation_job` runs `output` scripts on non-cancelled completions.
- **Issue / Bug**: (1) In `guide` mode (`L1973`), `hook_res.get("text") or raw_text` falls back to `raw_text` if a script deliberately clears `text` to `""`. (2) Passing an invalid `mode` with whitespace-only `text` bypasses mode validation at `L1963` and runs `continue`. (3) Non-guide `input` scripts returning `""` with `stop=False` still trigger generation without a user segment (unlike `_handle_append`). (4) `_run_generation_job` (`L2350`) ignores `out_res.get("stop")`, appending `ai_seg` even when an `output` script sets `stop = true`.
- **Severity**: Medium
- **Suggested Fix**: Distinguish `None` from `""` in `guide` mode, validate `mode` whenever `mode is not None`, abort or handle empty non-guide hook outputs consistently, and honor `out_res.get("stop")` before appending `ai_seg`.

---

### Low

- **Area / Feature**: Missing Transient Retries, Stream Deadline, Lock Contention & Lock Map Leaks (`server.py:447-453, 1421-1423, 1640-1650, 1685-1719, 1951-2060, 2182-2275, 2405-2435`; `harness.py:316-335`)
- **Implementation Summary**: LLM HTTP calls are single-shot without retry/backoff; `_handle_generate_stream` runs `/props`/`/models` probes and sequential 8s-timeout Node subprocesses while holding `get_story_lock`; `_story_locks`/`_SCRIPT_LOCKS`/`_SCENARIO_LOCKS` lazily insert locks into dicts.
- **Issue / Bug**: (1) No retry/backoff for transient 429/502/503/504 errors on one-shot calls, and `_stream_llm_turn` has no total stream wall-clock deadline (keepalive lines reset the 180s `readline` timeout indefinitely). (2) Holding `get_story_lock` across discovery HTTP probes (`L2015, L2027`) and sequential Node subprocesses (`3 * N` per turn) stalls concurrent story requests. (3) `_build_context_report` (`L1712`) calls `/tokenize` sequentially per section without short-circuiting on connection failure. (4) `DELETE /api/stories/<id>` (`L1646-1649`) pops `_story_locks` while another thread may wait to acquire it, and `_story_locks`/`_SCRIPT_LOCKS`/`_SCENARIO_LOCKS` leak entries on invalid/404 IDs. (5) `retry-cycle` (`L1422`) calls `int()` without validation (HTTP 500 on malformed body).
- **Severity**: Low
- **Suggested Fix**: Add bounded retries for idempotent one-shot calls and an overall stream deadline; move discovery probes outside `get_story_lock`; short-circuit `_count_tokens` on connection errors; use ref-counted/bounded lock maps without racing `pop()`; validate `retry-cycle` ints with HTTP 400.

- **Area / Feature**: Non-ASCII Memory Ranking & Pinned Story Card Budget Drops (`harness.py:1242-1280, 1324-1334`)
- **Implementation Summary**: `rank_memories` tokenizes text via `re.findall(r"[a-z0-9]{2,}", text.lower())`; `find_triggered_story_cards` skips any card whose entry exceeds `card_budget_tokens`.
- **Issue / Bug**: `_tokenize_words` strips all non-ASCII letters (accented names, CJK, Cyrillic), yielding `0.0` similarity on non-English stories. `find_triggered_story_cards` silently drops `is_pinned=True` cards if a single card exceeds `card_budget_tokens` and omits `World Lore:\n` framing from token accounting.
- **Severity**: Low
- **Suggested Fix**: Use Unicode-aware tokenization (`[^\W_]{2,}|[\u4e00-\u9fff]`), and reserve/trim oversized `is_pinned` cards rather than dropping them.

- **Area / Feature**: First-Person Conversion, Segment Kind Undo & Atomic Write Durability (`harness.py:70-92, 118-154, 338-363, 2795-2803`; `server.py:1595-1606`)
- **Implementation Summary**: `_convert_first_person_to_second` applies regex substitutions outside double quotes; `PATCH /segments/<id>` pushes undo only when `"text"` is present; `_atomic_write_text` writes a temp file and calls `os.replace`.
- **Issue / Bug**: (1) `"Mine is..."`/`"Myself, I..."` produces `"You yours is..."`/`"You yourself, you..."`, single-quoted speech is not skipped, Roman numeral `I` (`"Henry I"`) becomes `"Henry you"`, and `third_person=True` `do` mode leaves `I'm`/`my`/`me` unconverted. (2) `PATCH /segments/<id>` (`server.py:1602-1605`) mutates `kind` without `push_undo_snapshot` and accepts empty `text`. (3) `_atomic_write_text` omits `os.fsync`, and `load_story` masks corrupt JSON as `None` (404).
- **Severity**: Low
- **Suggested Fix**: Handle `^yours`/`^yourself`, single quotes, and `third_person` contractions/pronouns in `format_player_text`; push undo on `kind`-only edits and reject empty segment text; `os.fsync` temp files before `os.replace` and surface corrupt JSON distinctly from 404.

---

## Test Suite Audit

_Baseline run: `python3 -m unittest test_harness.py` -> 50 tests passed in 25.21s (`1.10s` CPU time; 3 unclosed `HTTPError` `ResourceWarning`s during `tempfile.py` cleanup)._

### Critical

- **Area / Test File**: Upstream Streaming LLM Errors & Malformed SSE (`test_harness.py:202-262, 2123-2379`; `server.py:2182-2268`)
- **Current State**: Streaming tests only exercise HTTP `200` happy-path streams, client disconnect/reattach, and `/stop` cancellation.
- **Issue / Gap**: Zero coverage for `_stream_llm_turn` failure and malformed-stream paths: upstream HTTP `429`/`500` responses, connection refused / socket timeout / mid-stream socket drops (verifying `event: error`, `_is_story_generating` reset, and no partial AI segment saved), malformed `data:` JSON, empty `choices`, `delta.content: null`, and EOF without `data: [DONE]`.
- **Severity**: Critical
- **Suggested Fix**: Add mock-LLM tests returning `429`/`500`, closing sockets mid-stream, refusing connections, and emitting malformed JSON / empty `choices` / `content: null` / missing `[DONE]`, asserting `event: error` or `done` and clean `_generation_jobs` state.

---

### High

- **Area / Test File**: Tautological & Weak Assertions in `test_core_engine_high_fixes` (`test_harness.py:2720-2736, 2941-2950`)
- **Current State**: `L2941-2950` creates `tiny_story` with `ai_instructions="Custom GM rules."` and asserts `DEFAULT_AI_INSTRUCTIONS` is absent from `tiny_plan`; `L2720-2736` asserts `len(comm_ids) <= 1` after community script reconciliation.
- **Issue / Gap**: Both are false positives: `DEFAULT_AI_INSTRUCTIONS` is never present when custom `ai_instructions` are set (so dropping `"Custom GM rules."` under tight budget is never verified), and `len(comm_ids) <= 1` passes if `comm_ids == []` or if upgrade to `community-inner-self-ac` silently failed.
- **Severity**: High
- **Suggested Fix**: Assert `"Custom GM rules." not in tiny_plan["messages"][0]["content"]` at `L2950` and `self.assertEqual(comm_ids, ["community-inner-self-ac"])` at `L2736`.

- **Area / Test File**: Mock LLM Drift & Missing `do_GET` / Path Validation (`test_harness.py:205-224, 485-499, 740-758, 926-946, 1039-1052, 1205-1221, 1437-1457, 1624-1646, 2134-2165, 2253-2291`)
- **Current State**: 10 of 13 duplicated inline `Mock*LLM` handlers implement only `do_POST` (omitting `do_GET`), ignore `self.path`, and emit single-chunk `data: {...}\n\n` frames using only `delta.reasoning_content` and `delta.content`.
- **Issue / Gap**: `GET /props`, `GET /slots`, and `GET /v1/models` probes hit `501` (producing the 3 unclosed `HTTPError` `ResourceWarning`s) and are silently swallowed, masking routing bugs and leaving `/tokenize`, `/slots`, `delta.reasoning` (OpenRouter/vLLM), `: OPENROUTER PROCESSING` keepalives, `usage`-only trailing chunks, and split TCP/CRLF SSE lines untested.
- **Severity**: High
- **Suggested Fix**: Replace the 13 inline handlers with 1–2 reusable parameterized `MockLLMServer` fixtures implementing `GET /health`, `/v1/models`, `/props`, `/slots`, `POST /tokenize`, strict `/v1/chat/completions` routing (`404` otherwise), and provider SSE quirks (`delta.reasoning`, keepalives, split chunks).

- **Area / Test File**: Cloud Thinking Branch Bypassed (`test_harness.py:2025-2094`; `server.py:2279-2307`)
- **Current State**: `test_cloud_api_thinking_payloads_and_levels` calls private `server._build_chat_payload` and `server._resolve_supported_effort` directly with static dicts.
- **Issue / Gap**: Bypasses `_run_generation_job`, leaving cloud `upstream_max_tokens = thinking_max_tokens + max_tokens` (and `None` when unlimited) plus client-side `max_content_tokens` cutoff completely untested end-to-end.
- **Severity**: High
- **Suggested Fix**: Exercise OpenAI/OpenRouter thinking via `POST /api/llm/config` (`provider_type="openai_compat"`) + `POST /api/stories/<id>/generate` against a mock cloud server capturing wire payloads.

- **Area / Test File**: Non-Streaming LLM Errors & Generation Job Lifecycle (`test_harness.py:737-787, 1038-1072, 2240-2379, 3075-3118`; `server.py:1114-1130, 1431-1436, 1753-1767, 1914-1922, 1998-2007, 2329-2390, 2405-2435, 2655-2707`)
- **Current State**: `/cards/generate` and `_run_memory_maintenance` only test `200` success; `ScenarioTagsTest` monkeypatches `_call_llm_oneshot` out; `/generate/stream` and `/stop` are only tested mid-stream.
- **Issue / Gap**: Untested error/edge paths: `_call_llm_oneshot` on `500` or `content: null`; `/summarize` (`503`/`400`), `/cards/generate` (`502`/`400`), and `_run_memory_maintenance` partial-failure preservation; idle `GET /generate/stream` (`done` fallback / `404` / `include_recent_finished`), idle `POST /stop` (`stopped: False`), `<100`-char `continue-ai` early `/stop`, and `retry=True` + upstream `500` + `/undo` recovery.
- **Severity**: High
- **Suggested Fix**: Add direct `_call_llm_oneshot` failure tests, error-status tests for `/summarize` and `/cards/generate`, partial-failure memory maintenance tests, and idle/rollback job lifecycle tests.

- **Area / Test File**: Reasoning Separation, `finish_reason="length"`, & `raw_model_output` (`test_harness.py:2123-2238, 3046-3050`; `server.py:2147, 2240-2258, 2332-2397, 2551`)
- **Current State**: Tests cover `delta.reasoning_content` streaming with `max_tokens=3` and closed `<think>...</think>` stripping in tag parsing.
- **Issue / Gap**: Zero coverage for `delta.reasoning` fallback, reasoning-only turns (`content` empty/`null` -> no `ai` segment appended), `finish_reason == "length"` triggering `trim_incomplete_sentence`, `raw_model_output=True` bypassing trimming and sentence dedup, and unclosed `<think>` tags.
- **Severity**: High
- **Suggested Fix**: Add SSE tests covering `delta.reasoning`, reasoning-only/empty-content responses, `finish_reason="length"` trimming, `raw_model_output=True` bypass, and unclosed `<think>` tag parsing.

- **Area / Test File**: Script Hooks (`output`/`guide`/`append` `stop=True`, Chaining) & `script_runner.py` Error Paths (`test_harness.py:399-519, 1529-1719, 2381-2393, 2646-2655`; `harness.py:1532-1639`; `script_runner.py:183-231, 333-498`; `server.py:1817-1827, 1968-1973, 2350-2353`)
- **Current State**: `stop=True` is only tested on `mode="do"` `input` and `context` hooks; `script_runner.py` is only tested for host-escape probes and `MAX_STDOUT_BYTES`.
- **Issue / Gap**: Untested paths: `stop=True` in `output` hook (where `server.py:2350-2353` currently ignores `out_res["stop"]`), `guide`, and `/append`; multi-script chaining (order, disabled skip, `stop=True` short-circuit, `storyCards` handoff); JS `vm` timeout / `subprocess.TimeoutExpired`; syntax/runtime exceptions in `library` vs `hook` (`script_logs` 60-entry cap); `MAX_STDIN_BYTES` (`8 MB`); invalid stdout JSON; and `addStoryCard`/`updateStoryCard`/`removeStoryCard` error branches.
- **Severity**: High
- **Suggested Fix**: Add unit tests for `script_runner.run_js_hook` (timeouts, throws, `>8 MB` input, bad stdout JSON, card API bounds) and `run_story_scripts` multi-script chaining + `output`/`guide`/`append` `stop=True`.

- **Area / Test File**: `build_context_plan` Budget Overflow & Required Truncation (`test_harness.py:578-627, 2432-2468, 2941-2950`; `harness.py:1490-1494, 1657-1724, 1783-1799`)
- **Current State**: Truncation tests cover `story_summary`, `world_description`, and the tautological `tiny_story` check.
- **Issue / Gap**: Partial truncation + warning generation for `authors_note`, `plot_essentials`, and `ai_instructions`, severe overflow (`reserved_req > req_cap` / `req_used_tokens > prompt_budget` with `dynamic_budget == 0`), and `script_state["memory"]["authorsNote"]` override are untested.
- **Severity**: High
- **Suggested Fix**: Add targeted `build_context_plan` tests triggering partial truncation on each required section, a `reserved_req > req_cap` overflow case, and a `script_state["memory"]["authorsNote"]` override check.

- **Area / Test File**: Leaking Module-Level Caches, Locks, Job Registries & `TAG_LIBRARY_PATH` (`test_harness.py:95-117, 1285-1377, 1795-2023, 2499-2599, 3122-3136`; `server.py:91, 96-102, 376-412`; `harness.py:26-29, 316-317`)
- **Current State**: `TestServerAPI` and `QuickWinsTests` do not call `server._clear_llm_caches()`, do not clear `_generation_jobs`/`_story_locks`/`_maintenance_inflight`/`_SCRIPT_LOCKS`/`_SCENARIO_LOCKS`, and do not isolate `harness.TAG_LIBRARY_PATH` or `server.LOGS_DIR`. Individual tests clear only 0–5 of the 7 LLM caches.
- **Issue / Gap**: Cached models/capabilities and finished `_generation_jobs` (120s TTL) leak across tests on reused ephemeral ports or mid-test failures, and tag-library writes can mutate the real workspace `tag_library.json`.
- **Severity**: High
- **Suggested Fix**: Extract a shared isolation mixin/base `TestCase` that patches all paths (`STORIES_DIR`, `SCENARIOS_DIR`, `SCRIPTS_DIR`, `TAG_LIBRARY_PATH`, `LOGS_DIR`), calls `server._clear_llm_caches()`, and resets `_generation_jobs` and lock dicts in `setUp` and `tearDown`.

- **Area / Test File**: `HTTPServer.shutdown()` Polling Overhead (`test_harness.py:105-112`, plus 16 per-test `Mock*LLM` `ThreadingHTTPServer`s)
- **Current State**: Every `TestServerAPI` test (40 tests) starts/stops a fresh `ThreadingHTTPServer` with default `serve_forever(poll_interval=0.5)`, and 14 tests also start/stop a `Mock*LLM` server.
- **Issue / Gap**: Over 22s of the 25.2s runtime is idle sleep inside `socketserver.BaseServer.shutdown()` (`1.10s` actual CPU time), slowing local iteration and CI.
- **Severity**: High
- **Suggested Fix**: Pass `poll_interval=0.01` to all test `serve_forever()` calls (immediate ~20s speedup), or reuse a class-level `RPGHTTPServer` with per-test temp-dir swapping.

- **Area / Test File**: Timing-Dependent Race in Disconnect/Resume & `/stop` Test (`test_harness.py:2240-2379`)
- **Current State**: `MockSlowLLMHandler` sleeps `0.12s` per chunk (5 chunks = `0.6s`) while the test disconnects, polls `generating == True`, checks `409 Conflict`, and tests `/stop` by asserting only `"Extra chunk 14."` is absent.
- **Issue / Gap**: Under CPU contention, the 5 chunks can finish before the `GET`/`409` assertions (flaky `200` instead of `409`), and checking only `"Extra chunk 14."` allows chunks `0..13` to leak after `/stop`.
- **Severity**: High
- **Suggested Fix**: Replace `time.sleep(0.12)` with `threading.Event` gates synchronizing chunk emission with the disconnect/`409`/`/stop` assertions, and verify early termination strictly.

---

### Medium

- **Area / Test File**: Incomplete Assertions Across LLM Integration Tests (`test_harness.py:737-787, 1038-1072, 1434-1527, 1857-1917, 2123-2238, 2952-2964`)
- **Current State**: Several mock-LLM tests assert only surface outputs without verifying request contracts or persisted state.
- **Issue / Gap**: (a) `test_thinking_and_output_independent_limits_single_turn` (`L2123`) never verifies the persisted story segment via `GET /api/stories/<id>` or chunks `>16` chars (`len//4` token branch); (b) `test_generate_story_card_entry_mock_llm` (`L1038`) never inspects the mock request body/path or `stream=False`; (c) `test_memory_maintenance_mock_llm` (`L737`) never asserts `start_idx`/`end_idx` (`0..6`, `6..12`) or `stream=False`; (d) `test_inline_continue_anchor_overlap_and_merge` (`L1434`) sends an 81-char single chunk (below the 100-char flush threshold at `server.py:2250`) and discards `raw_sse`; (e) `test_cloud_model_max_context_from_v1_models` (`L1857`) leaves `provider_type="auto"` and never selects `openrouter/model-b` (`top_provider.context_length`); (f) `mem_stop` (`L2952`) lacks a positive `stop=False` control proving `uses` increments to `1`.
- **Severity**: Medium
- **Suggested Fix**: Tighten each test to assert request payloads (`path`, `stream`, `messages`), persisted story state, >100-char multi-chunk SSE output, `provider_type="openai_compat"` + `top_provider.context_length`, and a positive `uses == 1` control.

- **Area / Test File**: Overly Brittle Prompt-Prose & Private-Helper Coupling (`test_harness.py:748, 887-888, 972, 1920-1927, 2025-2094, 2109-2121, 2447, 2849-2851, 3046-3067, 3192-3263`)
- **Current State**: Mocks branch on exact prompt phrases (`"Compress RPG events"` at `L748`), and tests assert exact internal prompt prose (`"## Response Budget"`, `"~200 tokens (~150 words)"`, warning wording) and directly inspect private functions/dicts (`_build_chat_payload`, `_run_memory_maintenance`, all 7 `_discovered_*` cache dicts).
- **Issue / Gap**: Benign prompt rewording or internal refactoring breaks tests even when external harness behavior is unchanged.
- **Severity**: Medium
- **Suggested Fix**: Route mocks by call order or role rather than exact prompt strings, test behavior through public HTTP endpoints where possible, and assert semantic invariants (payload keys, role ordering, numeric bounds, warning presence) instead of verbatim prose.

- **Area / Test File**: Unjoined Background Threads & `127.0.0.1:1` Timeout Race (`test_harness.py:107-117, 2601-2636`; `server.py:685-733, 2087-2103, 2614-2623`)
- **Current State**: `TestServerAPI.tearDown()` does not join `self.thread`, mock server threads, or active `_run_generation_job` / `_run_memory_maintenance` daemon threads before restoring `STORIES_DIR`; `test_start_llm_server_no_deadlock` (`L2623-2627`) connects to `http://127.0.0.1:1` with a 3s join timeout.
- **Issue / Gap**: Mid-test failures can leave daemon threads writing into restored production paths or mutated globals; if port `1` drops packets instead of immediately returning `ECONNREFUSED`, `check_llm_status()` blocks past the 3s join.
- **Severity**: Medium
- **Suggested Fix**: Join server threads (`timeout=2.0`) and drain active `_generation_jobs`/`_maintenance_inflight` in `tearDown` before restoring paths; in `test_start_llm_server_no_deadlock`, mock `_safe_urlopen` to raise `ConnectionRefusedError` immediately.

- **Area / Test File**: Missing Edge-Case Coverage in Memory Ranking, Context Splicing, Overlap/Continuation & Undo/Retry (`test_harness.py:580-672, 993-1010, 1163-1169, 1381-1418, 2771-2799, 3138-3176`; `harness.py:1062-1280, 1345-1408, 1962-2035`)
- **Current State**: Happy paths are tested for `rank_memories`, context scripts, overlap stripping, continuation joining, and undo/retry-cycle.
- **Issue / Gap**: Untested branches: `rank_memories` empty/short query fallback, `created_at` tie-break, and `dropped_memories` budget warning; `context` script clearing `Plot Essentials` to `""`, multi-turn mid-history edit collapse, and `ok=False` fallback; `_strip_suffix_prefix_overlap` all-overlap & mid-word guards and `min_k`/`min_chars` thresholds; `join_ai_continuation` punctuation/em-dash/unclosed-quote rules; `trim_incomplete_sentence` `len // 4` guard; `undo_story` empty-stack fallback, 25-entry stack cap + `redo_stack` clear, and `cycle_retry_variant` explicit `variant_idx` / wrap-around / non-AI no-op.
- **Severity**: Medium
- **Suggested Fix**: Add focused pure-Python unit tests in `TestHarness` covering each guard, threshold, and state-transition branch.

- **Area / Test File**: Monolithic Mega-Test & Minimal Runner / CI Setup (`test_harness.py:2674-3000`, `package.json:7-14`, repo root)
- **Current State**: `test_core_engine_high_fixes` packs 14 unrelated checks (including duplicate `erase_to_here` checks at `L2768` and `L2873`) into 327 lines inside `TestServerAPI`; `package.json` hardcodes `python3 -m unittest -v test_harness.py`; Playwright is in `optionalDependencies` with no tests; no `.github/workflows/` CI exists.
- **Issue / Gap**: One early failure in `test_core_engine_high_fixes` aborts 13 other checks while paying HTTP server overhead for pure unit tests; new `test_*.py` files and JS syntax (`aidungeon_importer.mjs`, `static/app.js`) are skipped by `npm test`, and PRs have no automated CI gate.
- **Severity**: Medium
- **Suggested Fix**: Split `test_core_engine_high_fixes` into focused `TestHarness` unit tests (keeping only static HTTP checks in `TestServerAPI`), remove the duplicate `erase_to_here` check, switch `npm test` to `python3 -m unittest discover -v -p "test_*.py"`, add `node --check`, and add a `.github/workflows/ci.yml`.

---

### Low

- **Area / Test File**: Sandbox Escape Test Swallowing Errors & Unguarded Node Subprocess Dependency (`test_harness.py:399-519, 1529-1719, 2381-2393, 2646-2655`; `script_runner.py:427-436`)
- **Current State**: `test_script_sandbox_blocks_host_escape` (`L2381`) accepts `res.get("text") in ("undefined", "blocked", "seed")`; ~20+ unit test calls spawn real `node --permission` subprocesses without checking Node availability/version.
- **Issue / Gap**: Allowing `"seed"` passes silently if a probe fails due to an unrelated JS/runner error (`ok=False`) rather than confirming sandbox neutralization; environments without Node >= 20 fail obscurely instead of skipping/reporting clearly.
- **Severity**: Low
- **Suggested Fix**: Assert exact `ok` status and sandbox/TypeError output per probe (never matching `"seed"` blindly), gate Node integration tests with `@unittest.skipUnless` checking `node --permission`, and mock `run_js_hook` for pure Python context-plumbing tests.

---

## Community Script Compatibility & Auto-Attach Follow-ups

Verified 8 scripts in `data/scripts/` via Node `vm` (5-turn stress test) and live LLM (`gemma-4-26b-a4b-qat`, 2 turns/script, `enable_thinking: false`): `community-inner-self`, `community-inner-self-ac`, `community-auto-cards`, `community-living-characters`, `community-sce`, `community-toolbox`, `community-lola-ac`, `community-mms-v5` (`v5.6.4`).

- [ ] **Surface `state.message` notifications in the UI**
  - **Locations:** `harness.py` (`run_story_scripts`); `server.py`; `static/app.js`
  - **Issue:** Scripts such as `Auto-Cards` and `Toolbox` write user-facing alerts to `state.message`, which is preserved in state but never displayed in the frontend.
- [ ] **Read `state.memory.backMemory` / `instructions` and preserve full card metadata**
  - **Locations:** `harness.py:1588-1606`; `script_runner.py:156-179, 239-247, 315-318`
  - **Issue:** `_effective_*` only reads `context`, `authorsNote`, and `frontMemory`; `serializeCompatCard` drops custom card fields; `updateStoryCard` object patches ignore `isPinned`/`useForCharacterCreation`; `finish()` only honors return objects whose keys are strictly `{text, stop}`.
- [ ] **Investigate `True Automatic Stats` error inside `community-mms-v5`**
  - **Issue:** With `Diagnostics: true` and `Enable All: true`, `True Automatic Stats` logs a caught `Cannot read properties of undefined (reading 'toLowerCase')` on `input`/`output` (16/17 other bundled sub-scripts run clean).
- [ ] **Auto-attach scripts to scenarios & add frontend controls**
  - **Notes:** Current `data/ai_dungeon.db` scenarios have empty `builtin_script` / `attached_scripts` despite orphaned config cards and references. Use tiered matching (config card titles → explicit text → structured tags like `(IS🎭)`/`[IS 🎭]`, skipping bare `🎭` due to decorative false positives, respecting `removed` exclusions and `disabled by default` → `enabled: false`). Avoid attaching `community-mms-v5` alongside `community-inner-self*`, `community-living-characters`, or `community-sce` (already bundled).
  - **Unbundled references:** `World Calendar` (`73b29ae1b4`; upstream: `wertyqazx/ai-dungeon-world-calendar`, custom progression system is scenario-specific) and `Living Thread` (`dc2e018bd8`, no public GitHub repo found).
