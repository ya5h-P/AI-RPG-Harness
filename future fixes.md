# Full Application Audit — AI RPG Harness

- **Date:** 2026-12-03
- **Scope:** `server.py`, `harness.py`, `script_runner.py`, `aidungeon_importer.mjs`, `start.sh`, `test_harness.py`, `static/index.html`, `static/style.css`, `static/app.js`
- **Baseline Tests:** `python3 -m unittest test_harness.py` — **30/30 passed** (16.547s)
- **DOM Hygiene Note:** No frontend XSS vulnerabilities were found; `static/app.js` renders user/model strings via `textContent` and `createElement`.

---

## Critical

### Backend, Security & Core Engine

- [x] **Arbitrary OS command execution (RCE) via Node `vm` sandbox escape + localhost CSRF**
  - **Locations:** `script_runner.py:8, 175-220`; `server.py:642-649, 839-852`
  - **Issue:** `run_js_hook()` executes untrusted JS using Node's `node:vm` (`vm.createContext()` / `vm.runInContext()`), which is not a security boundary. Host-realm objects/functions (`sandboxConsole`, `addStoryCard`, `updateStoryCard`, `removeStoryCard`, `initState`, `storyCards`, etc.) allow `.constructor.constructor` traversal to `Function` and `process` / `require('child_process')`. `POST /api/scripts/test` is unauthenticated, and `_read_json_body()` does not enforce `Content-Type: application/json` or `Origin`/`Host`, enabling RCE from any visited website via CORS simple `POST` (and direct network RCE when `--tailscale` or `HOST=0.0.0.0` is used at `server.py:1988-2007`).
  - **Fix:** Replace `node:vm` with a real isolate (QuickJS/WASM, `isolated-vm`, or locked-down Deno/containerized worker), enforce `Content-Type: application/json` + `Origin`/`Host` checks on state-changing routes, and require bearer/session auth when bound beyond loopback.

- [x] **Concurrent file write races & corruption on fixed `.json.tmp` paths**
  - **Locations:** `harness.py:271-276, 1793-1800, 1952-1959, 2207-2214`; `server.py:805, 1045, 1064, 1106, 1155, 1828-1832, 1888-1962`
  - **Issue:** `_write_settings_doc`, `save_script`, `save_scenario`, and `save_story` all write to a fixed `path.with_suffix(".json.tmp")` before `os.replace`. Under `ThreadingHTTPServer`, settings/scenarios/scripts lack locks, concurrent writers interleave bytes or raise `FileNotFoundError`, and overlapping `_run_memory_maintenance(story_id)` daemon threads read `last_memory_bank_count` / `last_summarized_count` outside `get_story_lock`, run duplicate LLM calls, and append duplicate `MemoryItem` entries.
  - **Fix:** Use `tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp")` for atomic writes, add locks around settings/scenario/script read-modify-write paths, and track in-flight maintenance per `story_id` to prevent overlapping jobs.

- [x] **Prompt token budget overflows context window & wastes unused dynamic budget**
  - **Locations:** `harness.py:1398-1443, 1501-1514, 1628-1648, 1740`
  - **Issue:** `build_context_plan` reports `reserved_response_tokens: story.settings.max_tokens` (`harness.py:1740`) without subtracting `max_tokens` from `ctx_limit` when computing `req_cap` or `dynamic_budget`. `dynamic_budget = max(256, ctx_limit - req_used_tokens)` (`harness.py:1437`) invents up to 256 extra tokens past `ctx_limit` when required sections fill the window. `world_description` (`1508`), `guide_text` (`1628`), `retry_instructions` + `previous_draft` (`1632-1640`), and message headers are unbudgeted; `last_seg_text` is double-counted (`1410` and `1475-1481`); and unused `cards_budget` / `mem_budget` are never reclaimed by `history_budget` (`1440-1442`).
  - **Fix:** Compute `prompt_budget = max(256, ctx_limit - story.settings.max_tokens - overhead)`, count `last_seg_text` once, budget `world_desc`/`guide_text`/`retry_instructions`, clamp `dynamic_budget = max(0, prompt_budget - req_used_tokens)`, and roll unused card/memory tokens into `history_budget`.

### Frontend Logic & UX

- [x] **Settings drawer promises "All changes auto-save" but silently drops Story Card, Script, and Clear (`🗑`) edits**
  - **Locations:** `static/index.html:221, 238, 255, 267, 544-546`; `static/app.js:471-584, 605-626, 699-766, 774-787, 3445-3496, 3580-3589, 3690-3703, 3753-3758, 3924-3943`
  - **Issue:** Only the 8 Plot/Details inputs (`3924-3939`) and `#story-third-person` (`3941`) call `scheduleAdventureSave()` / `persistAdventureSettings()`. Adding/editing/deleting/pinning/AI-generating Story Cards, toggling Built-in Script, attaching/reordering/toggling/removing Scripts, installing community scripts in the drawer, creating a new reusable script for the story, and clicking `.clear-card-btn` (`🗑`, which sets `target.value = ""` without firing `input`/`change`) mutate `state.currentStory` in memory only and are silently lost on the next turn, Undo/Redo, story switch, or page reload.
  - **Fix:** Wire debounced `scheduleAdventureSave()` on Story Card text inputs and immediate `persistAdventureSettings()` on card add/delete/pin/AI-generate, all Script mutations, and `.clear-card-btn` clicks targeting story fields.

- [x] **Switching adventures or going Home mid-SSE stream corrupts active story state & DOM**
  - **Locations:** `static/app.js:2187-2232, 2427-2448, 2504-2715, 3240-3242`
  - **Issue:** Clicking Home (`btnHome`) only calls `setActiveView("home")` without calling `state.abortController?.abort()`. Opening Story B or deleting Story A mid-stream lets Story A's `user_segment`, `token`, `done`, and `catch` handlers mutate Story B's `state.currentStory` and `#story-feed` (or throw a `TypeError` if `state.currentStory` is `null`).
  - **Fix:** Abort `state.abortController` before switching/deleting stories or leaving Play view, capture `const streamStoryId = state.currentStory.id` at the start of `streamGenerate`, and guard all SSE/error/finally updates with `if (state.currentStory?.id !== streamStoryId) return;`.

- [x] **Auto-save debounce timer (`adventureSaveTimer`) & in-flight PATCHes overwrite another story on quick switch**
  - **Locations:** `static/app.js:2427-2448, 3798-3868`
  - **Issue:** `adventureSaveTimer` is scoped inside `wireEvents()` and never cleared or flushed on `loadStoryById` / `startStoryFromScenario` / `deleteStoryById`. Switching within 400ms (or having an in-flight PATCH resolve late) either PATCHes Story B with Story A's form inputs or overwrites `state.currentStory` with Story A's response.
  - **Fix:** Expose a `flushOrCancelPendingSave()` helper invoked before switching/creating/deleting stories, capture `const targetId = state.currentStory.id` before `await api(...)`, and only apply `data.story` if `state.currentStory?.id === targetId`.

---

## High

### Backend & Security

- [x] **SSRF & stored API key exfiltration via `/api/llm/models` and `/api/llm/config`**
  - **Locations:** `server.py:147-153, 314-325, 464-508, 804-837, 1705-1718`; `harness.py:380-385`
  - **Issue:** `POST /api/llm/models` and `POST /api/llm/config` automatically forward the stored `api_key` in `Authorization: Bearer` to any newly supplied `llm_url` when `api_key` and `clear_api_key` are omitted. `urllib.request.urlopen` also performs unvalidated requests with no scheme allowlist (`http`/`https`), redirect checks, or metadata-IP blocking (`169.254.169.254`), returning raw errors.
  - **Fix:** Never forward a stored `api_key` when `llm_url` origin (`scheme://host:port`) changes unless explicitly re-entered; restrict `llm_url` to `http`/`https` and block link-local/metadata IPs where appropriate.

- [x] **Permanent deadlock in `start_llm_server()`**
  - **Locations:** `server.py:250, 459, 563-565, 587-593`
  - **Issue:** Non-reentrant `_llm_lock` (`threading.Lock`) is held at `587` while calling `check_llm_status()` (`592`), which calls `_is_managed_proc_alive()` (`459`), which tries to acquire `_llm_lock` (`565`), permanently hanging all subsequent `/api/llm/status` and `/api/llm/start` requests.
  - **Fix:** Release `_llm_lock` before calling `check_llm_status()` (or switch `_llm_lock` to `threading.RLock()`).

- [x] **Unhandled `NameError` crash on `DELETE /api/settings`**
  - **Location:** `server.py:1188-1197`
  - **Issue:** `do_DELETE` contains a copy-pasted block from `do_PATCH` (`if parts == ["api", "settings"]:`) referencing undefined `body`.
  - **Fix:** Remove the broken `DELETE /api/settings` branch (or implement a proper reset-to-defaults handler without `body`).

- [x] **Script sandbox & request body memory exhaustion (DoS)**
  - **Locations:** `script_runner.py:12, 18-23, 218-220, 299-305`; `server.py:642-649`
  - **Issue:** `script_runner.py` spawns `node` with no `--max-old-space-size`, no cap on `logs` array, and unbounded `capture_output=True`; `_read_json_body()` reads arbitrary `Content-Length` into memory with no size limit.
  - **Fix:** Pass `--max-old-space-size=128` to Node, cap `logs`/stdout sizes, and enforce a max request body limit (e.g. 10 MB -> `413 Payload Too Large`) in `_read_json_body()`.

### Core Engine (`harness.py`)

- [x] **`resolve_context_limit` treats `max_context_limit < 1024` as 2,000,000**
  - **Location:** `harness.py:182-192`
  - **Issue:** Line `189` checks `if max_context_limit is not None and int(max_context_limit) >= 1024 else MAX_FALLBACK_CONTEXT_LENGTH`, so a smaller reported limit silently expands to `2_000_000`.
  - **Fix:** Use `int(max_context_limit)` whenever `max_context_limit is not None and int(max_context_limit) > 0`.

- [x] **Character Creator `quickstart=True` leaves `${character.name}` / `${character.gender}` unsubstituted in `world_description`**
  - **Location:** `harness.py:2361-2377`
  - **Issue:** `world_desc = apply_placeholders(raw_opening, answers).strip()` (`2363`) runs before `if quickstart:` sets `answers["character.name"]` and `answers["character.gender"]` (`2365-2369`).
  - **Fix:** Populate `quickstart` defaults before computing `world_desc`.

- [x] **Multiple Choice child nodes overwrite inherited `story_cards` & bypass community script deduplication**
  - **Location:** `harness.py:2300-2357`
  - **Issue:** Child node `story_cards` replace all root/parent `eff_cards_raw` (`2345-2346`), and `enable_inner_self` / `enable_auto_cards` deduplication runs (`2300-2324`) before choice-node `attached_scripts` are appended (`2352-2357`, which also lacks the 10-script cap).
  - **Fix:** Merge choice-node `story_cards` into `eff_cards_raw` (deduplicating), enforce the 10-script cap, and run community script reconciliation after resolving choice-node scripts.

- [x] **Undo / Redo / Erase / Erase-to-Here desync `last_summarized_count`, `last_memory_bank_count`, and `memories`**
  - **Location:** `harness.py:1110-1140, 1165-1177`
  - **Issue:** Undoing or erasing segments never adjusts `last_summarized_count`, `last_memory_bank_count`, or `story.memories`, stalling future summarization/memory extraction and leaving memories from erased segments (`end_idx > len(story.segments)`) active.
  - **Fix:** Clamp `last_summarized_count` / `last_memory_bank_count` (or snapshot them in undo/redo) and prune memories whose `end_idx > len(story.segments)`.

- [x] **Context scripts duplicate `Plot Essentials` and flatten multi-turn history roles**
  - **Location:** `harness.py:1651-1682`
  - **Issue:** `full_ctx` prepends `mem_prefix = used_plot + "\n\n"` even though `used_plot` is already in `messages[0]`. When a context script modifies `full_ctx` (non-wholesale), lines `1678-1681` keep `messages[0]` and dump all history into one `user` message.
  - **Fix:** Strip `mem_prefix` back out (or update `messages[0]`'s Plot Essentials section) and preserve `user`/`assistant` turn boundaries unless wholesale replacement occurred.

- [x] **`load_story`, `load_scenario`, `load_script`, and `from_dict` crash on corrupt JSON or explicit `null` fields**
  - **Locations:** `harness.py:165, 232, 239-245, 460-462, 694, 788-791, 802, 1267, 1905-1911, 2019-2025, 2217-2222`
  - **Issue:** `load_*` functions do not catch `JSONDecodeError`, `KeyError`, `TypeError`, or `_safe_id` `ValueError` (one corrupt attached script breaks every turn of stories referencing it). `from_dict` methods raise `TypeError` when JSON keys are explicitly `null`.
  - **Fix:** Handle corrupt/invalid files gracefully in `load_*` and guard against `None` in `from_dict` (`data.get("x") if data.get("x") is not None else default`, `data.get("list") or []`).

- [x] **`find_triggered_story_cards` `dropped_cards` compares mismatched scan windows**
  - **Locations:** `harness.py:1060-1061, 1445-1447`
  - **Issue:** Unbounded check scans `scan_segments=4`, while budgeted check expands `scan_segments` to `cards_budget // 100` when `cards_budget > 500`, making `dropped_cards` inaccurate.
  - **Fix:** Pass the same `scan_segments` to both calls or return `(selected, dropped_count)` from one call.

### Frontend UI, UX & Features

- [x] **CSS cascade bug breaks mobile (`<=720px`) Home layout**
  - **Location:** `static/style.css:2708-2737` vs `2740-2801`
  - **Issue:** Base desktop `.home-view`, `.home-toolbar`, `.home-tabs`, `.home-tab`, `.home-actions`, and `.home-grid` rules appear *after* `@media (max-width: 720px)` with equal specificity, overriding all mobile Home rules.
  - **Fix:** Move the base `.home-*` styles above `@media (max-width: 720px)`.

- [x] **`.error-banner` and `.script-message-banner` overflow horizontally on `< 820px` viewports**
  - **Location:** `static/style.css:798-808, 1724-1735`
  - **Issue:** Combining `width: 100%` with `margin: 0 24px 8px` makes the outer box 48px wider than the stage/viewport, clipping left/right edges on mobile.
  - **Fix:** Use `width: calc(100% - 48px); max-width: 772px; margin: 0 auto 8px;` (and `calc(100% - 24px)` on `<=720px`).

- [x] **`.chip-btn.active` has no CSS styling**
  - **Locations:** `static/style.css:1243-1258`; `static/index.html:738-739`; `static/app.js:1934, 2399-2400`
  - **Issue:** Context Viewer mode tabs (`#btn-context-next`, `#btn-context-last`) and Character Creator gender presets toggle `.active` on `.chip-btn`, but no `.chip-btn.active` rule exists.
  - **Fix:** Add `.chip-btn.active { border-color: var(--accent); color: var(--accent-strong); background: rgba(217, 155, 82, 0.14); }`.

- [x] **Global `#error-banner` is invisible on Home view and covered by the mobile Settings drawer**
  - **Locations:** `static/index.html:95`; `static/app.js:256-264, 3368, 4052, 4085-4087`
  - **Issue:** `#error-banner` lives inside `#stage-view` (`.hidden` on Home), so Home/startup/Play Setup errors are never displayed, and the full-width mobile drawer (`z-index: 20`) covers it.
  - **Fix:** Move `#error-banner` (or add a fixed toast/alert banner with high `z-index` and `role="alert"`) to `.app-shell` outside `#stage-view`.

- [x] **Destructive Delete & Card Import overwrite actions have no confirmation**
  - **Locations:** `static/app.js:1305-1308, 1605-1612, 2439-2448, 3420-3438`
  - **Issue:** Adventure Delete, Scenario Delete, and Story Card JSON Import (which replaces all existing cards) execute immediately without confirmation or undo.
  - **Fix:** Add confirmation before deleting adventures/scenarios or overwriting non-empty Story Cards on import.

- [x] **Pinch-to-zoom is globally disabled (WCAG 1.4.4 violation)**
  - **Locations:** `static/index.html:7`; `static/app.js:3-16`
  - **Issue:** `maximum-scale=1.0, user-scalable=no` plus global `gesture*` and multi-touch `touchstart`/`touchmove` `preventDefault()` listeners block accessibility zoom on mobile.
  - **Fix:** Remove `maximum-scale=1.0, user-scalable=no` and the global pinch-blocking listeners.

- [x] **No `Escape` key support to close modals, drawer, or inline bars**
  - **Location:** `static/app.js:3145-3159`
  - **Issue:** Pressing `Escape` does not dismiss any of the 6 modals, `#drawer-settings`, `#retry-changes-bar`, or inline segment edit mode.
  - **Fix:** Handle `Escape` globally to close the topmost open modal/drawer/bar.

- [x] **`setMode()` / `updateModeUI()` never calls `updateControlsState()`, desyncing `+ Add` in `guide` mode**
  - **Locations:** `static/app.js:278-299, 314`; `server.py:1370`
  - **Issue:** Switching to `Guide` leaves `#btn-add-only` enabled (sending `mode: "guide"` to `/append`, returning HTTP 400); switching back from `Guide` after a turn can leave `#btn-add-only` stuck disabled.
  - **Fix:** Call `updateControlsState()` at the end of `updateModeUI()` or `setMode()`.

- [x] **Imported scenarios populate `#scenario-modal` without opening it + shallow-copy choices & null-deref**
  - **Location:** `static/app.js:3603-3629`
  - **Issue:** `applyImportedScenarioToEditor(sc)` hides `#import-modal` and populates `#scenario-modal` fields, but never calls `openScenarioModal()`. It also shallow-copies `sc.choices` (mutating nested sub-choices in `state.scenarios` on Cancel) and reads `sc.story_cards.length` without a null guard.
  - **Fix:** Call `loadScenarioIntoEditor(sc)` + `openScenarioModal()` and guard `(sc.story_cards || []).length`.

- [x] **Rapid Undo / Redo / Erase / Delete-Segment / Retry-Cycle clicks lack concurrency locks & error handling**
  - **Locations:** `static/app.js:871-883, 917-936, 965, 977, 1091-1093, 2450-2478, 3164-3173, 3205-3225`
  - **Issue:** Concurrent POST mutations resolve out of order, `delBtn`/`eraseBtn` don't check `state.isGenerating`, and missing `try/catch` blocks produce unhandled promise rejections.
  - **Fix:** Add an in-flight mutation guard (`state.isMutating`), check `state.currentStory?.id === targetId`, and wrap handlers in `try/catch` calling `showError(err.message)`.

- [x] **Endpoint modal: `epClearKeyFlag` not reset when typing a new key, and stale `epModelInput` persists across Base URI edits**
  - **Locations:** `static/app.js:3952-3957, 3974-3981, 4009-4016`; `harness.py:380-385`
  - **Issue:** Typing a new API key after clicking "Clear" leaves `epClearKeyFlag = true`, causing `harness.py:380` to clear the new key on Save; changing Base URI leaves the previous endpoint's hidden `epModelInput` value intact.
  - **Fix:** Reset `epClearKeyFlag = false` on `epKeyInput` `input` when non-empty, and clear `epModelInput.value` / reset `#ep-model-static` on `epUrlInput` `input`.

- [x] **SSE client edge cases: un-flushed tail buffer, stale state on SSE `error`, and Stop/Abort race with server save**
  - **Locations:** `static/app.js:2650-2689`; `server.py:1622-1625, 1769-1844`
  - **Issue:** `decoder.decode()` (final flush) and trailing `buffer` lines without `\n` are ignored at EOF; SSE `error` after `user_segment`/`story_sync` leaves client `undo_stack` stale; `AbortError` immediately `GET`s the story before the server detects `BrokenPipeError` and persists partial text.
  - **Fix:** Flush `decoder.decode()` + remaining `buffer` on EOF, sync story state on SSE `error`, and retain/re-sync partial text after abort settles.

---

## Medium

### Backend, Importer & Core Engine

- [ ] **Static file path traversal prefix-check bypass**
  - **Location:** `server.py:663-670`
  - **Issue:** `str(target).startswith(str(STATIC_DIR.resolve()))` lacks a trailing separator (matches sibling directories starting with `static`, e.g., `static_backup/`).
  - **Fix:** Use `target.is_relative_to(STATIC_DIR.resolve())`.

- [ ] **Unhandled `ValueError` / `AttributeError` on malformed IDs, non-dict JSON bodies, and bad ints (500s)**
  - **Locations:** `server.py:642-649, 717, 733, 747, 777, 821, 989, 1018-1019, 1051, 1070, 1113, 1201, 1210, 1220`; `harness.py:1778-1782`
  - **Issue:** `_safe_id` strips characters and raises `ValueError` uncaught; `_read_json_body()` doesn't validate `Content-Length` ints or `isinstance(body, dict)`; `retry-cycle` calls unguarded `int(...)`.
  - **Fix:** Validate IDs against `^[A-Za-z0-9_-]+$` (400 on mismatch), validate JSON body types, and handle `ValueError`/`TypeError`.

- [ ] **Unsynchronized global LLM caches & incomplete invalidation**
  - **Locations:** `server.py:83-88, 156, 347, 351, 405-413, 473, 555-558, 807-809, 833`
  - **Issue:** Six global cache dicts/sets are mutated across threads without a lock; `POST /api/llm/config` omits clearing `_detected_llama_urls` and thinking caches; `POST /api/llm/models` bypasses `_cache_models_payload()`.
  - **Fix:** Guard caches with a lock, clear all six caches on config save, and use `_cache_models_payload()`.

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

- [ ] **Plaintext API keys saved in `settings.json` with default umask permissions**
  - **Locations:** `harness.py:271-276, 354-414`
  - **Issue:** Active and preset `api_key` values are written with default permissions (typically `0644`).
  - **Fix:** Set `0600` permissions on `settings.json` and its temp file.

- [ ] **`remove_repeated_leading_sentences` destroys `\n\n` paragraph breaks**
  - **Location:** `harness.py:977, 998`
  - **Issue:** Rejoining remaining sentences with `" ".join(sentences[idx:])` collapses all subsequent paragraph breaks into single spaces whenever any leading sentence is stripped.
  - **Fix:** Track character offsets of matched leading sentences and slice `text[cut_offset:].lstrip()`.

- [ ] **`erase_to_here` wipes `redo_stack` on no-op**
  - **Location:** `harness.py:1165-1177`
  - **Issue:** `push_undo_snapshot(story)` runs before checking `if erased <= 0:`, clearing `redo_stack` and potentially evicting the oldest undo entry on a no-op.
  - **Fix:** Compute `erased` and return `0` before pushing an undo snapshot.

- [ ] **`import_story_cards_aidungeon` drops pinned / character-creation cards with empty `keys`**
  - **Location:** `harness.py:1180-1209`
  - **Issue:** Rejects cards without `keys` even when `isPinned` or `useForCharacterCreation` is true; `export_story_cards_aidungeon` also omits `id`.
  - **Fix:** Allow empty `keys` when `isPinned` or `useForCharacterCreation` is true.

- [ ] **`build_context_plan` whitespace-only segment & budget-exhausted instruction fallbacks**
  - **Location:** `harness.py:1513, 1590-1616`
  - **Issue:** Whitespace-only segments cause `anchor_tail` to be extracted from the system prompt (`messages[-1]`); exhausting `ai_instructions` budget falls back to injecting `DEFAULT_AI_INSTRUCTIONS`.
  - **Fix:** Check `any(s.text.strip() for s in kept_segments)` before building an anchor, and only fall back to `DEFAULT_AI_INSTRUCTIONS` when `raw_instructions` is empty.

- [ ] **`format_player_text` pronoun & third-person `"do"` mode bugs**
  - **Location:** `harness.py:63-81, 95-128`
  - **Issue:** Omits `\bme\b` -> `"you"`, rewrites pronouns inside quoted dialogue, strips `"I"` from `"I'm ready"` in third-person `"do"` mode (`"Kael 'm ready."`), and strips outer quotes on multi-quote `"say"` inputs.
  - **Fix:** Add `\bme\b` (skipping quotes), add `(?!['’])` to the third-person pronoun regex, and only strip matching outer quotes in `"say"` mode when no internal unescaped quotes exist.

- [ ] **`import_aidungeon_json` & `apply_placeholders` fidelity gaps**
  - **Locations:** `harness.py:1970-1975, 2142-2196, 2393-2395, 2453`
  - **Issue:** `import_aidungeon_json` drops `character_name`, `builtin_script`, `attached_scripts`, `adv.get("storyCards")`, and `sc_obj.get("choices")`; `apply_placeholders` turns `None` into `"None"` and skips `card.description` / `scenario.description`.
  - **Fix:** Map the extra scenario/adventure fields on import, guard `answers[key] is not None`, and apply placeholders to `card.description` and `scenario.description`.

### Frontend UI, UX & Features

- [ ] **Topbar `#story-title` and Settings `#story-details-title` desync**
  - **Locations:** `static/app.js:3227-3238, 3832`
  - **Issue:** Renaming via `#story-title` never updates `els.storyDetailsTitle.value`, so the next `persistAdventureSettings()` reverts the title to the old value. Also lacks `try/catch`.
  - **Fix:** Sync `els.storyDetailsTitle.value = data.story.title || ""` and wrap in `try/catch`.

- [ ] **Async race conditions in `btnAutoSummarize` and `openContextViewer`**
  - **Locations:** `static/app.js:2394-2419, 3715-3734`
  - **Issue:** Switching stories while Auto-Summarize runs overwrites the new story; rapidly toggling `Next Turn` / `Last Generation` in Context Viewer lets slower responses overwrite the active tab.
  - **Fix:** Guard `btnAutoSummarize` by `targetId` (and disable during generation) and add a monotonic request token to `openContextViewer`.

- [ ] **Duplicate script attachments allowed & Story Card AI Generate leaves `descInput` stale**
  - **Locations:** `static/app.js:556-584, 3488-3504`
  - **Issue:** `btnAttachStoryScript` and `btnAttachScenarioScript` allow attaching the same `script_id` up to 10 times; `genBtn.onclick` moves `card.entry` to `card.description` without updating `descInput.value`.
  - **Fix:** Prevent duplicate `script_id` attachment and update `descInput.value = card.description`.

- [ ] **Script Editor missing `try/catch`, loading state, and wrong test context for Scenario scripts**
  - **Locations:** `static/app.js:3530-3601`
  - **Issue:** `btnRunScriptTest` and `btnSaveScriptEditor` lack error handling and disabled states; `story_builtin` mutates `state.currentStory` before PATCH succeeds; testing a `scenario_builtin` script sends `state.currentStory?.story_cards` instead of `state.editingScenarioCards`.
  - **Fix:** Add `try/catch` + button loading states, apply state after PATCH succeeds, and pass `state.editingScenarioCards` for `scenario_builtin` tests.

- [ ] **Fixed `max-height: 62vh` / `68vh` on modal bodies clips footers on short viewports**
  - **Locations:** `static/style.css:1004, 1572-1579, 1846-1853`
  - **Issue:** `.play-setup-body` and `.script-editor-body` use `max-height: 62vh`/`68vh` instead of `flex: 1; min-height: 0;`, clipping `.play-setup-footer` when headers wrap or mobile keyboards open.
  - **Fix:** Replace fixed `max-height` with `flex: 1; min-height: 0; overflow-y: auto;` and use `dvh` for `.modal-card`.

- [ ] **Topbar crowding/overflow on `<=720px` when `Start LLM` button is visible in Play view**
  - **Locations:** `static/index.html:33-52`; `static/style.css:2551-2584`
  - **Issue:** `.topbar` and `.topbar-right` use `flex-wrap: nowrap`; when `#btn-start-llm` is shown alongside Undo/Redo/Context/Settings, `#story-title` is crushed or the bar overflows on narrow phones.
  - **Fix:** Compact `#btn-start-llm` on `<=720px` (or move it out of the Play topbar) and ensure clean truncation.

- [ ] **Missing loading/disabled states & `try/catch` on remaining async click handlers**
  - **Locations:** `static/app.js:988-1004, 1279, 1305-1308, 1558, 1605-1612, 1857-1869, 3268-3285, 3402-3412, 3506-3514, 3668-3688`
  - **Issue:** Save Scenario, Save & Play, Confirm Import, Export Cards, Clear Logs, Delete Card/Story/Scenario, Quickstart, and Name Change handlers lack loading disable states and/or `try/catch`.
  - **Fix:** Disable trigger buttons during in-flight requests and wrap async handlers in `try/catch` reporting errors to the UI.

- [ ] **Stale UI state across story switches, composer sends, and `Alt+1..4` shortcuts**
  - **Locations:** `static/app.js:2216-2226, 2427-2437, 2493, 2588, 3132-3159`
  - **Issue:** `playerInput.style.height` isn't reset after sending; `retryChangesBar`, `storyCardsSearch`, and `activeToolbarSegmentId` persist across story switches; `Alt+1..4` fires on Home/inside modals and steals focus to the hidden composer.
  - **Fix:** Reset `playerInput.style.height = ""` and transient UI state on clear/switch, and guard `Alt+1..4` to Play view with no open modals.

- [ ] **Accessibility: missing labels, non-semantic clickable divs, broken ARIA roles, missing `:focus-visible`, and no modal focus trapping**
  - **Locations:** `static/index.html:17-19, 60-67, 100-142, 149-177, 202-313, 354, 501-536, 583-710, 804-884, 945`; `static/style.css:101-106, 333-339, 1274-1309`; `static/app.js:467-511, 694-716, 801-832, 1127-1155, 1277-1279, 1555-1559, 1898-1909, 2028-2038, 2117-2144`
  - **Issue:** Missing `<label for>` / `aria-label` on inputs, textareas, selects, and icon-only buttons; `#llm-pill`, `.home-card.clickable`, and `.segment` are clickable `<div>`s without keyboard support; `role="tablist"` lacks `role="tab"`/`aria-selected` (and contains `#btn-mode-collapse`); `.effort-stops` duplicates the `<input type="range">` control; error banners lack `role="alert"`; `.toggle-switch` and buttons lack `:focus-visible` outlines; modals/drawers don't trap or restore focus.
  - **Fix:** Add semantic `<button>` / `<label>` / `aria-label` attributes, fix `tablist`/`radiogroup` ARIA, add `:focus-visible` styles (including `.toggle-switch input:focus-visible + .toggle-slider`), and implement a shared modal focus-management helper.

---

## Low & Cleanup

### Backend, Core Engine & Scripts

- [ ] **Context Viewer `sections` omits `Front Memory`, `guide_text`, and `retry_instructions`** (`harness.py:1694-1735`)
- [ ] **`ensure_scenarios_dir` skips seeding `STARTER_SCENARIOS` if `SCENARIOS_DIR` was already created (e.g. by an import)** (`harness.py:1936-1945`)
- [ ] **`save_endpoint_config` allows a 21st preset that is silently dropped on next load** (`harness.py:311, 388-403`)
- [ ] **`_trim_to_token_budget` cuts mid-word and `estimate_tokens` underestimates non-ASCII/CJK** (`harness.py:816-829`)
- [ ] **`build_chat_messages` increments `mem.uses` even if context script stops generation or LLM fails** (`harness.py:1757`)
- [ ] **`save_default_settings` drops unknown top-level keys in `settings.json`** (`harness.py:285-293`)
- [ ] **`start.sh` `cmd_stop` doesn't wait for exit (racing `--bg` restart), uses loose `awk` process matching, and `cmd_status` hardcodes `127.0.0.1`; `server.py` ignores `SIGTERM`** (`start.sh:36, 49-70, 103-110`; `server.py:2020-2026`)
- [ ] **`aidungeon_importer.mjs` entrypoint check breaks on spaces/symlinks (`import.meta.url`) and uses loose `.includes("api.aidungeon.com/graphql")` URL matching** (`aidungeon_importer.mjs:72, 127, 269`)
- [ ] **`_story_locks` grows unboundedly; `_serve_static` appends `charset=utf-8` to binary MIME types; `"".join(collected_tokens)` is `O(N^2)` per token; VM timeouts (`5.5s`) leave `0.5s` headroom under `6.0s` subprocess timeout** (`server.py:252-262, 675, 1217-1225, 1758-1762`; `script_runner.py:218-220, 304`)

### Frontend UI & UX

- [ ] **Dead/orphaned CSS, HTML, and JS from removed UI** (`style.css:307-312, 341-409, 982, 1046-1048, 1079-1132, 1462-1465, 1643-1667, 2060-2079, 2519-2549`; `index.html:40, 43, 306-313`; `app.js:1543-1627` `!isHome` branch)
- [ ] **Home card Delete buttons miss red hover color because `.ghost-btn.del:hover` is scoped to dead `.scenario-card-actions`** (`style.css:1130-1132`)
- [ ] **Inconsistent modal backdrop click-to-close (`playSetupModal`, `scriptEditorModal`, `importModal` lack it) and missing compact `<=720px` padding on `.script-editor-body` / `.play-setup-footer`** (`app.js:3306, 3527, 3631`; `style.css:2672-2676`)
- [ ] **Character Creator setup modal: typing custom gender doesn't clear preset `.active` highlight; clicking category options steals focus from search input** (`app.js:1930-2009`)
- [ ] **Character Creator empty-state says `"Generating your opening scene..."` even when `llmReady` is `false`** (`app.js:1041-1043, 2229-2231`)
- [ ] **Overlapping `pollLlmStatus()` intervals if server responds slowly** (`app.js:3058-3069, 4082`)
- [ ] **Minor UX polish: silent 10-script cap / empty script dropdown feedback, blank Home grids during initial load, blocking `window.prompt()` for Character Name, and 12 `<button>` tags missing `type="button"`** (`app.js:989-992, 3493, 3501`; `index.html:20, 34, 37, 46, 49, 78-84, 199, 559, 736, 754, 798, 856, 902`)

### Documentation (`README.md`)

- [ ] **Document new security hardening under `Security & Trust Model`** (`README.md:275-278`): mention same-origin CSRF protection, SSRF/redirect hardening (blocking link-local/cloud metadata URLs and scoping saved API keys to their origin), and `128 MB` / `8 MB` I/O caps on the Node.js script runner (while keeping the `vm` trust warning).
- [ ] **Document `Escape` key shortcut in `How to Play`** (`README.md:164-179`): note that `Escape` closes open modals, the Settings drawer, the Retry-with-changes bar, and inline editing.
- [ ] **Fix per-message action wording** (`README.md:43, 179`): update *"Hover over a message on desktop"* to reflect clicking/tapping a message to open the action bar.

---

## Test Coverage Gaps (`test_harness.py`)

- [ ] Fix weak/misleading test assertions: `story.settings.context_length = 260` (`test_harness.py:1169`, silently clamped to `1024`), quickstart test not checking `world_description` (`884-893`), nested multiple-choice test only placing cards on one branch (`1065-1143`), unused `seen = []` (`1188`).
- [ ] Add persistence & validation tests: corrupt JSON handling in `load_*` / `list_*` / `_read_settings_doc`, explicit `null` fields in `from_dict`, `_safe_id` invalid-input rejection, and concurrent file writes.
- [ ] Add context & history tests: `max_context_limit < 1024`, `req_used_tokens > ctx_limit`, truncation of `ai_instructions` / `plot_essentials` / `authors_note`, `frontMemory`/`authorsNote` script overrides, `find_triggered_story_cards` with `card_budget_tokens > 500`, whitespace-only segments, multi-turn context script modification, `erase_to_here` no-op `redo_stack` preservation, 25-entry undo/redo cap, and undo/erase vs `last_summarized_count`/`last_memory_bank_count`/`memories`.
- [ ] Add text, script & preset tests: `remove_repeated_leading_sentences` `\n\n` preservation, `format_player_text` (`"me"`, `"I'm"` in third-person, unbalanced quotes), multi-script chaining & error logging, `save_endpoint_config` presets (`save_preset_name`, `activate_preset_id`, `delete_preset_id`, `clear_api_key`), and pinned-card import without `keys`.
