# AGENTS.md — AI RPG Harness

Local self-hosted interactive RPG engine (Python stdlib HTTP server + SQLite + vanilla JS/CSS web UI) with the native **Chronicle** living-world engine.

## Release & Git Policy (Mandatory)

- **Push to `main` on GitHub ONLY as a numbered release on Mondays.**
  - This restriction applies **only to `main`**; non-`main` branches (e.g., `preview`) may be pushed without waiting for Monday.
  - On `main`, do **not** run `git push` mid-week or for individual feature/fix commits unless the user explicitly overrides this rule.
  - Commit completed work locally on `main` throughout the week.
  - Weekly reminder: `.github/workflows/release-reminder.yml` runs Mondays `03:30 UTC` (`09:00 IST`), computes the next sequential hex tag (`0x00`, `0x01`, `0x02`, ...; first release is `0x00` when no tags exist), and opens an issue if new commits exist.
  - On Monday release:
    1. Check latest tag: `git tag --sort=-creatordate | head -n 1`
    2. Run full checks (`npm test` or CI commands below).
    3. Create next hex tag (e.g., `git tag -a 0x00 -m "Release 0x00: ..."`).
    4. Push: `git push origin main --tags`.
- **Write detailed commit messages so features are easy to review and test.**
  - Subject: concise imperative summary (<=72 chars).
  - Body MUST include:
    - **Changes:** bullet list grouped by feature/file.
    - **Behavior / Notes:** key user-facing changes, edge cases, or breaking/restart requirements.
    - **Test / Verification:** exact automated commands run and concise manual check steps (UI flow / expected result) so anyone can verify each feature quickly.
  - Template:
    ```text
    Short imperative summary

    Changes:
    - file.py: what changed and why
    - static/app.js: what changed and why

    Verify:
    - Automated: `python3 -m unittest test_chronicle.py -q && node --check static/app.js`
    - Manual: 1. Open Chronicle -> ... 2. Expect ...
    ```
- **Create detailed GitHub issues for every discovered problem (one issue per distinct problem).**
  - Title: `[Bug] <component>: <concise symptom>` (<=72 chars).
  - Body MUST include:
    - **Problem:** What is broken, user/system impact, and **Expected vs. Actual** behavior.
    - **Affected Files & Locations:** Exact file paths, symbol/function names, and line ranges (e.g., `chronicle.py:309-342` -> `refresh_obligation_statuses`).
    - **Root Cause:** Why the code at those exact lines fails (logic bug, race condition, missing guard, schema mismatch, etc.).
    - **Steps to Reproduce:** Minimal, deterministic repro (preconditions + exact UI steps, API request, or CLI command) and observed error/output.
    - **Proposed Fix:** Concrete per-file code-level fix plan, edge cases to cover, and any restart/compatibility notes.
    - **Verification:** Automated test case(s)/commands to add or run, plus manual check confirming resolution.
  - Template:
    ```markdown
    ## Problem
    <Clear description of the bug and its impact.>
    - **Expected:** <expected behavior>
    - **Actual:** <actual behavior / error message>

    ## Affected Files & Locations
    - `path/to/file.py:120-145` (`function_name`) — <role in bug>
    - `static/app.js:6821-6840` (`patchChronicle`) — <role in bug>

    ## Root Cause
    <Explain specifically why the code at the lines above produces the error.>

    ## Steps to Reproduce
    1. <Precondition / starting state>
    2. <Exact UI action, API call, or command>
    3. <Observed failure / trace>

    ## Proposed Fix
    - `path/to/file.py` (`function_name`): <exact logic change and edge cases>
    - `static/app.js` (`patchChronicle`): <exact logic change>

    ## Verification
    - Automated: `<unittest / node --check command + new test case to add>`
    - Manual: 1. <step> 2. Expect <result>
    ```

## Repository Map

| Path | Lines | Purpose |
|---|---:|---|
| `server.py` | ~3711 | HTTP/API server (`:7860`), LLM proxy (`LLM_URL`, default `:8080`), Chronicle background updater & epoch guards |
| `harness.py` | ~3721 | Core story engine, context assembly, generation, cards/scripts integration |
| `chronicle.py` | ~1758 | Native Chronicle engine: clock, obligations/routines, Inner Self++ NPC brains, Auto-Cards++, locks, rewind |
| `db.py` | ~445 | Stdlib SQLite persistence for scenarios, stories, tags, settings |
| `script_runner.py` | ~553 | Sandboxed Node.js script runner |
| `aidungeon_importer.mjs` | — | AI Dungeon scenario importer (Node ESM) |
| `static/app.js` | ~7319 | Vanilla JS SPA (story feed, inline editor, Chronicle drawer, modals) |
| `static/style.css` | ~3768 | App styles (dark/light vars, inline edit, `.chronicle-*`) |
| `static/index.html` | — | App shell & markup |
| `test_chronicle.py` | ~567 | Chronicle unit & endpoint tests (12 tests) |
| `test_harness.py` | ~5420 | Harness/API unit tests (91 tests) |
| `scenarios/` | — | Tracked defaults only: `tavern.json`, `station.json` (others gitignored) |
| `CHRONICLE.md` | — | Detailed technical reference for Chronicle |
| `README.md` | — | User-facing setup & overview |
| `.github/workflows/ci.yml` | — | Runs `unittest discover` + `node --check` on push/PR to `main` |
| `.github/workflows/release-reminder.yml` | — | Weekly Monday `09:00 IST` hex-release reminder issue |

**Gitignored / local state (never commit):** `data/`, `logs/`, `stories/`, `scripts/`, `settings.json`, `metadata.json`, `.server.pid`, `.playwright-mcp/`, temporary screenshots.

## Fast Code Landmarks

Large files (`server.py`, `harness.py`, `chronicle.py`, `static/app.js`, `static/style.css`, `test_harness.py`): **search symbols or read targeted line ranges** instead of reading whole files.

### `chronicle.py`
- `format_hhmm` (`L149`), `format_timestamp` (`L154`), `format_short_stamp` (`L171`), `format_duration` (`L233`), `format_relative_delta` (`L252`)
- `_normalize_repeat` (`L260`): `""` or `"daily"` (accepts `"everyday"`, `"every day"`, `"each day"`)
- `_parse_minutes` (`L267`): parses `0..1439`
- `refresh_obligation_statuses` (`L309`): daily rollover, time-range `due_now` (including overnight e.g. `22:00–06:00`), `late`/`missed` transitions
- `is_chronicle_attached` (`L472`), `is_chronicle_active` (`L479`)
- `build_prompt_blocks` (`L744`): injects clock + active obligations (with `repeat`, `time_range`, `relative`, `note`) into prompt
- `build_updater_messages` (`L928`): builds backstage updater JSON prompt & `obs_summary` (includes `note`)
- `apply_updater_delta` (`L1120`): applies LLM delta, preserves daily routines when pruning
- `apply_manual_override` (`L1498`): **real entry point for manual/UI patches** (there is no `apply_chronicle_patch`); supports `clock`, `advance_minutes`, `obligation_add`, `obligation_update`, `obligation_status`, `obligation_delete`, facts/chars/locks
- `build_chronicle_summary` (`L1698`): builds UI payload (`time_range`, `relative`, `next_label`, spoiler-filtered NPC thoughts)

**Obligation fields:** `id`, `title`, `kind` (`routine|appointment|duty|deadline|promise`), `due_day`, `due_minutes`, `end_minutes` (nullable, supports overnight), `repeat` (`""|"daily"`), `done_day`, `due_label`, `status` (`upcoming|due_now|late|missed|done|cancelled`), `note` (short description, max 140 chars).

### `server.py`
- Env defaults: `LLM_URL` (`http://127.0.0.1:8080`, `L103`), `PORT` (`7860`, `L472`), `HOST` (`127.0.0.1`)
- GET routes: `L1228–L1364` (`/api/llm/*`, `/api/settings`, `/api/scenarios*`, `/api/scripts*`, `/api/stories*`)
- POST routes: `L1394–L1814`
- Chronicle endpoints:
  - `GET /api/stories/<id>/chronicle` (`L1329`)
  - `POST /api/stories/<id>/chronicle/update` (`L1724`)
  - `PATCH` (or handler at `L1801`) `/api/stories/<id>/chronicle` -> `chronicle.apply_manual_override`
- Story mutations (edit/erase/retry) call `_bump_chronicle_epoch(story_id)` so stale background updates are discarded.

### `static/app.js` & `static/style.css`
- Inline editing: `cancelInlineEdit` (`L1184`), `renderStoryFeed` (`L1587`); active editor renders as block `<div>` (not `<span>`) to keep caret visible.
- Chronicle UI: `patchChronicle` (`L6821`), `_parseHHMMToMinutes` (`L6844`, accepts `H` and `H:MM`), `_formatMinutesToHHMM` (`L6853`), `renderChronicleDrawer` (`L6858`).
- Chronicle CSS classes: `.chronicle-row`, `.chronicle-grid-2`, `.chronicle-field`, `.chronicle-muted`, `.chronicle-badge` (`static/style.css`).

## Commands

```bash
# Start / manage server
./start.sh                    # foreground on http://127.0.0.1:7860
./start.sh --tailscale        # also bind Tailscale IP
./start.sh --bg --tailscale   # background (logs -> data/logs/server.log, PID -> .server.pid)
./start.sh status
./start.sh stop

# Verification (run targeted tests while iterating)
node --check static/app.js
node --check aidungeon_importer.mjs
python3 -m unittest test_chronicle.py -q
python3 -m unittest test_harness.py -q

# Full CI suite (run before Monday releases)
npm test
# equivalent: python3 -m unittest discover -v -p "test_*.py" && node --check aidungeon_importer.mjs && node --check static/app.js
```

## Gotchas & Conventions

- **Server reload:** Changes to Python files (`server.py`, `harness.py`, `chronicle.py`, `db.py`) require restarting `server.py`. Changes to `static/*` require a browser hard-reload. Do not kill/restart a user's running server without telling them or being asked.
- **Chronicle `obligation_update`:** Updating any field on a non-cancelled obligation sets `status = "upcoming"`, clears `done_day`, then re-runs `refresh_obligation_statuses` against the current clock.
- **Caret verification:** Headless Playwright suppresses painted blinking caret glyphs even on native `<input>` elements; verify focus/selection/range in DOM and ask the user for final visual caret confirmation when changing inline editing.
- **Dependencies:** Keep Python stdlib-only (no third-party pip deps required). Frontend stays vanilla JS/CSS without build steps.
- **Minimal edits:** Match existing style, keep changes tightly scoped to the task, and run only the relevant test file/syntax check unless preparing a release.
