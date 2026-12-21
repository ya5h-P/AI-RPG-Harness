<div align="center">

# AI RPG Harness

**Play unlimited, private, AI Dungeon-style text adventures on your own computer—or from your phone.**

*Self-hosted · Zero Python dependencies · Local & Cloud AI · Desktop & Mobile*

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-339933?logo=node.js&logoColor=white)](https://nodejs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-f5b759.svg)](LICENSE)

[Features](#features) · [Installation](#installation) · [How to Play](#how-to-play) · [Technical Information](#technical-information)

<br />

<img src="docs/screenshots/gameplay-desktop.png" alt="AI RPG Harness desktop gameplay" width="880" />

*Inline dark-mode prose, styled character actions, and quick turn controls.*

</div>

---

AI RPG Harness gives you a clean, distraction-free dark-mode home for interactive storytelling. Connect it to a local AI running on your own hardware—or plug in an OpenAI-compatible cloud API—and start playing right away. No subscriptions, no accounts, and no `pip install` needed.

> [!NOTE]
> **Disclosure:** All code in this repository was generated with AI assistance.

> [!WARNING]
> **Safety Notice:** This app has no login screen and runs JavaScript scenario scripts on your machine. Only run it on your own computer (`localhost`) or a private network like Tailscale, and only use scripts you trust.

---

## Features

### 📖 Smooth, Distraction-Free Gameplay
- **Inline Prose & Styled Actions:** Stories read like a book on a deep dark-mode canvas, with your **Do** and **Say** actions clearly highlighted.
- **4 Ways to Steer the Story:** Switch anytime between **Do** (take an action), **Say** (speak dialogue), **Story** (write narration directly), and **Guide** (give the AI a one-turn behind-the-scenes direction).
- **Total Turn Control:** **Undo**, **Redo**, **Continue**, **Erase**, **Retry**, and **Retry with changes** (tell the AI exactly what to tweak in its last reply).
- **Queue Multiple Beats:** Use **`+ Add`** to stack actions or dialogue without triggering the AI yet, then press **Continue** or **Send** when you're ready.
- **Swipe Between Retries:** Swipe sideways on mobile (or use `‹` / `›` on desktop) to flip between different versions of the latest AI response.
- **Edit Any Turn:** Click or tap any message to **Edit**, **Delete**, **Erase to Here**, **Change Name** (in Third Person mode), or **View Context**.

### 🗺️ Scenarios, Choices & Characters
- **Compact Home Hub:** Clean two-tier toolbar with **Adventures / Scenarios** tabs, icon-only **Import** and **`+ Create`** actions, live search, **Sort** selector, and **Tag filtering** backed by **LLM auto-tagging** and a shared **Tag Library**.
- **Ready Out of the Box:** Comes with starter worlds (*The Rusty Lantern* and *Orbital Relay 9*) you can preview, customize, or jump straight into.
- **Scenario Preview Screen:** Click any scenario card to inspect its full description, opening, and tags before clicking **Play** or **Edit**.
- **Conversational In-Chat Setup:** Answer `${placeholder}` prompts, navigate **Multiple Choice** branches, or step through **Character Creator** right inside the chat stream—with **Back / Cancel** navigation and one-click **🎭 Inner Self** / **✨ Auto-Cards** pills.
- **Three Scenario Types:**
  - **Story:** Classic opening prompt with fill-in-the-blank `${placeholder}` questions and optional Third Person mode.
  - **Multiple Choice:** Multi-level branching paths where each choice can bring its own opening, lore, Story Cards, and scripts.
  - **Character Creator:** Step-by-step hero builder—or click **Quickstart** to roll a random character and jump straight into the story.
- **Import from AI Dungeon:** Import `.json` scenario files (`metadata.json`) or pull public scenarios directly from a `play.aidungeon.com` URL.

<p align="center">
  <img src="docs/screenshots/home.png" alt="AI RPG Harness Home hub showing Scenarios" width="800" />
  <br />
  <sub>The redesigned Home hub: compact two-tier toolbar, live search, Sort &amp; Tag filters, and tagged scenario cards.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/scenario-preview.png" alt="Scenario Preview modal" width="400" />
  <img src="docs/screenshots/chat-setup.png" alt="Conversational in-chat scenario setup" width="400" />
  <br />
  <sub>New screens: Scenario Preview (left) and Conversational In-Chat Setup with optional script toggles (right).</sub>
</p>

### 🧠 Memory That Keeps Up With Long Stories
- **Story Cards:** Save characters, places, factions, and items that automatically feed into the AI whenever their keywords come up (or pin key cards so they're always active). Generate card entries with AI or import/export `.json` card decks.
- **Plot Controls:** Shape the AI with **AI Instructions**, **Plot Essentials**, **Author's Note**, and **Story Summary** (with one-click **Auto-Summarize**).
- **Automatic Long-Term Memory:** Turn on **Auto Summarization** and the **Memory Bank** so the AI remembers important events from much earlier in your campaign.
- **Context Viewer:** Click **Context** anytime to see exactly what the AI is reading, how much memory is used, and any warnings.

### 🔌 Any AI, Any Device, Extra Add-ons

<img align="right" src="docs/screenshots/gameplay-mobile.png" alt="AI RPG Harness mobile gameplay" width="210" />
<img align="right" src="docs/screenshots/home-mobile.png" alt="AI RPG Harness mobile home hub" width="210" />

- **Local or Cloud AI:** Works with **llama.cpp**, **Ollama**, **LM Studio**, **vLLM**, **OpenRouter**, **OpenAI**, and other OpenAI-compatible servers. Switch endpoints or models right inside the app—no restart needed.
- **Smart Model Adaptation & KV Caching:** Automatically detects your model's maximum context window, enforces model-supported **Thinking / Reasoning** effort levels (with an adjustable **Thinking Limit** slider), and preserves single-turn thinking for **KV prompt cache** hits.
- **Server-Side Generation & Auto-Resume:** Responses continue generating on the server even if you switch tabs or lose connection on mobile, and resume streaming automatically when you reconnect.
- **Native Chronicle Engine & Community Scripts:** Toggle **Chronicle (⏳🎭🎴)** for built-in time/obligation tracking, Inner Self++ NPC brains, and Auto-Cards++ lore memory (with a live **Chronicle** drawer for manual edits and automatic checkpoint rewind on erase)—or use auto-detected community scripts (**Inner Self**, **Auto-Cards**, **LoLa**, **Living Characters**, **Story Card Extension**, **Toolbox**, **MMSv5**) with manual override controls and automatic mutual exclusions, or write your own JavaScript hooks.
- **Play on Your Phone:** Responsive mobile layout (including a single-row mobile Home toolbar) with swipe gestures and one-command [Tailscale](https://tailscale.com/) support so you can keep playing from anywhere.
- **Instant Auto-Save & `.zip` Backups:** Every setting change saves automatically, and you can download any adventure as a `.zip` backup anytime.

<br clear="right" />

---

## Installation

### What You Need
- **Python 3.10+** *(uses only Python's built-in library—nothing to `pip install`)*
- **Node.js 22+** *(used for scenario scripts with `--permission` support and optional URL imports)*
- **An AI model to connect to:** a local server like [`llama.cpp`](https://github.com/ggml-org/llama.cpp) (`llama-server`), **Ollama**, **LM Studio**, or **vLLM**—or a cloud API key (such as **OpenRouter** or **OpenAI**)
- *(Optional)* **Playwright + Firefox** — only needed if you want to import scenarios directly from `play.aidungeon.com` links

### 1. Clone the Repository

```bash
git clone https://github.com/ya5h-P/AI-RPG-Harness.git
cd AI-RPG-Harness
chmod +x start.sh
```

### 2. *(Optional)* Enable AI Dungeon URL Imports

Skip this if you only create your own scenarios or import `.json` files:

```bash
npm install
npx playwright install firefox
```

### 3. Start Your Local AI *(or Skip for Cloud APIs)*

If you're running a local model, start your server first (AI RPG Harness checks `http://127.0.0.1:8080` by default). For example, with `llama.cpp`:

```bash
llama-server -m /path/to/your-model.gguf --port 8080 -c 32768
```

### 4. Start the App

**On your computer:**

```bash
./start.sh
```

Open **http://127.0.0.1:7860** in your browser.

**To play from your phone over Tailscale:**

Make sure [Tailscale](https://tailscale.com/) is connected on both your computer and your phone, then run:

```bash
./start.sh --tailscale
```

`start.sh` prints your Tailscale IP URL (e.g. `http://100.x.y.z:7860`) and MagicDNS URL (`http://<hostname>.ts.net:7860`). Open either link on your phone.

### Everyday Commands

```bash
./start.sh --bg --tailscale   # Run in the background (logs to data/logs/server.log)
./start.sh status             # Check AI server & Web UI health + show phone URL
./start.sh stop               # Stop the background server
./start.sh test               # Run the automated test suite
./start.sh --help             # Show all options
```

---

## How to Play

### 1. Connect Your AI Model
On the Home screen, look at the button in the **top-right corner**—a **green dot** with your model's name means you're ready to play.

To connect to Ollama, LM Studio, or a cloud provider:
1. Click the **Model** button in the top-right corner of the Home screen *(or click the status dot in the top-left during an adventure)*.
2. Enter your **Base URI**:
   - **llama.cpp:** `http://127.0.0.1:8080`
   - **Ollama:** `http://127.0.0.1:11434/v1`
   - **LM Studio:** `http://127.0.0.1:1234/v1`
   - **OpenRouter:** `https://openrouter.ai/api/v1`
   - **OpenAI:** `https://api.openai.com/v1`
3. Add your **API Key** if required, click **↻ Fetch** to choose a model, and click **Save & Connect**.

### 2. Start an Adventure
- Switch between **Adventures** (saved stories) and **Scenarios** (starter worlds, custom scenarios, or imported scenarios).
- Use the search bar, **Sort** icon, and **Tags** filter to find worlds quickly—or use **`+ Create`** and the **Import** icon button in the top-right.
- Click any scenario card to open **Scenario Preview**, then click **Play** to launch the conversational in-chat setup (where you can also toggle **Chronicle (⏳🎭🎴)** or community scripts like **🎭 Inner Self** and **✨ Auto-Cards** with one click).

### 3. Take Turns & Steer the Story
Click the mode pill at the bottom-left (or use keyboard shortcuts) to choose how your turn is sent:

| Mode | Shortcut | What It Does |
| :--- | :---: | :--- |
| ⚡ **Do** | `Alt+1` | Take an action (auto-formatted like `You warm your hands by the hearth.`). |
| 💬 **Say** | `Alt+2` | Speak dialogue (auto-formatted like `You say, "Who goes there?"`). |
| 📖 **Story** | `Alt+3` | Write narrative text directly into the story without action formatting. |
| 🧭 **Guide** | `Alt+4` | Send a temporary out-of-character instruction for the next AI turn only. |

- **Send** (`Enter`) adds your turn and streams the AI's response (`Shift+Enter` adds a new line).
- **`+ Add`** appends your turn without triggering the AI yet, so you can stack multiple beats before pressing **▶ Continue** or **Send**.

### 4. Edit, Retry & Customize
- **Quick bar:** Use **↻ Retry**, **✏️ Retry with changes**, **▶ Continue**, and **⌫ Erase** above the input box, plus **↶ Undo** and **↷ Redo** in the top bar.
- **Per-message actions:** Click or tap any message to **Edit**, **Delete**, **Erase to Here**, **Change Name**, or **View Context**.
- **Quick dismiss (`Escape`):** Press `Escape` anytime to close open modals, the Settings drawer, the **Retry with changes** bar, inline segment editing, or the selected message action bar.
- **⏳ Chronicle drawer** (when **Chronicle** is enabled, accessible from the play utility toolbar): Inspect and manually edit **Clock** & obligations, **NPCs** dossiers, **World** facts/timeline/echo hints, and **Cards** locks/settings, or trigger **↻ Update** manually. Erasing turns automatically rewinds Chronicle checkpoints and removes auto-created cards from erased turns.
- **⚙ Settings (auto-saved):**
  - **Adventure tab:** Manage **Plot** (*AI Instructions*, *Story Summary* + *Auto-Summarize*, *Plot Essentials*, *Author's Note*, *Third Person*), **Cards**, **Scripts** (built-in, reusable, and community scripts + console log), and **Details** (title, description, tags, and **`.zip` backup**).
  - **AI Settings tab:** Tune **Context Length** (slider + number input), **Response Length**, **Temperature**, **Top P / Top K**, penalties, **Auto Summarization**, **Memory Bank**, **Raw Model Output**, **Follow latest text**, and model-aware **Thinking / Reasoning** controls plus an adjustable **Thinking Limit** slider (defaulting to `∞` / unlimited). Changes save immediately and carry over as defaults for future adventures.

---

## Technical Information

### Architecture

| Component | Files | Implementation Details |
| :--- | :--- | :--- |
| **HTTP & SSE Server** | `server.py` | Python 3.10+ stdlib `ThreadingHTTPServer`, per-story `threading.Lock` synchronization, SSRF-hardened IP-pinned proxy with redirect validation, Server-Sent Events (SSE) streaming, optional `gzip` compression (`>= 1 KB` JSON/text responses), Chronicle endpoints (`GET`/`PATCH /api/stories/<id>/chronicle`, `POST /api/stories/<id>/chronicle/update`) with async background updates, `30s` idle socket timeout, and graceful client-disconnect handling. |
| **Core Engine** | `harness.py` | Dataclass models (`Story`, `Scenario`, `StoryCard`, `MemoryItem`, `Script`, `Segment` with persisted `reasoning`), `to_client_dict()` (strips undo/redo stacks from API payloads), `list_scenario_summaries()`, recursive Multiple Choice inheritance (up to depth 12), `${placeholder}` substitution, context planner (including concise thinking-budget guidance), TF-IDF Memory Bank, community script auto-detection with `scripts_overridden` and `SCRIPT_MUTUAL_EXCLUSIONS`, erase hooks for Chronicle checkpoint rewind, and atomic JSON writes (`.tmp` + `os.replace`) for script files. |
| **Native Chronicle Engine** | `chronicle.py` | Pure-Python engine (`native-chronicle`) combining living clock & obligation tracking, Inner Self++ NPC dossiers & presence detection, echo detection, Auto-Cards++ candidate scanning/generation/memory compression, and per-segment checkpoints with rewind on `erase` / `erase_to_here`; mutually exclusive with overlapping community JS scripts (`Inner Self`, `Auto-Cards`, `LoLa`, `MMSv5`). See [CHRONICLE.md](CHRONICLE.md) for full details. |
| **SQLite Storage** | `db.py` | Stdlib `sqlite3` layer in WAL mode (`data/ai_dungeon.db`) storing `scenarios` (with precomputed `summary` JSON), `stories`, `story_history` (split `undo_stack`/`redo_stack`), and `kv` entries (`settings`, `tag_library`, `scenarios_seeded`), with schema migration and Python fallback validation for story JSON rows. |
| **JS Script Sandbox** | `script_runner.py` | Isolated Node.js `vm` execution per hook (`library`, `input`, `context`, `output`) with timeouts (`2.5s` library, `3.0s` hook, `8.0s` subprocess). Exposes AI Dungeon-compatible `state`, `info`, `history`, `storyCards` / `worldInfo`, `quests`, and card CRUD helpers. |
| **URL Importer** | `aidungeon_importer.mjs` | Optional Playwright (headless Firefox) GraphQL response interceptor for `play.aidungeon.com`, with recursive option-tree hydration (up to depth 4, max 30 fetches, default `65s` import budget). |
| **Web Frontend** | `static/index.html`, `static/style.css`, `static/app.js` | Zero-build vanilla HTML/CSS/JS SPA with SSE streaming, play utility toolbar, **Chronicle** drawer (`Clock`, `NPCs`, `World`, `Cards` tabs + manual override controls), touch swipe carousel for retry variants, and debounced auto-save settings. |

### Context Budgeting & Memory Pipeline

`build_context_plan()` in `harness.py` assembles prompts using a Required vs. Dynamic token budget (default context length: `16,384` tokens, clamped to the active model's detected limit):

1. **Required Context (capped at 70% of prompt budget after reserving response `max_tokens` and overhead):** `Front Memory`, `Last Action`, and active `Guide` / `Retry` instructions are never truncated, followed in priority order by `Author's Note` → `Plot Essentials` → `World Description` → `AI Instructions` → `Story Summary`.
2. **Dynamic Context (remaining budget):**
   - **Story Cards (~25%):** Pinned cards first, then keyword-matched cards scanned across recent segments and ranked by recency and hit count.
   - **Memory Bank (~25%, when enabled):** Ranked against the last 3 segments via TF-IDF cosine similarity.
   - **Story History (~50%, or ~75% without Memory Bank, plus any unused Story Card / Memory Bank budget):** Packed newest-first while always retaining the latest segment.
3. **Background Memory Maintenance (`_run_memory_maintenance`):**
   - **Memory Bank:** Once `>= 12` unsummarized segments accumulate, compresses the oldest 6-segment window into a 1–3 sentence memory via a one-shot LLM call.
   - **Auto Summarization:** Updates the rolling 3–5 sentence Story Summary every 15 segments, preserving manual edits.
4. **Tokenization & Output Cleanup:** Queries `llama.cpp` `/tokenize` for exact counts when available (falling back to `~4 chars/token`). Unless **Raw Model Output** is enabled, trims incomplete trailing sentences on `finish_reason == "length"` and strips repeated leading sentences or suffix-prefix dialogue overlaps (recorded under `Removed Context` in the Context Viewer).

### Provider, Context & Reasoning Detection

- **Endpoint Compatibility:** Supports `auto`, `llama_cpp`, and `openai_compat` provider routing, normalized `/v1` path joining, and optional `Authorization: Bearer` headers (masked on read in UI responses).
- **Context Limit Probing:** Queries `llama.cpp` `/props` & `/slots` (`n_ctx`) or parses `/v1/models` metadata (`context_length`, `max_model_len`, `max_context_length`, `input_token_limit`, `context_window`).
- **Thinking / Reasoning Classification:** Automatically classifies the active model as:
  - `effort` — stepped `reasoning_effort` (`off`, `low`, `medium`, `high`, `xhigh`) via `/props` `supports_reasoning_effort`, `/v1/models` `supported_parameters`, or model family detection (e.g., `gpt-5`, `o1`/`o3`/`o4`, `claude-3.7`/`4`, `gemini-2.5`/`3`/`4`, `grok-4`).
  - `toggle` — boolean `chat_template_kwargs.enable_thinking` (e.g., `gemma-4`, `qwen3`, `deepseek-r1`, `glm-4`).
  - `none` — hides thinking controls when unsupported.

<details>
<summary><strong>Environment Variables</strong></summary>

| Variable | Default | Description |
| :--- | :--- | :--- |
| `PORT` | `7860` | Web UI HTTP port |
| `HOST` | `127.0.0.1` | Bind host (`0.0.0.0` for LAN, or pass `--tailscale`) |
| `LLM_URL` | `http://127.0.0.1:8080` | Default Base URI of your OpenAI-compatible LLM server |
| `LLM_API_KEY` | *(optional)* | Default Bearer API key for remote providers |
| `LLM_MODEL` | *(auto)* | Default model ID override |
| `LLM_PORT` | `8080` | Port checked by `start.sh status` when using default `LLM_URL` |
| `LLAMA_SERVE_SCRIPT` | *(optional)* | Path to a local bash script launched by the Web UI's `Start LLM` button |
| `TAILSCALE` | `0` | Set to `1` / `true` to bind your Tailscale IPv4 address automatically |
| `APP_AUTH_TOKEN` | *(optional)* | Bearer token required on state-changing `/api/*` requests when set |
| `IMPORT_TIMEOUT_MS` | `65000` | Overall time budget (ms) for a `play.aidungeon.com` URL import |
| `MAX_CONCURRENT_URL_IMPORTS` | `2` | Maximum concurrent Playwright URL import subprocesses |

</details>

<details>
<summary><strong>Project Structure & Local Data</strong></summary>

```text
.
├── server.py                # Stdlib HTTP/SSE server, gzip, REST API & OpenAI-compatible LLM proxy
├── harness.py               # Data models, choice inheritance, script detection, context planner & memory
├── chronicle.py             # Native Chronicle engine (clock/obligations, NPC brains & Auto-Cards++)
├── CHRONICLE.md             # Technical reference for the Chronicle engine
├── db.py                    # Stdlib SQLite (WAL) storage layer for stories, history, scenarios & kv
├── script_runner.py         # Node.js vm runner for AI Dungeon-compatible JS hooks
├── aidungeon_importer.mjs   # Optional Playwright scraper for play.aidungeon.com scenarios
├── start.sh                 # Launcher, Tailscale binding, background control, status & test runner
├── test_harness.py          # Automated unit & API test suite
├── test_chronicle.py        # Native Chronicle engine & server integration tests
├── package.json             # Optional Playwright dependency & test/check scripts
├── .github/workflows/ci.yml # CI running unittest discovery & JS syntax checks
├── docs/screenshots/        # README UI screenshots
└── static/
    ├── index.html           # Single-page app shell, drawers & modals
    ├── style.css            # Deep dark-mode desktop & mobile styling
    └── app.js               # Client state, SSE streaming, swipe carousel & auto-save editors
```

**Runtime files created locally under `data/` (gitignored):**
- `data/ai_dungeon.db` — SQLite database (WAL mode) storing saved adventures (`stories`), split undo/redo stacks (`story_history`), seeded & user scenarios (`scenarios` with cached `summary`), and key-value state (`settings`, `tag_library`, `scenarios_seeded`)
- `data/scripts/` — Reusable scripts and cached community scripts (`Inner Self`, `Auto-Cards`, `LoLa`, `Living Characters`, `Story Card Extension`, `Toolbox`, `MMSv5`)
- `data/logs/` — Background server logs (`server.log`, `llama-server.log`)

</details>

### Running Tests

No live LLM server is required—the suite uses local mock HTTP servers in isolated temporary directories:

```bash
./start.sh test
# or run all test suites (test_harness.py + test_chronicle.py):
python3 -m unittest discover -v -p "test_*.py"
# or run the CI checks (tests + JS syntax check):
npm test
```

### Security & Trust Model
- There is no built-in TLS or user login UI; set `APP_AUTH_TOKEN` to require a Bearer token on state-changing `/api/*` requests, and bind only to `127.0.0.1` or a private overlay network such as Tailscale.
- State-changing API routes enforce same-origin CSRF checks (`Origin`/`Host` and `Sec-Fetch-Site`), `Content-Type: application/json`, and a `10 MB` JSON request body limit. LLM endpoint URLs are restricted to `http://` / `https://` without embedded credentials, pinned to validated resolved IPs to mitigate DNS rebinding, blocked from link-local, multicast, unspecified, IPv6 ULA (`fc00::/7`), IPv4-mapped unsafe, and cloud metadata addresses, and re-validated across redirects (stripping `Authorization` on cross-origin redirects). Saved API keys are scoped to their URL origin and persisted in `data/ai_dungeon.db` (gitignored, without explicit `0600` chmod).
- Node.js's `vm` module runs with `--permission`, an empty environment (`env={}`), a `128 MB` memory limit (`--max-old-space-size=128`), and `8 MB` stdin/stdout caps for convenience, not as a hardened security boundary against untrusted JavaScript. Only run scripts from sources you trust.

---

## License

[MIT](LICENSE)
