<div align="center">

<h1>AI RPG Harness</h1>

<p><strong>A private, self-hosted stage for AI text adventures—built for reading, not tinkering.</strong></p>

<p>
  <a href="#run-it-in-30-seconds"><img src="https://img.shields.io/badge/Setup-30_seconds-f5b759?style=flat-square" alt="Setup in 30 seconds" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B_(stdlib_only)-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="https://nodejs.org/"><img src="https://img.shields.io/badge/Node.js-22.13%2B-339933?style=flat-square&logo=node.js&logoColor=white" alt="Node.js 22.13+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-64748b?style=flat-square" alt="MIT License" /></a>
</p>

<br />

<img src="docs/screenshots/gameplay-desktop.png" alt="Playing The Rusty Lantern in AI RPG Harness" width="900" />

<br />

<p>
  <em>"The warmth of the fire seeps into your numb fingertips..."</em><br />
  No logins. No token subscriptions. No <code>pip install</code>. Just your browser, your model, and a story that remembers.
</p>

</div>

> [!NOTE]
> **AI disclosure:** All code in this repository was generated with AI assistance—review before relying on it in sensitive environments.

> [!WARNING]
> **Security:** No login screen or TLS, API keys sit in plaintext inside `data/ai_dungeon.db` (`0600` in a `0700` `data/` dir—or pass via `LLM_API_KEY`), and scenario JS hooks run locally in Node `vm` (guardrails, not a hardened sandbox). Keep it on `127.0.0.1` or Tailscale and only run trusted scripts. See [Security & Trust Model](#for-tinkerers--contributors).

---

## Pick Your Trade-off—Or Don't

| | Hosted AI RPGs | Raw Local UIs | **AI RPG Harness** |
| :--- | :---: | :---: | :---: |
| **Private & local-first** | ❌ | ✅ | ✅ Single SQLite file |
| **Feels like reading a book** | ✅ | ❌ | ✅ Inline dark-mode prose |
| **Bring any model (local or cloud)** | ❌ | ✅ | ✅ Switch live, no restart |
| **Tracks time, NPCs & lore automatically** | Limited / scripts | DIY scripts | ✅ Built-in **Chronicle** |
| **Play comfortably on your phone** | ✅ | Rarely | ✅ Responsive + Tailscale |
| **Zero Python packages to install** | N/A | Rarely | ✅ Stdlib only |

---

## Run It in 30 Seconds

```bash
git clone https://github.com/ya5h-P/AI-RPG-Harness.git
cd AI-RPG-Harness
chmod +x start.sh
./start.sh
```

Open **`http://127.0.0.1:7860`**. That's it.

> [!TIP]
> **On your phone?** Connect [Tailscale](https://tailscale.com/) on both devices and run `APP_AUTH_TOKEN=your-secret ./start.sh --tailscale` (or pass `--allow-unauthenticated` for trusted private networks). It prints a direct link like `http://100.x.y.z:7860` (and your MagicDNS URL) so you can keep playing from the couch.

<br />

### Point It at Any Brain

Already running a local server? It checks `http://127.0.0.1:8080` automatically. To switch to another backend, click the **Model** button in the top-right on Home (or the status dot inside a story), paste a Base URI, click **↻ Fetch**, and hit **Save & Connect**:

| Backend | Base URI |
| :--- | :--- |
| **llama.cpp** *(default)* | `http://127.0.0.1:8080` |
| **Ollama** | `http://127.0.0.1:11434/v1` |
| **LM Studio** | `http://127.0.0.1:1234/v1` |
| **OpenRouter** | `https://openrouter.ai/api/v1` |
| **OpenAI** | `https://api.openai.com/v1` |

*Starting a local `llama.cpp` server takes one line:*
```bash
llama-server -m /path/to/your-model.gguf --port 8080 -c 32768
```

<details>
<summary>Optional: importing scenarios directly from <code>play.aidungeon.com</code> URLs</summary>

<br />

Creating your own worlds or importing `.json` files works out of the box. If you also want to paste public `play.aidungeon.com` links, install the optional Playwright browser dependency:

```bash
npm install
npx playwright install firefox
```

</details>

---

## Inside a Session

### 1. Choose a World

Start immediately with bundled templates (**The Rusty Lantern** and **Orbital Relay 9**), create a **Story**, **Multiple Choice** tree, or **Character Creator**, or import existing AI Dungeon scenarios.

<p align="center">
  <img src="docs/screenshots/home.png" alt="Home hub with searchable and tagged scenario cards" width="880" />
</p>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/scenario-preview.png" alt="Scenario preview modal" width="100%" />
      <p><strong>Read before you jump in.</strong> Full description, opening scene, and tags in one clean preview.</p>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/chat-setup.png" alt="Conversational setup with script pills" width="100%" />
      <p><strong>Setup stays inside the story.</strong> Fill <code>${placeholders}</code>, pick branches, and toggle <strong>Inner Self</strong>, <strong>Auto-Cards</strong>, or <strong>Chronicle</strong> in one click.</p>
    </td>
  </tr>
</table>

- **Search, sort & tag** your whole library in real time—with optional **LLM auto-tagging** and a shared tag library.
- **Deep branching choices:** Multiple Choice scenarios nest up to 12 levels, inheriting or overriding openings, plot notes, Story Cards, and scripts as you go.

---

### 2. Write the Way You Think

Every turn gives you four voices—switch anytime with the pill or keyboard:

<table>
  <tr>
    <td width="25%" valign="top">
      <strong>⚡ Do</strong><br />
      <kbd>Alt</kbd>+<kbd>1</kbd><br />
      <sub>Take an action.</sub><br />
      <em>"You warm your hands by the hearth."</em>
    </td>
    <td width="25%" valign="top">
      <strong>💬 Say</strong><br />
      <kbd>Alt</kbd>+<kbd>2</kbd><br />
      <sub>Speak out loud.</sub><br />
      <em>"You say, 'Who goes there?'"</em>
    </td>
    <td width="25%" valign="top">
      <strong>📖 Story</strong><br />
      <kbd>Alt</kbd>+<kbd>3</kbd><br />
      <sub>Narrate directly.</sub><br />
      <em>Raw prose, straight into the page.</em>
    </td>
    <td width="25%" valign="top">
      <strong>🧭 Guide</strong><br />
      <kbd>Alt</kbd>+<kbd>4</kbd><br />
      <sub>Whisper to the GM.</sub><br />
      <em>One-turn nudge, never saved as story text.</em>
    </td>
  </tr>
</table>

- **Fix anything mid-scene:** Click any paragraph to edit it **right in place** (the input box steps out of the way). Drop your cursor anywhere inside a paragraph and press **`↶ Rewind`** to cut the story cleanly to that exact word.
- **Never fight the AI's pacing:** The primary action button switches automatically between **Send** (with input) and **Continue** (empty). Stack several beats with **`+ Add`** before hitting **Continue**, use **Retry with changes** to say *"make the innkeeper suspicious"*, or swipe sideways (`‹` / `›` on desktop) to compare alternate drafts.
- **Shortcuts that feel natural:** <kbd>Enter</kbd> sends non-empty input (ignored when empty so you don't trigger Continue by accident) · <kbd>Shift</kbd>+<kbd>Enter</kbd> adds a newline · <kbd>Esc</kbd> closes whatever you opened.

---

### 3. Watch the World Actually Remember

Turn on **⏳ Chronicle** and the app acts like a quiet co-GM sitting behind a screen. After every AI reply, it updates your world in the background—without slowing down the turn you just read:

```mermaid
flowchart LR
    A["Your Turn (Do / Say / Story / Guide)"] --> B["Context Planner + Scripts"]
    B --> C["Your LLM (Local or Cloud)"]
    C --> D["Streamed Inline Prose"]
    D --> E["Chronicle (Clock · NPCs · Auto-Cards)"]
    E -.->|"Next turn (KV-cache friendly)"| B
```

Here is what Chronicle tracks automatically inside its live side drawer (and lets you edit or rewind at any moment):

```text
⏳ Day 1 · 21:40 (Night)  |  Heavy rainstorm  |  The Rusty Lantern — Common Room
───────────────────────────────────────────────────────────────────────────────
Obligations   • Answer the knock at the front door (due 22:00 — soon)
NPC Dossier   • One-Eyed Innkeeper — Wary · Behind the oak bar
                Goals: Keep the peace · Protect the lantern room
Safety Net    • Per-turn checkpoints rewind clock, dossiers & auto-cards
                automatically whenever you Erase or ↶ Rewind.
```

Alongside Chronicle, you also get:
- **Story Cards** that wake up when their keywords appear (or stay pinned), with AI generation and `.json` deck import/export.
- **Plot Controls** — *AI Instructions*, *Plot Essentials*, *Author's Note*, and *Story Summary* (with one-click **Auto-Summarize**).
- **Memory Bank & Auto-Summarization** to compress older scenes into long-term recall.
- **Context Viewer** — click **Context** anytime to see the exact prompt, token budget, triggered cards, and anything trimmed for repetition.
- **Community Script Compatibility** — auto-detects AI Dungeon scripts (*Inner Self*, *Auto-Cards*, *LoLa*, *Living Characters*, *Story Card Extension*, *Toolbox*, *MMSv5*) with mutual exclusions, manual overrides, and custom JavaScript hooks.

---

### 4. Take It Away From Your Desk

<table>
  <tr>
    <td width="55%" valign="top">
      <p>The entire interface collapses gracefully to phone width—no cramped sidebars, no broken scroll.</p>
      <ul>
        <li><strong>Generations keep running server-side.</strong> Lock your phone or lose Wi-Fi mid-paragraph; reopen the page and the stream catches right back up.</li>
        <li><strong>Swipe between retries</strong> like flipping cards.</li>
        <li><strong>Model-aware thinking controls</strong> automatically detect your model's context ceiling and reasoning mode (stepped effort or on/off toggle), with a configurable thinking budget.</li>
        <li><strong>Nothing gets lost.</strong> Every setting auto-saves to SQLite, and any campaign exports as a single <code>.zip</code> backup.</li>
      </ul>
      <pre><code>APP_AUTH_TOKEN=secret ./start.sh --bg --tailscale  # or --allow-unauthenticated
./start.sh status                                  # health + phone URL
./start.sh stop                                    # shut it down</code></pre>
    </td>
    <td width="22.5%" align="center" valign="middle">
      <img src="docs/screenshots/gameplay-mobile.png" alt="Mobile gameplay screen" width="185" />
    </td>
    <td width="22.5%" align="center" valign="middle">
      <img src="docs/screenshots/home-mobile.png" alt="Mobile home screen" width="185" />
    </td>
  </tr>
</table>

---

## For Tinkerers & Contributors

Everything runs on **Python's standard library** (`ThreadingHTTPServer` + `sqlite3` WAL), **vanilla HTML/CSS/JS** (zero build step), and **Node.js `vm`** for JS hooks. Deep technical docs for the memory/clock engine live in **[CHRONICLE.md](CHRONICLE.md)**.

<details>
<summary><strong>Architecture & File Map</strong></summary>

| Component | File(s) | Role |
| :--- | :--- | :--- |
| **HTTP & SSE Server** | `server.py` | Threaded HTTP/SSE server, per-story locks, IP-pinned SSRF-safe proxy, auto-resuming generation jobs, optional `gzip`, Chronicle routes, `rewind-to-cursor`. |
| **Core Engine** | `harness.py` | Dataclasses (`Story`, `Scenario`, `StoryCard`, `MemoryItem`, `Script`, `Segment`), choice inheritance (depth 12), `${placeholder}` engine, token-budgeted context planner, TF-IDF Memory Bank, script detection & mutual exclusions, checkpoint-aware erase/rewind. |
| **Chronicle Engine** | `chronicle.py` | Built-in `native-chronicle` engine: clock, obligations, Inner Self++ NPC dossiers, echo guard, Auto-Cards++, checkpoints & rewind. See [CHRONICLE.md](CHRONICLE.md). |
| **SQLite Layer** | `db.py` | WAL-mode `data/ai_dungeon.db` (`scenarios` + cached `summary`, `stories`, split `story_history`, `kv` settings/tags). |
| **JS Hook Runner** | `script_runner.py` | Runs `library`/`input`/`context`/`output` hooks in Node.js `vm` (`--permission`, empty `env={}`, `--max-old-space-size=128`, `8 MB` caps, `1s`/`2.5s`/`3s`/`8s` timeouts). |
| **URL Importer** | `aidungeon_importer.mjs` | Optional headless-Firefox Playwright GraphQL interceptor for `play.aidungeon.com` (`65s` default budget). |
| **Frontend SPA** | `static/index.html`, `static/style.css`, `static/app.js` | Zero-build UI with SSE streaming, inline editor + `↶ Rewind`, Chronicle drawer, swipe retry carousel, and debounced auto-save. |

**Bundled & local data:** `scenarios/` (`tavern.json`, `station.json`) seeds fresh installs (default tags are built into `harness.py`). Runtime data stays gitignored under `data/` (`ai_dungeon.db`, `scripts/`, `logs/`).

</details>

<details>
<summary><strong>Context Budgeting & Memory Pipeline</strong></summary>

`build_context_plan()` defaults to `16,384` tokens (response length default: `320`), clamped to the active model's detected limit:

1. **Required (up to 70% after response budget & overhead):** `Front Memory`, `Last Action`, and active `Guide`/`Retry` notes are never dropped, followed by `Author's Note` → `Plot Essentials` → `World Description` → `AI Instructions` → `Story Summary`.
2. **Dynamic (remaining budget):** Story Cards (`~25%`, pinned then keyword-matched) → Memory Bank (`~25%` when enabled, TF-IDF ranked) → Story History (`~50%`, or `~75%` without Memory Bank, plus unused headroom), packed newest-first.
3. **Background Maintenance:** Memory Bank summarizes the oldest 6-segment chunk once `>= 12` unsummarized segments accumulate; Auto-Summarization refreshes the Story Summary every 15 segments while respecting manual edits.
4. **Cleanup & Probing:** Uses `llama.cpp` `/tokenize`, `/props`, and `/slots` (or `/v1/models` metadata) when available. Trims incomplete endings on length cutoff and strips leading overlaps unless **Raw Model Output** is enabled. Classifies reasoning models as `effort` (`off`–`xhigh`), `toggle` (`chat_template_kwargs.enable_thinking`), or `none`.

</details>

<details>
<summary><strong>Environment Variables</strong></summary>

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `PORT` | `7860` | Web UI port |
| `HOST` | `127.0.0.1` | Bind host (`0.0.0.0` for LAN, or use `--tailscale`) |
| `LLM_URL` | `http://127.0.0.1:8080` | Default OpenAI-compatible Base URI |
| `LLM_API_KEY` | *(optional)* | Default Bearer API key |
| `LLM_MODEL` | *(auto)* | Default model ID override |
| `LLM_PORT` | `8080` | Port checked by `start.sh status` for default `LLM_URL` |
| `TAILSCALE` | `0` | Set to `1` / `true` to bind your Tailscale IPv4 |
| `APP_AUTH_TOKEN` | *(optional)* | Bearer token required on non-loopback binds & state-changing `/api/*` routes |
| `ALLOW_UNAUTHENTICATED_NON_LOOPBACK` | `0` | Opt-in bypass for non-loopback binds without `APP_AUTH_TOKEN` (`start.sh`) |
| `ALLOWED_HOSTS` | *(optional)* | Comma-separated extra `Host` header values allowed by the server |
| `LLM_STREAM_DEADLINE_SECONDS` | `600` | Max duration (s) for a single streamed LLM generation (min `30`) |
| `REQUEST_BODY_TIMEOUT_SECONDS` | `15` | Socket read timeout (s) for incoming HTTP request bodies (min `1`) |
| `MAX_CONCURRENT_REQUESTS` | `64` | Global concurrent HTTP request cap (min `8`) |
| `MAX_CONCURRENT_SSE` | `16` | Global concurrent SSE stream cap (min `4`) |
| `IMPORT_TIMEOUT_MS` | `65000` | URL import timeout budget (ms) |
| `MAX_CONCURRENT_URL_IMPORTS` | `2` | Max concurrent Playwright URL imports |

</details>

<details>
<summary><strong>Running Tests & CI</strong></summary>

Tests run offline against local mock HTTP servers in isolated temp directories—no live LLM required.

```bash
npm test                                      # Python suites + JS syntax checks (CI)
python3 -m unittest discover -v -p "test_*.py" # test_harness.py + test_chronicle.py
./start.sh test                               # test_harness.py only
```

</details>

<details>
<summary><strong>Security & Trust Model</strong></summary>

- **No TLS or login UI:** Bind to `127.0.0.1` or a private overlay network like Tailscale. Non-loopback binds via `start.sh` require `APP_AUTH_TOKEN` (or explicit `--allow-unauthenticated`), and `ALLOWED_HOSTS` lets you whitelist additional `Host` headers.
- **API & SSRF protections:** State-changing routes enforce same-origin CSRF checks (`Origin`/`Host`, `Sec-Fetch-Site`), `Content-Type: application/json`, and a `10 MB` body cap. LLM URLs permit only `http://`/`https://` without embedded credentials, pin validated resolved IPs against DNS rebinding, block link-local, multicast, unspecified, IPv6 ULA (`fc00::/7`), IPv4-mapped unsafe, and cloud metadata addresses, and re-validate redirects (stripping `Authorization` cross-origin). Saved API keys are origin-scoped in plaintext inside `data/ai_dungeon.db` (gitignored; POSIX `0700` on `data/` and `0600` on the DB and `-wal`/`-shm` sidecars), or supplied via `LLM_API_KEY` without writing them to SQLite.
- **JS script caveat:** Node.js `vm` runs with `--permission`, empty `env={}`, `--max-old-space-size=128`, and `8 MB` stdin/stdout caps as guardrails—not a hardened security boundary against hostile JS. Only run scripts you trust.

</details>

---

<div align="center">

<br />

**[Run It Now](#run-it-in-30-seconds)** · **[Chronicle Docs](CHRONICLE.md)** · **[MIT License](LICENSE)**

<br />

</div>
