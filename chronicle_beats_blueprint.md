# Chronicle Beats / Arc Director — Blueprint

> [!NOTE]
> Design-only blueprint for future implementation. No repository files were modified.

## 1. Goal & Principles

Steer variable LLM output toward a semi-structured story without railroading or spoiling future acts:

1. **Hide future beats:** Only `active` beat(s) are injected into the narrator prompt; `locked` future beats stay backstage.
2. **State-gated progression:** The backstage updater (not the narrator) marks beats done using a quoted-evidence check and a `min_turns` floor.
3. **Script pressures, not scenes:** Escalate tension through time/turn limits and NPC agendas; on timeout, branch to `on_miss` rather than stalling.
4. **Opt-in per story:** Disabled by default so pure sandbox scenarios remain unchanged.
5. **Rewind-safe:** Stored inside `chronicle` state so existing checkpoint/rewind/epoch mechanisms cover it automatically.

---

## 2. Beat Lifecycle & Escalation

```mermaid
stateDiagram-v2
    [*] --> locked
    locked --> active: trigger met / prev done
    active --> active: hook (early) -> nudge (mid)
    active --> completed: done_when + evidence + min_turns
    active --> missed: max_turns or deadline exceeded
    active --> skipped: manual override
    missed --> active: branch to on_miss beat
    completed --> active: unlock next / branch_to
```

### Pacing Bands (per active beat)
| Band | Condition | Narrator Prompt Injection |
|---|---|---|
| `hook` | `turns_active < soft_turns` | Subtle objective + tone only |
| `nudge` | `soft_turns <= turns_active < max_turns` | Explicit escalation cue ("bring this tension to a head via NPC/environment") |
| `overdue` | `turns_active >= max_turns` (or linked obligation `missed`) | Trigger `on_miss` beat on next updater pass (or soft-close if no fallback) |

---

## 3. Data Schema

Add an optional `arc` block to `default_chronicle_state()` (`chronicle.py:515`):

```json
{
  "arc": {
    "enabled": false,
    "mode": "native",
    "title": "",
    "source": "manual",
    "current_act": 1,
    "beats": [
      {
        "id": "b1",
        "act": 1,
        "title": "The First Warning",
        "objective": "Establish the curse's midnight cost before the player leaves the tavern.",
        "tone": "tense, mysterious",
        "status": "active",
        "trigger": {
          "type": "start",
          "after_beat": "",
          "fact_contains": "",
          "min_day": null,
          "min_minutes": null,
          "npc_present": ""
        },
        "done_when": "The player witnesses or learns what happens at midnight.",
        "next_beat": "b2",
        "on_miss": "",
        "linked_obligation_id": "",
        "min_turns": 2,
        "soft_turns": 6,
        "max_turns": 12,
        "turns_active": 0,
        "activated_turn": 1,
        "completed_turn": null,
        "progress_note": "",
        "evidence": "",
        "locked_by_user": false,
        "spoiler": false
      }
    ]
  }
}
```

- `mode`: `"native"` (Tier 3) | `"outline"` (Tier 2) | `"auto"` (Tier 1).
- `status`: `"locked" | "active" | "completed" | "missed" | "skipped"`.
- `locked_by_user`: blocks the updater from changing status/fields when pinned by player.
- Keep `beats` capped (e.g., max 12–16) to keep updater JSON compact.

---

## 4. Three Authoring Tiers

| Tier | Who It's For | How `arc` Is Created |
|---|---|---|
| **Tier 1 — Auto-seeded** | Existing / imported scenarios (0 authoring) | One-shot backstage LLM call from `prompt` + `memory` + `story_cards` → 3–5 loose anchor beats (`mode: "auto"`). Triggered by UI button *"Generate Arc"* (never forced on start). |
| **Tier 2 — Outline-to-beats** | Lightly authored scenarios | Parse 4–6 plain bullets from a scenario field or `Story Beats` card into structured `beats` (`mode: "outline"`). |
| **Tier 3 — Chronicle-native** | Handcrafted scenarios (e.g., *The Golden Mark*, *The Black Dress*) | Scenario JSON ships `chronicle.arc` directly with authored `trigger`, `done_when`, `min_turns`/`max_turns`, `on_miss`, and `linked_obligation_id`. |

**Guardrail for Tier 1:** Keep auto-generated `objective` and `done_when` intentionally open-ended so the seeder doesn't invent unsupported lore.

---

## 5. Exact Code Integration Points

### `chronicle.py`
| Symbol | Line | Change |
|---|---:|---|
| `default_chronicle_state()` | `L515` | Add default disabled `arc` object (`enabled: False`, `beats: []`). |
| `ensure_chronicle_state()` | `L598` | Normalize/migrate existing stories missing `arc` without mutating active behavior. |
| `build_prompt_blocks()` | `L1186` | If `arc.enabled`, inject **only** `active` beat(s): `act`, `title`, `objective`, `tone`, pacing cue (`hook`/`nudge`), and any `progress_note`. Never inject `locked` future beats. |
| `build_updater_json_schema()` | `L1693` | Add optional `beat_updates` array: `{id, status, progress_note, evidence, branch_to}`. |
| `build_updater_messages()` | `L1908` | Include compact summary of `active` beats (+ candidate `locked` beats whose trigger may be ready) for the updater only. |
| `apply_updater_delta()` | `L2358` | Enforce `locked_by_user`, `min_turns`, non-empty `evidence` check before marking `completed`; increment `turns_active`; fire `next_beat` or `on_miss`; evaluate `trigger` rules on `locked` beats. |
| `apply_manual_override()` | `L3124` | Add `arc_toggle`, `beat_add`, `beat_update`, `beat_set_status`, `beat_delete`. |
| `save_checkpoint()` / `rewind_for_removed_segments()` | `L3406` / `L3446` | Ensure `arc` is deep-copied inside checkpoints (free if already snapshotting whole `chronicle` dict). |
| `build_chronicle_summary()` | `L3486` | Return `arc` summary with `locked` / `spoiler` titles & objectives redacted when `include_spoilers` is false. |
| *(new)* `build_arc_seed_messages()` | — | Prompt builder for Tier 1 auto-seed and Tier 2 outline compile. |

### `server.py`
- `PATCH /api/stories/<id>/chronicle`: already routes to `chronicle.apply_manual_override` — supports new beat patch ops with no new route needed.
- *(new)* `POST /api/stories/<id>/chronicle/arc/seed`: runs Tier 1 / Tier 2 LLM call (background or sync) with `_bump_chronicle_epoch(story_id)` guard so stale seeds are discarded on edit/rewind.
- Scenario import/creation: pass through optional `chronicle.arc` when present.

### `static/app.js` & `static/style.css`
- Extend `renderChronicleDrawer()` with a collapsible **Story Arc / Beats** section:
  - Toggle: `Arc Steering (On/Off)` + *"Generate Arc"* button (Tier 1).
  - Current Act badge + active beat card (`title`, `objective`, `turns_active / max_turns` bar, `Mark Done` / `Skip` / `Edit`).
  - Hidden/blurred future beats behind the existing `include_spoilers` toggle.
  - Inline `+ Add Beat` form wired through `patchChronicle()`.
- Reuse existing `.chronicle-row`, `.chronicle-badge`, `.chronicle-field`, `.chronicle-muted`.

---

## 6. Updater Guardrails (Preventing Premature Completion)

1. **Evidence required:** Updater must quote a short phrase from the latest segment(s) in `evidence`; empty evidence cannot transition `active → completed`.
2. **`min_turns` floor:** Ignore `completed` until `turns_active >= min_turns` (overrideable manually in UI).
3. **One transition per turn per beat:** Avoid cascading through Acts 1–4 on a single long turn.
4. **No narrator-side spoilers:** Narrator never receives `done_when` verbatim if it reveals a twist—only `objective` and `tone`.

---

## 7. Phased Rollout

1. **Phase 1 — Core Schema & Tier 3 (Native):**
   - `arc` state, normalization, `build_prompt_blocks`, `apply_manual_override`, `build_chronicle_summary`.
   - Unit tests in `test_chronicle.py`: hidden-beat filtering, `min_turns` floor, `on_miss` transition, rewind recovery.
   - Pilot by converting `Story Beats (4 Acts)` in *The Golden Mark* (`5a01ffda1e`) and *The Black Dress* (`ab385a4d6a`) into native `beats`.
2. **Phase 2 — Updater Gating:**
   - Extend `build_updater_json_schema`, `build_updater_messages`, `apply_updater_delta`.
   - Add evidence + `locked_by_user` checks and `turns_active` escalation.
3. **Phase 3 — Drawer UI:**
   - Add collapsible Beats section in `renderChronicleDrawer()`, spoiler masking, and manual controls.
4. **Phase 4 — Tier 1 & Tier 2 Seeding:**
   - Add `build_arc_seed_messages()` + `POST /api/stories/<id>/chronicle/arc/seed` + *"Generate Arc"* / *"Compile from Story Beats card"* UI button.

---

## 8. Open Decisions (Confirm Before Implementing)

- **Multi-active beats:** Allow parallel active beats (e.g., main plot + romance/subplot), or strictly 1 active beat at a time?
- **Narrator visibility of `done_when`:** Always backstage-only, or optional toggle for tight puzzle beats?
- **Seed trigger for Tier 1:** Manual button only (recommended), or optional prompt on first turn?
- **Scenario storage:** Store authored `arc` inside `scenario.chronicle_seed` (or similar field) so each new story gets a clean copy.
