from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chronicle
import harness
import server


class TestChronicleCore(unittest.TestCase):
    def _make_story(self, name: str = "Maya", opening: str = "") -> harness.Story:
        segs = []
        if opening:
            segs.append(harness.Segment(id="o1", kind="opening", text=opening))
        return harness.Story(
            id="ch_test",
            title="Campus Morning",
            character_name=name,
            segments=segs,
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )

    def test_clock_and_obligations_natural_progression(self) -> None:
        st = self._make_story()
        chronicle.apply_updater_delta(
            st,
            {
                "time": {
                    "set_day": 1,
                    "set_minutes": 495,  # 08:15
                    "delta_minutes": 0,
                    "date_label": "Mon, Oct 14",
                    "location": "Dorm Room",
                    "weather": "Crisp",
                    "world_note": "Morning rush starting",
                },
                "obligations_upsert": [
                    {
                        "title": "Morning lecture",
                        "kind": "routine",
                        "due_day": 1,
                        "due_minutes": 540,  # 09:00
                        "note": "Prof. Lin takes attendance",
                    }
                ],
            },
        )
        blocks = chronicle.build_prompt_blocks(st)
        self.assertIn("Mon, Oct 14 · 08:15 (Morning)", blocks["volatile_tail"])
        self.assertIn("Morning lecture [UPCOMING, in 45m]", blocks["volatile_tail"])

        # Fool around for 60 minutes -> now 09:15 (15m late)
        chronicle.apply_updater_delta(
            st,
            {"time": {"delta_minutes": 60, "reason": "goofing off with roommates"}},
        )
        blocks = chronicle.build_prompt_blocks(st)
        self.assertIn("09:15", blocks["volatile_tail"])
        self.assertIn("[LATE, 15m late]", blocks["volatile_tail"])

        # Skip past midnight -> Day 2, obligation becomes missed
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 15 * 60}})
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["clock"]["day"], 2)
        self.assertEqual(ch["obligations"][0]["status"], "missed")

    def test_daily_time_range_routine_rollover_and_update(self) -> None:
        st = self._make_story()
        chronicle.apply_manual_override(
            st,
            {
                "clock": {"day": 1, "minutes": 480},  # D1 08:00
                "obligation_add": {
                    "title": "Work",
                    "kind": "routine",
                    "due_day": 1,
                    "due_minutes": 540,   # 09:00
                    "end_minutes": 1020,  # 17:00
                    "repeat": "everyday",
                    "note": "Harbor café shift",
                },
            },
        )
        ui = chronicle.build_chronicle_summary(st)
        ob = ui["obligations"][0]
        self.assertEqual(ob["repeat"], "daily")
        self.assertEqual(ob["status"], "upcoming")
        self.assertEqual(ob["time_range"], "09:00–17:00")
        self.assertEqual(ob["note"], "Harbor café shift")
        tail = chronicle.build_prompt_blocks(st)["volatile_tail"]
        self.assertIn("daily 09:00–17:00", tail)
        self.assertIn("Harbor café shift", tail)

        # Mid-shift (D1 11:00) -> active (due_now) with ends-in label
        chronicle.apply_manual_override(st, {"clock": {"day": 1, "minutes": 660}})
        ui = chronicle.build_chronicle_summary(st)
        self.assertEqual(ui["obligations"][0]["status"], "due_now")
        self.assertEqual(ui["obligations"][0]["relative"], "ends in 6h")

        # Past end (D1 18:00) -> late
        chronicle.apply_manual_override(st, {"clock": {"day": 1, "minutes": 1080}})
        self.assertEqual(chronicle.build_chronicle_summary(st)["obligations"][0]["status"], "late")

        # Next morning without marking done (D2 07:00) -> rolls over to D2 upcoming
        chronicle.apply_manual_override(st, {"clock": {"day": 2, "minutes": 420}})
        ui = chronicle.build_chronicle_summary(st)
        self.assertEqual(ui["obligations"][0]["due_day"], 2)
        self.assertEqual(ui["obligations"][0]["status"], "upcoming")
        self.assertEqual(ui["obligations"][0]["relative"], "in 2h")

        # Mark done on D2 -> stays done on D2 with next_label, resets on D3
        oid = ui["obligations"][0]["id"]
        chronicle.apply_manual_override(st, {"obligation_status": {"id": oid, "status": "done"}})
        ui = chronicle.build_chronicle_summary(st)
        self.assertEqual(ui["obligations"][0]["status"], "done")
        self.assertEqual(ui["obligations"][0]["next_label"], "next D3 09:00")
        chronicle.apply_manual_override(st, {"clock": {"day": 3, "minutes": 510}})  # D3 08:30
        ui = chronicle.build_chronicle_summary(st)
        self.assertEqual(ui["obligations"][0]["due_day"], 3)
        self.assertEqual(ui["obligations"][0]["status"], "upcoming")

        # Edit to overnight shift 22:00–06:00, update description, and verify active across midnight
        chronicle.apply_manual_override(
            st,
            {"obligation_update": {"id": oid, "due_day": 3, "due_minutes": 1320, "end_minutes": 360, "repeat": "daily", "note": "Night security"}},
        )
        chronicle.apply_manual_override(st, {"clock": {"day": 4, "minutes": 120}})  # D4 02:00
        ui = chronicle.build_chronicle_summary(st)
        self.assertEqual(ui["obligations"][0]["due_day"], 3)
        self.assertEqual(ui["obligations"][0]["status"], "due_now")
        self.assertEqual(ui["obligations"][0]["relative"], "ends in 4h")
        self.assertEqual(ui["obligations"][0]["note"], "Night security")
        chronicle.apply_manual_override(st, {"obligation_update": {"id": oid, "note": ""}})
        self.assertEqual(chronicle.build_chronicle_summary(st)["obligations"][0]["note"], "")
        chronicle.apply_manual_override(st, {"clock": {"day": 4, "minutes": 600}})  # D4 10:00 (> 06:00+3h)
        ui = chronicle.build_chronicle_summary(st)
        self.assertEqual(ui["obligations"][0]["due_day"], 4)
        self.assertEqual(ui["obligations"][0]["status"], "upcoming")

    def test_inner_self_characters_ops_and_anti_omniscience(self) -> None:
        st = self._make_story(name="Maya")
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600, "location": "Courtyard"},
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Elena",
                        "role": "Roommate",
                        "voice": "Dry, teasing, quick with excuses",
                        "goal": "Convince Maya to skip class",
                        "mood": "Mischievous",
                        "thought": "She'll cave if I mention the bakery.",
                        "relationship": "Close friend, mild enabler",
                        "knows_add": ["Maya stayed up late"],
                        "does_not_know_add": ["Maya failed the last quiz"],
                        "present": True,
                        "memory_add": "Suggested skipping the 09:00 lecture.",
                    },
                    {
                        "op": "upsert",
                        "name": "Captain Voss",
                        "role": "Watch Captain",
                        "location": "North Gate",
                        "offscreen_status": "Reviewing patrol logs",
                        "present": False,
                    },
                ],
            },
        )
        blocks = chronicle.build_prompt_blocks(st)
        self.assertIn("**Elena**", blocks["volatile_tail"])
        self.assertIn("Does NOT know: Maya failed the last quiz", blocks["volatile_tail"])
        self.assertIn("Captain Voss", blocks["volatile_tail"])
        self.assertIn("## Elsewhere / Offscreen", blocks["volatile_tail"])

        # Learned fact moves out of does_not_know; rename preserves alias; delete removes
        chronicle.apply_updater_delta(
            st,
            {
                "characters": [
                    {"op": "upsert", "name": "Elena", "knows_add": ["Maya failed the last quiz"]},
                    {"op": "rename", "old_name": "Elena", "name": "Elena Ward"},
                    {"op": "delete", "name": "Captain Voss"},
                ]
            },
        )
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(len(ch["characters"]), 1)
        elena = next(iter(ch["characters"].values()))
        self.assertEqual(elena["name"], "Elena Ward")
        self.assertIn("Elena", elena["aliases"])
        self.assertEqual(elena["does_not_know"], [])

        # Spoilers hidden by default in UI summary
        pub = chronicle.build_chronicle_summary(st)
        self.assertEqual(pub["characters"][0]["thought"], "")
        self.assertTrue(pub["characters"][0]["thought_hidden"])
        priv = chronicle.build_chronicle_summary(st, include_spoilers=True)
        self.assertIn("bakery", priv["characters"][0]["thought"])

    def test_auto_cards_scanner_cooldown_and_locks(self) -> None:
        st = self._make_story(
            name="Maya",
            opening="Maya woke up in Alderbrook before Monday morning.",
        )
        st.story_cards.append(
            harness.StoryCard(id="c1", title="Library", card_type="Location", keys="Library", entry="Quiet hall.")
        )
        st.segments.extend([
            harness.Segment(id="a1", kind="ai", text="They met Rowan near the Iron Lantern and Rowan smiled."),
            harness.Segment(id="a2", kind="ai", text="Later Rowan checked the Library near Alderbrook."),
            harness.Segment(id="a3", kind="ai", text="Everyone in the hall spoke of Rowan and Iron Lantern."),
        ])
        ch = chronicle.ensure_chronicle_state(st)
        cands = chronicle.scan_card_candidates(st, ch)
        self.assertIn("Rowan", cands)
        self.assertNotIn("Alderbrook", cands)  # opening ban
        self.assertNotIn("Library", cands)     # existing card
        self.assertNotIn("Maya", cands)        # protagonist

        # Default cooldown is 10 -> turn 1 should not trigger card generation
        res1 = chronicle.apply_updater_delta(
            st,
            {"new_card_requests": [{"title": "Rowan", "type": "Character"}]},
        )
        self.assertEqual(res1["new_card_requests"], [])

        # Lock Library card -> card_memory_adds must ignore it
        chronicle.apply_manual_override(st, {"toggle_card_lock": {"card_id": "c1", "locked": True}})
        chronicle.apply_updater_delta(
            st,
            {"card_memory_adds": [{"card_title": "Library", "note": "Should be ignored"}]},
        )
        self.assertNotIn("c1", ch["card_memories"])

        # Unlock + exceed tiny memory limit -> triggers compression request
        chronicle.apply_manual_override(
            st,
            {
                "toggle_card_lock": {"card_id": "c1", "locked": False},
                "config": {"card_cooldown": 2, "card_memory_limit": 400},
            },
        )
        ch["turns_since_card"] = 1
        res2 = chronicle.apply_updater_delta(
            st,
            {
                "new_card_requests": [{"title": "Rowan", "type": "Character"}],
                "card_memory_adds": [
                    {"card_title": "Library", "note": "a" * 180},
                    {"card_title": "Library", "note": "b" * 180},
                    {"card_title": "Library", "note": "c" * 180},
                ],
            },
        )
        self.assertEqual(len(res2["new_card_requests"]), 1)
        self.assertEqual(res2["new_card_requests"][0]["title"], "Rowan")
        self.assertEqual(len(res2["compress_cards"]), 1)

    def test_echo_guard_conservative(self) -> None:
        texts = [
            "Maya glanced toward the door. A cold quiet settled over them.",
            "Elena looked at Maya again. A cold quiet settled over the room.",
            "Maya poured tea slowly. A cold quiet settled between them.",
        ]
        echoes = chronicle.detect_echoes(texts, ignore_tokens={"maya", "elena"})
        self.assertTrue(any("cold quiet settled" in e for e in echoes), echoes)
        self.assertFalse(any("maya" in e for e in echoes), echoes)

        # Only 2 turns repeating -> should NOT nag
        two_turns = [
            "The bells rang twice across the street.",
            "The bells rang twice near the plaza.",
            "Rain tapped softly on the window glass.",
        ]
        self.assertEqual(chronicle.detect_echoes(two_turns), [])

    def test_player_snapshot_omitted_when_empty(self) -> None:
        st = self._make_story()
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 2}})
        blocks = chronicle.build_prompt_blocks(st)
        self.assertNotIn("Protagonist Snapshot", blocks["volatile_tail"])
        chronicle.apply_updater_delta(
            st,
            {"player": {"attire": "starched maid uniform", "condition": "short of breath", "carrying": ["silver tray"]}},
        )
        blocks = chronicle.build_prompt_blocks(st)
        self.assertIn("starched maid uniform", blocks["volatile_tail"])
        self.assertIn("silver tray", blocks["volatile_tail"])

    def test_context_plan_cache_friendly_and_undo_rewinds(self) -> None:
        st = self._make_story(name="Kael", opening="You stand in the marble corridor.")
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 2, "set_minutes": 720, "location": "West Hall"},
                "facts_add": ["The king's seal is broken."],
                "timeline_entry": "Kael discovered the broken seal at noon.",
            },
        )
        plan = harness.build_context_plan(st)
        # Chronicle facts & timeline stay out of Message 0 (system) for KV-cache prefix stability
        self.assertNotIn("Established Facts", plan["messages"][0]["content"])
        self.assertNotIn("Timeline", plan["messages"][0]["content"])
        self.assertIn("Established Facts", plan["messages"][-1]["content"])
        self.assertIn("Timeline", plan["messages"][-1]["content"])
        self.assertIn("Chronicle Scene", plan["messages"][-1]["content"])
        section_keys = {s["key"] for s in plan["sections"]}
        self.assertIn("chronicle_static", section_keys)
        self.assertIn("chronicle_state", section_keys)

        # Undo atomically rewinds Chronicle state
        harness.push_undo_snapshot(st)
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 180}, "facts_add": ["Temporary fact."]})
        self.assertEqual(chronicle.ensure_chronicle_state(st)["clock"]["minutes"], 900)
        self.assertTrue(harness.undo_story(st))
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["clock"]["minutes"], 720)
        self.assertNotIn("Temporary fact.", ch["facts"])

    def test_mutual_exclusions_and_registry(self) -> None:
        scripts = harness.list_scripts()
        self.assertEqual(scripts[0]["id"], chronicle.NATIVE_CHRONICLE_ID)
        loaded = harness.load_script(chronicle.NATIVE_CHRONICLE_ID)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.id, chronicle.NATIVE_CHRONICLE_ID)

        reconciled = harness.reconcile_community_scripts([
            {"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True},
            {"script_id": "community-inner-self", "enabled": True},
            {"script_id": "community-auto-cards", "enabled": True},
            {"script_id": "community-toolbox", "enabled": True},
        ])
        by_id = {x["script_id"]: x["enabled"] for x in reconciled}
        self.assertTrue(by_id[chronicle.NATIVE_CHRONICLE_ID])
        self.assertFalse(by_id["community-inner-self"])
        self.assertFalse(by_id["community-auto-cards"])
        self.assertTrue(by_id["community-toolbox"])

    def test_playtest_regressions_fixes(self) -> None:
        long_opening = ("Intro filler. " * 45) + "The night was quiet until Ellie Fisher poured wine after dark."
        st = self._make_story(name="Alex", opening=long_opening)
        st.story_cards.append(
            harness.StoryCard(id="apt1", title="Ellie's Apartment", card_type="Location", keys="Ellie's Apartment", entry="Small flat.")
        )
        ch = chronicle.ensure_chronicle_state(st)
        msgs = chronicle.build_updater_messages(st, ch, "She sighed into her glass.")
        self.assertIn("current_clock=UNSET", msgs[1]["content"])
        self.assertIn("poured wine after dark", msgs[1]["content"])

        # Short delta logs "+3m" (never "+now"), placeholder "unknown" ignored, near-dups dropped
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 1320, "delta_minutes": 3, "weather": "unknown", "location": "Ellie's Apartment"},
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Ellie Fisher",
                        "present": True,
                        "knows_add": [
                            "The protagonist is her safe harbor",
                            "The protagonist's presence is her safe harbor",
                        ],
                        "memory_add": "Shared a quiet drink together after work.",
                    }
                ],
                "card_memory_adds": [
                    {"card_title": "Ellie's Apartment", "note": "The tension shifted from playful to intense."},
                    {"card_title": "Ellie's Apartment", "note": "The tension shifted from playful to deeply intense."},
                ],
            },
        )
        self.assertEqual(ch["clock"]["weather"], "")
        self.assertEqual(ch["clock"]["minutes"], 1323)
        self.assertIn("+3m", ch["last_update_log"][-1]["message"])
        self.assertNotIn("+now", ch["last_update_log"][-1]["message"])
        elena = ch["characters"]["ellie_fisher"]
        self.assertEqual(len(elena["knows"]), 1)
        self.assertEqual(ch["card_memories"]["apt1"]["memory"].count("[D1"), 1)

        # Card memories for current clock.location inject even when triggered_card_ids is empty
        blocks = chronicle.build_prompt_blocks(st, triggered_card_ids=set())
        self.assertIn("Elapsed: +3m", blocks["volatile_tail"])
        self.assertIn("## Card Memories", blocks["volatile_tail"])

        # Tracked NPC named in opening is NOT blocked from Auto-Cards creation
        ch["opening_banned"] = ["Ellie Fisher", "Intro"]
        ch["turns_since_card"] = 10
        st.segments.extend([
            harness.Segment(id="a1", kind="ai", text="Ellie Fisher laughed softly."),
            harness.Segment(id="a2", kind="ai", text="Ellie Fisher poured another glass."),
            harness.Segment(id="a3", kind="ai", text="Ellie Fisher leaned on the counter."),
        ])
        cands = chronicle.scan_card_candidates(st, ch)
        self.assertIn("Ellie Fisher", cands)
        res = chronicle.apply_updater_delta(
            st,
            {"new_card_requests": [{"title": "Ellie Fisher", "type": "Character"}]},
        )
        self.assertEqual(res["new_card_requests"], [{"title": "Ellie Fisher", "type": "Character"}])

    def test_unnamed_character_rename_prevents_duplicate_present_entries(self) -> None:
        """
        Turn 1: Unknown character appears (present: true, keyed under unnamed slug).
        Turn 2: Character gives their name (same entry renamed, history preserved, no duplicate).
        Turn 3: Character walks offscreen (single entry has present: false and routes to Elsewhere).
        """
        st = self._make_story(name="Alex", opening="You enter a dimly lit tavern.")
        
        # Turn 1: Unknown character appears
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 720, "location": "Tavern"},
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Unknown",
                        "role": "Mysterious figure",
                        "mood": "Cautious",
                        "goal": "Avoid attention",
                        "present": True,
                        "memory_add": "Sat in the corner hooded.",
                    }
                ],
            },
        )
        ch = chronicle.ensure_chronicle_state(st)
        
        # Verify initial state: one character under "unknown" slug
        self.assertEqual(len(ch["characters"]), 1)
        self.assertIn("unknown", ch["characters"])
        stranger = ch["characters"]["unknown"]
        self.assertTrue(stranger["present"])
        self.assertEqual(stranger["name"], "Unknown")
        
        # Verify prompt explicitly instructs LLM to rename unnamed NPCs instead of upserting duplicates
        messages = chronicle.build_updater_messages(st, ch, "The hooded figure smiles. 'Call me Kael.'")
        sys_prompt = next(m["content"] for m in messages if m["role"] == "system")
        self.assertIn('op: "rename"', sys_prompt)
        self.assertIn("old_name", sys_prompt)
        self.assertIn("unnamed NPC", sys_prompt)
        self.assertIn("do NOT create a duplicate via `upsert`", sys_prompt)

        # Turn 2: Character reveals their name (should rename, not duplicate)
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"delta_minutes": 15},
                "characters": [
                    {
                        "op": "rename",
                        "old_name": "Unknown",
                        "name": "Kael",
                    }
                ],
            },
        )
        
        # Turn 2b: Update the renamed character with new information
        chronicle.apply_updater_delta(
            st,
            {
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Kael",
                        "relationship": "Protector",
                        "knows_add": ["Alex is new in town"],
                        "present": True,
                        "memory_add": "Introduced themselves as Kael.",
                    }
                ],
            },
        )
        ch = chronicle.ensure_chronicle_state(st)
        
        # Verify rename: still one character, keyed under "kael", old name in aliases
        self.assertEqual(len(ch["characters"]), 1)
        self.assertIn("kael", ch["characters"])
        self.assertNotIn("unknown", ch["characters"])
        
        kael = ch["characters"]["kael"]
        self.assertEqual(kael["name"], "Kael")
        self.assertIn("Unknown", kael["aliases"])
        self.assertTrue(kael["present"])
        self.assertEqual(kael["relationship"], "Protector")
        self.assertIn("Alex is new in town", kael["knows"])
        self.assertTrue(any("Introduced themselves as Kael" in m for m in kael["memories"]))
        self.assertTrue(any("Sat in the corner hooded" in m for m in kael["memories"]))
        
        # Verify no duplicate entry created
        self.assertEqual(len(ch["characters"]), 1, "Rename should not create duplicate entry")
        
        # Turn 3: Character walks offscreen
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"delta_minutes": 30},
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Kael",
                        "present": False,
                        "location": "Kitchen",
                        "offscreen_status": "Preparing food",
                    }
                ],
            },
        )
        ch = chronicle.ensure_chronicle_state(st)
        
        # Verify single entry with present: false
        self.assertEqual(len(ch["characters"]), 1)
        kael = ch["characters"]["kael"]
        self.assertFalse(kael["present"])
        self.assertEqual(kael["location"], "Kitchen")
        
        # Verify routing: character should be in Elsewhere / Offscreen, not Active Characters
        blocks = chronicle.build_prompt_blocks(st)
        self.assertNotIn("## Active Characters", blocks["volatile_tail"])
        self.assertIn("## Elsewhere / Offscreen", blocks["volatile_tail"])
        self.assertIn("Kael", blocks["volatile_tail"])

    def test_checkpoint_rewind_on_erase_and_erase_to_here(self) -> None:
        st = self._make_story(name="Alex", opening="Opening scene.")
        seg1 = harness.Segment(id="a1", kind="ai", text="Turn one.")
        seg2 = harness.Segment(id="a2", kind="ai", text="Turn two.")
        seg3 = harness.Segment(id="a3", kind="ai", text="Turn three.")
        st.segments.extend([seg1, seg2, seg3])

        # Turn 1 baseline
        chronicle.save_checkpoint(st, seg1.id)
        chronicle.apply_updater_delta(st, {"time": {"set_day": 1, "set_minutes": 1260, "delta_minutes": 5}, "facts_add": ["Fact 1"]})
        # Turn 2 + auto-created card
        chronicle.save_checkpoint(st, seg2.id)
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 30}, "facts_add": ["Fact 2"]})
        st.story_cards.append(harness.StoryCard(id="auto2", title="AutoCard2", entry="Auto."))
        chronicle.record_checkpoint_created_card(st, seg2.id, "auto2")
        # Turn 3
        chronicle.save_checkpoint(st, seg3.id)
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 60}, "facts_add": ["Fact 3"]})

        # Erase last segment (seg3) -> rewinds to post-Turn-2 (1295, Fact 1+2, AutoCard2 kept)
        self.assertTrue(harness.erase_last_segment(st))
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["clock"]["minutes"], 1295)
        self.assertEqual(ch["facts"], ["Fact 1", "Fact 2"])
        self.assertEqual(ch["turn_count"], 2)
        self.assertTrue(any(c.id == "auto2" for c in st.story_cards))

        # Erase to seg2 -> rewinds to post-Turn-1 (1265, Fact 1 only, AutoCard2 removed!)
        self.assertEqual(harness.erase_to_here(st, seg2.id), 1)
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["clock"]["minutes"], 1265)
        self.assertEqual(ch["facts"], ["Fact 1"])
        self.assertEqual(ch["turn_count"], 1)
        self.assertFalse(any(c.id == "auto2" for c in st.story_cards))

    def test_existing_card_descriptions_seeded_only_on_init(self) -> None:
        st = self._make_story(name="Alex", opening="Morning at the tavern.")
        st.story_cards.append(
            harness.StoryCard(
                id="npc_mara",
                title="Mara",
                card_type="Character",
                keys="Mara,innkeeper",
                entry="Mara owns the Red Lantern tavern and opens at 07:00 daily.",
                description="Alex's older sister; sharp-tongued but protective.",
            )
        )
        ch = chronicle.ensure_chronicle_state(st)
        self.assertFalse(ch["initialized"])

        init_msgs = chronicle.build_updater_messages(st, ch, "You wipe down the bar.")
        init_sys = next(m["content"] for m in init_msgs if m["role"] == "system")
        init_user = next(m["content"] for m in init_msgs if m["role"] == "user")
        self.assertIn("EXISTING CARDS ON INIT", init_sys)
        self.assertIn("Mara owns the Red Lantern tavern", init_user)
        self.assertIn("Alex's older sister", init_user)

        ch["initialized"] = True
        later_msgs = chronicle.build_updater_messages(st, ch, "A customer orders ale.")
        later_user = next(m["content"] for m in later_msgs if m["role"] == "user")
        self.assertNotIn("Mara owns the Red Lantern tavern", later_user)
        self.assertNotIn("Alex's older sister", later_user)
        self.assertIn('"Mara" (Character)', later_user)

    def test_prompt_limits_scale_with_budget_and_keep_newest_knowledge(self) -> None:
        st = self._make_story(name="Alex", opening="Opening.")
        ch = chronicle.ensure_chronicle_state(st)
        ch["initialized"] = True
        ch["timeline"] = [
            {"day": 1, "minutes": i, "stamp": f"D1 00:{i:02d}", "summary": f"Event {i}"}
            for i in range(40)
        ]
        ch["characters"]["mara"] = {
            "name": "Mara",
            "present": True,
            "knows": [f"Know {i}" for i in range(12)],
            "does_not_know": [f"Unknown {i}" for i in range(12)],
            "memories": [f"Mem {i}" for i in range(12)],
        }

        small = chronicle.build_prompt_blocks(st, prompt_budget=4096)
        self.assertIn("Know 11", small["volatile_tail"])
        self.assertNotIn("Know 0;", small["volatile_tail"])
        self.assertIn("Unknown 11", small["volatile_tail"])
        self.assertNotIn("Unknown 0;", small["volatile_tail"])
        self.assertIn("Event 39", small["static_prefix"])
        self.assertNotIn("Event 10", small["static_prefix"])
        self.assertNotIn("Mem 0", small["volatile_tail"])

        large = chronicle.build_prompt_blocks(st, prompt_budget=32768)
        self.assertIn("Know 11", large["volatile_tail"])
        self.assertIn("Know 4", large["volatile_tail"])
        self.assertNotIn("Know 3;", large["volatile_tail"])
        self.assertIn("Unknown 11", large["volatile_tail"])
        self.assertIn("Unknown 4", large["volatile_tail"])
        self.assertNotIn("Unknown 3;", large["volatile_tail"])
        self.assertIn("Event 39", large["static_prefix"])
        self.assertIn("Event 32", large["static_prefix"])
        self.assertNotIn("Event 31]", large["static_prefix"])
        self.assertIn("Mem 11", large["volatile_tail"])
        self.assertIn("Mem 6", large["volatile_tail"])
        self.assertNotIn("Mem 5 /", large["volatile_tail"])

    def test_manual_obligations_preserved_across_rewind(self) -> None:
        st = self._make_story(name="Alex", opening="Morning.")
        seg1 = harness.Segment(id="a1", kind="ai", text="Turn one.")
        seg2 = harness.Segment(id="a2", kind="ai", text="Turn two.")
        seg3 = harness.Segment(id="a3", kind="ai", text="Turn three.")
        st.segments.extend([seg1, seg2, seg3])

        chronicle.save_checkpoint(st, seg1.id)
        chronicle.apply_updater_delta(st, {"time": {"set_day": 2, "set_minutes": 480, "delta_minutes": 5}})
        chronicle.save_checkpoint(st, seg2.id)
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 75}})  # D2 09:20 (inside 09:00-15:00)

        # User manually adds daily College 09:00-15:00 AFTER seg1/seg2 checkpoints exist
        summary = chronicle.apply_manual_override(
            st,
            {
                "obligation_add": {
                    "title": "College",
                    "kind": "routine",
                    "due_day": 2,
                    "due_minutes": 540,
                    "end_minutes": 900,
                    "repeat": "daily",
                    "note": "Morning lectures",
                }
            },
        )
        ob_id = summary["obligations"][0]["id"]
        self.assertEqual(summary["obligations"][0]["status"], "due_now")

        # Update description before rewinding seg2 -> update should survive rewind, status refreshed to D2 08:05
        chronicle.apply_manual_override(
            st,
            {"obligation_update": {"id": ob_id, "note": "CS lectures"}},
        )
        chronicle.rewind_for_removed_segments(st, [seg2.id])
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(len(ch["obligations"]), 1)
        ob = ch["obligations"][0]
        self.assertEqual(ob["id"], ob_id)
        self.assertEqual(ob["repeat"], "daily")
        self.assertEqual(ob["end_minutes"], 900)
        self.assertEqual(ob["note"], "CS lectures")
        self.assertEqual(ob["status"], "upcoming")

        # Cancel status manually -> survives rewind
        chronicle.apply_manual_override(
            st,
            {"obligation_status": {"id": ob_id, "status": "cancelled"}},
        )
        chronicle.rewind_for_removed_segments(st, [seg2.id])
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["obligations"][0]["status"], "cancelled")

        # Delete manual obligation -> rewinding seg1 must NOT resurrect it
        chronicle.save_checkpoint(st, seg3.id)
        chronicle.apply_manual_override(st, {"obligation_delete": ob_id})
        chronicle.rewind_for_removed_segments(st, [seg1.id])
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["obligations"], [])

    def test_86_harness_delete_segment_and_empty_undo_rewind_chronicle(self) -> None:
        st = self._make_story(name="Alex", opening="You wake up at dawn.")
        st.segments.append(harness.Segment(id="u1", kind="do", text="You walk to the plaza."))
        st.segments.append(harness.Segment(id="a1", kind="ai", text="You arrive at noon."))
        chronicle.save_checkpoint(st, "a1")
        chronicle.apply_updater_delta(st, {"time": {"set_day": 1, "set_minutes": 720, "location": "Plaza"}})
        st.story_cards.append(harness.StoryCard(id="ac1", title="Plaza", card_type="Location", keys="Plaza", entry="Busy square."))
        chronicle.record_checkpoint_created_card(st, "a1", "ac1")

        # delete_segment_by_id must rewind Chronicle and drop auto-created card
        self.assertTrue(harness.delete_segment_by_id(st, "a1"))
        self.assertFalse(chronicle.ensure_chronicle_state(st)["initialized"])
        self.assertEqual(st.story_cards, [])

        # Empty-undo-stack fallback in undo_story must also rewind Chronicle
        st.undo_stack.clear()
        st.segments.append(harness.Segment(id="a2", kind="ai", text="Dusk falls."))
        chronicle.save_checkpoint(st, "a2")
        chronicle.apply_updater_delta(st, {"time": {"set_day": 1, "set_minutes": 1080, "weather": "Fog"}})
        st.story_cards.append(harness.StoryCard(id="ac2", title="Foggy Alley", card_type="Location", keys="Alley", entry="Damp."))
        chronicle.record_checkpoint_created_card(st, "a2", "ac2")
        self.assertTrue(harness.undo_story(st))
        self.assertFalse(chronicle.ensure_chronicle_state(st)["initialized"])
        self.assertEqual(st.story_cards, [])

    def test_88_characters_bounded_in_updater_and_pruned(self) -> None:
        st = self._make_story(name="Alex", opening="A crowded festival begins.")
        st.story_cards.append(
            harness.StoryCard(id="card_npc", title="LinkedNPC", card_type="Character", keys="LinkedNPC", entry="Important ally.")
        )
        ch = chronicle.ensure_chronicle_state(st)
        ch["initialized"] = True
        for i in range(105):
            ch["characters"][f"minor_{i}"] = {
                "name": f"Minor{i}",
                "aliases": [],
                "role": "Villager",
                "mood": "Neutral",
                "goal": "",
                "relationship": "",
                "knows": [],
                "does_not_know": [],
                "location": "Town",
                "offscreen_status": "",
                "last_seen": f"D1 00:{i % 60:02d}",
                "last_seen_day": 1,
                "last_seen_minutes": i % 60,
                "memories": [],
                "present": False,
            }
        ch["characters"]["present_npc"] = {
            "name": "PresentNPC",
            "aliases": [],
            "role": "Companion",
            "mood": "Alert",
            "goal": "Help",
            "relationship": "Friend",
            "knows": [],
            "does_not_know": [],
            "location": "Plaza",
            "offscreen_status": "",
            "last_seen": "D2 10:00",
            "last_seen_day": 2,
            "last_seen_minutes": 600,
            "memories": [],
            "present": True,
        }
        ch["characters"]["mentioned_npc"] = {
            "name": "MentionedNPC",
            "aliases": [],
            "role": "Scout",
            "mood": "Calm",
            "goal": "",
            "relationship": "",
            "knows": [],
            "does_not_know": [],
            "location": "Gate",
            "offscreen_status": "",
            "last_seen": "D1 00:01",
            "last_seen_day": 1,
            "last_seen_minutes": 1,
            "memories": [],
            "present": False,
        }
        ch["characters"]["linked_npc"] = {
            "name": "LinkedNPC",
            "aliases": [],
            "role": "Merchant",
            "mood": "Calm",
            "goal": "",
            "relationship": "",
            "knows": [],
            "does_not_know": [],
            "location": "Market",
            "offscreen_status": "",
            "last_seen": "D1 00:00",
            "last_seen_day": 1,
            "last_seen_minutes": 0,
            "memories": [],
            "present": False,
        }
        msgs = chronicle.build_updater_messages(st, ch, "MentionedNPC waves from across the street.")
        user_msg = msgs[1]["content"]
        lines = user_msg.splitlines()
        start_i = lines.index("Tracked NPCs:") + 1
        tracked_lines = []
        for ln in lines[start_i:]:
            if not ln.startswith("- "):
                break
            tracked_lines.append(ln)
        self.assertLessEqual(len(tracked_lines), chronicle._MAX_CHARACTERS_IN_UPDATER)
        tracked_blob = "\n".join(tracked_lines)
        self.assertIn("PresentNPC", tracked_blob)
        self.assertIn("MentionedNPC", tracked_blob)
        self.assertIn("Other tracked NPCs (names only):", user_msg)

        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 5}})
        self.assertLessEqual(len(ch["characters"]), chronicle._MAX_TRACKED_CHARACTERS)
        self.assertIn("present_npc", ch["characters"])
        self.assertIn("linked_npc", ch["characters"])

    def test_89_rename_collision_merge_pc_guard_and_sibling_fields(self) -> None:
        st = self._make_story(name="Maya", opening="Rain falls.")
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600},
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Unknown",
                        "mood": "Guarded",
                        "knows_add": ["Maya dropped a coin"],
                        "memory_add": "Watched from the doorway.",
                        "present": True,
                    },
                    {
                        "op": "upsert",
                        "name": "Kael",
                        "voice": "Low, gravelly",
                        "does_not_know_add": ["Maya dropped a coin"],
                        "memory_add": "Previously worked at the docks.",
                        "present": False,
                    },
                ],
            },
        )
        # Attempt to rename Unknown to protagonist Maya must be ignored
        chronicle.apply_updater_delta(
            st,
            {"characters": [{"op": "rename", "old_name": "Unknown", "name": "Maya"}]},
        )
        ch = chronicle.ensure_chronicle_state(st)
        self.assertIn("unknown", ch["characters"])
        self.assertNotIn("maya", ch["characters"])

        # Rename Unknown -> Kael (collision!) with sibling fields must merge & apply sibling fields
        chronicle.apply_updater_delta(
            st,
            {
                "characters": [
                    {
                        "op": "rename",
                        "old_name": "Unknown",
                        "name": "Kael",
                        "mood": "Relieved",
                        "thought": "No need to hide anymore.",
                        "knows_add": ["Maya is looking for the key"],
                        "memory_add": "Pulled back his hood.",
                        "present": True,
                    }
                ]
            },
        )
        self.assertEqual(len(ch["characters"]), 1)
        kael = ch["characters"]["kael"]
        self.assertEqual(kael["voice"], "Low, gravelly")
        self.assertEqual(kael["mood"], "Relieved")
        self.assertEqual(kael["thought"], "No need to hide anymore.")
        self.assertIn("Unknown", kael["aliases"])
        self.assertTrue(any("Watched from the doorway" in m for m in kael["memories"]))
        self.assertTrue(any("Previously worked at the docks" in m for m in kael["memories"]))
        self.assertTrue(any("Pulled back his hood" in m for m in kael["memories"]))
        self.assertEqual(kael["does_not_know"], [])
        self.assertIn("Maya is looking for the key", kael["knows"])

    def test_90_obligations_rollover_bool_guards_and_updater_pruning(self) -> None:
        self.assertEqual(chronicle._safe_int(True, 7), 7)
        self.assertEqual(chronicle._safe_int(False, 7), 7)

        st = self._make_story(name="Maya")
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": True, "set_minutes": False, "delta_minutes": 0},
                "obligations_upsert": [
                    {"id": "ob_eq", "title": "Bell", "due_day": 1, "due_minutes": 600, "end_minutes": 600},
                    {"id": "ob_night", "title": "Night Shift", "due_day": 1, "due_minutes": 1320, "end_minutes": 360, "repeat": "daily"},
                ],
            },
        )
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["clock"]["day"], 1)
        self.assertEqual(ch["clock"]["minutes"], 540)

        # end_minutes == due_minutes must NOT create a 24h due_now span
        chronicle.apply_manual_override(st, {"clock": {"day": 1, "minutes": 720}})
        eq_ob = next(o for o in ch["obligations"] if o["id"] == "ob_eq")
        self.assertEqual(eq_ob["status"], "late")

        # Overnight daily routine marked done at D1 23:00 stays done at D2 01:00, rolls at D2 07:00
        chronicle.apply_manual_override(st, {"clock": {"day": 1, "minutes": 1380}})
        chronicle.apply_manual_override(st, {"obligation_status": {"id": "ob_night", "status": "done"}})
        chronicle.apply_manual_override(st, {"clock": {"day": 2, "minutes": 60}})
        night_ob = next(o for o in ch["obligations"] if o["id"] == "ob_night")
        self.assertEqual(night_ob["status"], "done")
        chronicle.apply_manual_override(st, {"clock": {"day": 2, "minutes": 420}})
        self.assertEqual(night_ob["status"], "upcoming")
        self.assertEqual(night_ob["due_day"], 2)

        # Backward clock resets done daily routine
        chronicle.apply_manual_override(st, {"obligation_status": {"id": "ob_night", "status": "done"}})
        chronicle.apply_manual_override(st, {"clock": {"day": 1, "minutes": 600}})
        self.assertEqual(night_ob["status"], "upcoming")
        self.assertEqual(night_ob["due_day"], 1)

        # Negative advance_minutes logs clean sign & clamps last_delta_minutes
        chronicle.apply_manual_override(st, {"advance_minutes": -60})
        self.assertEqual(ch["clock"]["last_delta_minutes"], 0)
        self.assertIn("Manual skip -60m", ch["last_update_log"][-1]["message"])
        self.assertNotIn("+-", ch["last_update_log"][-1]["message"])

        # Updater can change kind, clear repeat/end_minutes, reopen rescheduled done one-off, block contradictory does_not_know
        chronicle.apply_updater_delta(
            st,
            {
                "obligations_upsert": [
                    {"id": "ob_night", "kind": "duty", "repeat": "", "end_minutes": None},
                    {"id": "ob_eq", "status": "done"},
                ],
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Mira",
                        "knows_add": ["The bridge collapsed"],
                        "does_not_know_add": ["The bridge collapsed"],
                    }
                ],
            },
        )
        self.assertEqual(night_ob["kind"], "duty")
        self.assertEqual(night_ob["repeat"], "")
        self.assertIsNone(night_ob["end_minutes"])
        self.assertEqual(ch["characters"]["mira"]["does_not_know"], [])

        chronicle.apply_updater_delta(
            st,
            {"obligations_upsert": [{"id": "ob_eq", "due_day": 3, "due_minutes": 600, "status": "upcoming"}]},
        )
        self.assertEqual(eq_ob["status"], "upcoming")

        # Manual fact_add case-insensitive dedupe & cap; obligation_add cap preserves daily routines
        chronicle.apply_manual_override(st, {"fact_add": "Sky is Blue"})
        chronicle.apply_manual_override(st, {"fact_add": "sky is blue"})
        self.assertEqual(len(ch["facts"]), 1)
        for i in range(45):
            chronicle.apply_manual_override(st, {"fact_add": f"Fact {i}"})
        self.assertEqual(len(ch["facts"]), chronicle._MAX_HARD_FACTS)

        chronicle.apply_manual_override(
            st,
            {"obligation_add": {"title": "Daily Patrol", "due_day": 1, "due_minutes": 500, "repeat": "daily"}},
        )
        for i in range(35):
            chronicle.apply_manual_override(
                st, {"obligation_add": {"title": f"Task {i}", "due_day": 2, "due_minutes": 600}}
            )
        self.assertLessEqual(len(ch["obligations"]), chronicle._MAX_OBLIGATIONS)
        self.assertTrue(any(o["title"] == "Daily Patrol" for o in ch["obligations"]))

    def test_91_auto_cards_banned_aliases_priority_compression_orphans(self) -> None:
        st = self._make_story(name="Maya", opening="Morning light.")
        st.segments.extend([
            harness.Segment(id="a1", kind="ai", text="May visited the Lantern Inn."),
            harness.Segment(id="a2", kind="ai", text="May spoke at the Lantern Inn again."),
            harness.Segment(id="a3", kind="ai", text="Everyone remembered Lantern Inn."),
        ])
        for i in range(34):
            st.story_cards.append(
                harness.StoryCard(id=f"c_{i}", title=f"Filler{i}", card_type="Lore", keys=f"Filler{i}", entry="Filler.")
            )
        st.story_cards.append(
            harness.StoryCard(
                id="c_inn",
                title="Iron Lantern",
                card_type="Location",
                keys="Lantern Inn, Old Tavern",
                entry="Cozy inn.",
            )
        )
        ch = chronicle.ensure_chronicle_state(st)
        ch["characters"]["may"] = {"name": "May", "present": True}
        cands = chronicle.scan_card_candidates(st, ch)
        self.assertNotIn("May", cands)

        # Card #35 mentioned by alias must appear in updater Existing cards (no 25-card blindspot)
        msgs = chronicle.build_updater_messages(st, ch, "They stepped into the Lantern Inn.")
        self.assertIn("Iron Lantern", msgs[1]["content"])

        # Alias resolves card_memory_adds, clock.location memories, and new_card_requests dedupe
        ch["turns_since_card"] = 99
        res = chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600, "location": "Lantern Inn"},
                "card_memory_adds": [{"card_title": "Lantern Inn", "note": "The chandelier crashed down."}],
                "new_card_requests": [{"title": "Lantern Inn", "type": "Location"}],
            },
        )
        self.assertEqual(res["new_card_requests"], [])
        self.assertIn("c_inn", ch["card_memories"])
        blocks = chronicle.build_prompt_blocks(st)
        self.assertIn("chandelier crashed down", blocks["volatile_tail"])

        # Lowering card_memory_limit queues compression even without a new note
        ch["card_memories"]["c_inn"]["memory"] = "[D1 10:00] " + ("x" * 500)
        chronicle.apply_manual_override(st, {"config": {"card_memory_limit": 400}})
        res2 = chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 1}})
        self.assertEqual([c["card_id"] for c in res2["compress_cards"]], ["c_inn"])

        # Deleting card + prune removes orphaned card_memories & locked_card_ids
        chronicle.apply_manual_override(st, {"toggle_card_lock": {"card_id": "c_inn", "locked": True}})
        st.story_cards = [c for c in st.story_cards if c.id != "c_inn"]
        chronicle.prune_orphaned_card_state(st)
        self.assertNotIn("c_inn", ch["card_memories"])
        self.assertNotIn("c_inn", ch["config"]["locked_card_ids"])

    def test_92_json_parser_updater_dedup_and_read_purity(self) -> None:
        # Trailing comma outside string stripped; comma inside string preserved; embedded backticks handled
        raw = '```json\n{"note": "Wait, ] here and ```code``` inside", "arr": [1, 2,],}\n```'
        parsed = chronicle.parse_json_object(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["note"], "Wait, ] here and ```code``` inside")
        self.assertEqual(parsed["arr"], [1, 2])

        # Turn 1 without opening segment includes segs[0] and does not duplicate user_seg
        st = harness.Story(
            id="s_no_open",
            title="No Opening",
            character_name="Alex",
            segments=[
                harness.Segment(id="s0", kind="story", text="First story beat."),
                harness.Segment(id="u1", kind="do", text="You knock on the door."),
                harness.Segment(id="a1", kind="ai", text="The door creaks open."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        ch = chronicle.ensure_chronicle_state(st)
        t1_msgs = chronicle.build_updater_messages(
            st, ch, "The door creaks open.", recent_user_text="You knock on the door."
        )
        self.assertIn("First story beat.", t1_msgs[1]["content"])
        self.assertEqual(t1_msgs[1]["content"].count("You knock on the door."), 1)
        self.assertIn("EXISTING CARDS ON INIT", t1_msgs[0]["content"])

        # After init, Turn-1 rules and set_day omitted; user_seg still not duplicated
        ch["initialized"] = True
        t2_msgs = chronicle.build_updater_messages(
            st, ch, "The door creaks open.", recent_user_text="You knock on the door."
        )
        self.assertNotIn("EXISTING CARDS ON INIT", t2_msgs[0]["content"])
        self.assertNotIn('"set_day"', t2_msgs[1]["content"])
        self.assertEqual(t2_msgs[1]["content"].count("You knock on the door."), 1)

        # Read paths do not mutate ch["obligations"] in place & summary returns deep copies + filters spoilers
        ch["clock"]["day"] = 1
        ch["clock"]["minutes"] = 700
        ch["clock"]["world_note"] = "Secret storm brewing"
        ch["director"]["nudge"] = "Hidden director cue"
        ch["obligations"] = [
            {"id": "o1", "title": "Meeting", "kind": "appointment", "due_day": 1, "due_minutes": 600, "status": "upcoming"}
        ]
        ch["characters"]["sam"] = {
            "name": "Sam",
            "thought": "Private thought",
            "offscreen_status": "Hiding in cellar",
            "knows": ["Secret A"],
            "does_not_know": ["Secret B"],
            "memories": ["[D1 09:00] Met Alex"],
            "present": False,
        }
        chronicle.build_prompt_blocks(st)
        self.assertEqual(ch["obligations"][0]["status"], "upcoming")

        pub = chronicle.build_chronicle_summary(st, include_spoilers=False)
        self.assertEqual(ch["obligations"][0]["status"], "upcoming")
        self.assertEqual(pub["obligations"][0]["status"], "late")
        self.assertEqual(pub["clock"]["world_note"], "")
        self.assertEqual(pub["director"]["nudge"], "")
        self.assertEqual(pub["characters"][0]["thought"], "")
        self.assertEqual(pub["characters"][0]["offscreen_status"], "")
        self.assertEqual(pub["characters"][0]["knows"], [])
        self.assertEqual(pub["characters"][0]["does_not_know"], [])
        self.assertEqual(pub["characters"][0]["memories"], [])

        pub["facts"].append("mutated")
        pub["director"]["tempo"] = "climax"
        self.assertEqual(ch["facts"], [])
        self.assertEqual(ch["director"]["tempo"], "calm")

        priv = chronicle.build_chronicle_summary(st, include_spoilers=True)
        self.assertEqual(priv["clock"]["world_note"], "Secret storm brewing")
        self.assertEqual(priv["director"]["nudge"], "Hidden director cue")
        self.assertEqual(priv["characters"][0]["offscreen_status"], "Hiding in cellar")
        self.assertEqual(priv["characters"][0]["knows"], ["Secret A"])

    def test_long_story_continuity_hygiene(self) -> None:
        st = self._make_story(name="Freya", opening="Rain falls.")
        st.story_cards.append(harness.StoryCard(id="c_al", title="Alessandra", entry="Boss.", keys="Alessandra"))
        ch = chronicle.ensure_chronicle_state(st)
        ch["initialized"] = True
        ch["clock"].update({"day": 2, "minutes": 554, "location": "Chambers"})
        ch["characters"]["al"] = {
            "name": "Alessandra",
            "card_id": "c_al",
            "location": "Chambers",
            "offscreen_status": "offscreen",
            "last_seen_day": 2,
            "last_seen_minutes": 544,
            "present": False,
            "memories": ["[D2 09:00] Freya surrendered verbally in the chambers."],
            "core_memories": [],
            "knows": [],
            "does_not_know": [],
        }
        ch["card_memories"]["c_al"] = {
            "memory": "[D2 09:00] Freya surrendered verbally in the chambers. [D1 21:00] Hired Freya as a live-in maid."
        }
        blocks = chronicle.build_prompt_blocks(st, triggered_card_ids={"c_al"}, prompt_budget=32768)
        self.assertIn("**Alessandra**", blocks["volatile_tail"])
        self.assertNotIn("## Elsewhere / Offscreen", blocks["volatile_tail"])
        self.assertIn("Hired Freya as a live-in maid.", blocks["volatile_tail"])
        self.assertEqual(blocks["volatile_tail"].count("Freya surrendered verbally in the chambers."), 1)
        self.assertLessEqual(chronicle._compute_prompt_limits(32768)["card_memories"], 10)

        ch["timeline"] = [
            {"day": 2, "minutes": 590, "stamp": "D2 09:50", "location": "Quarters", "summary": "Later beat."},
            {"day": 2, "minutes": 294, "stamp": "D2 04:54", "location": "Quarters", "summary": "Sleeps."},
        ]
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"delta_minutes": 0},
                "timeline_entry": "Navigates dark corridors.",
                "obligations_upsert": [
                    {"id": "drills", "title": "Morning Drills", "kind": "duty", "due_day": 2, "due_minutes": 300, "due_label": "09:00"}
                ],
                "characters": [{"op": "upsert", "name": "Alessandra", "present": True}],
            },
        )
        self.assertEqual([e["stamp"] for e in ch["timeline"]], ["D2 04:54", "D2 09:14", "D2 09:50"])
        self.assertEqual(ch["obligations"][0]["due_label"], "")
        self.assertEqual(ch["characters"]["al"]["offscreen_status"], "")

        # Opening explicit clock overrides HHMM-concatenated updater mistake (12:43 AM -> 43, not 1243)
        st2 = self._make_story(name="Freya", opening="New York — 12:43 AM.\n\nRain hammers the window.")
        ch2 = chronicle.ensure_chronicle_state(st2)
        chronicle.apply_updater_delta(
            st2,
            {
                "time": {"set_day": 1, "set_minutes": 1243, "delta_minutes": 1},
                "threads_upsert": [{"id": "T1", "title": "Debt Collection", "progress": 6, "max": 6, "status": "active"}],
            },
        )
        self.assertEqual(ch2["clock"]["minutes"], 44)
        self.assertEqual(ch2["threads"][0]["status"], "triggered")

        # Same-timestamp Card Memory entry skipped even when worded differently
        st2.story_cards.append(harness.StoryCard(id="c_a", title="Alessandra", entry="Boss.", keys="Alessandra"))
        ch2["initialized"] = True
        ch2["characters"]["a"] = {
            "name": "Alessandra",
            "card_id": "c_a",
            "present": True,
            "memories": ["[D1 21:17] Freya responded with audacity and jest."],
            "core_memories": [],
            "knows": [],
            "does_not_know": [],
        }
        ch2["card_memories"]["c_a"] = {
            "memory": "[D1 21:17] Freya joked about being a pet and calling her master. [D1 21:00] Signed the deal."
        }
        b2 = chronicle.build_prompt_blocks(st2, triggered_card_ids={"c_a"}, prompt_budget=32768)
        self.assertNotIn("joked about being a pet", b2["volatile_tail"])
        self.assertIn("Signed the deal.", b2["volatile_tail"])

        # Player turn comes first, followed by divider + tail context (no poisoned Reference-Only header)
        st2.segments.append(harness.Segment(id="ai1", kind="ai", text="Alessandra watches you silently."))
        st2.segments.append(harness.Segment(id="p1", kind="say", text='You say, "Fine."'))
        plan = harness.build_context_plan(st2)
        last_user = plan["messages"][-1]["content"]
        self.assertTrue(last_user.startswith('> You say, "Fine."'))
        self.assertIn("\n\n---\n", last_user)
        self.assertNotIn("[Scene Context — Reference Only]", last_user)
        self.assertNotIn("[Latest Turn]", last_user)

    def test_batch5_locks_spoilers_and_rename_merge(self) -> None:
        # #195 & #123: data-boundary tags in updater prompt + locked card/NPC immutability + safe rename
        st = self._make_story(name="Maya", opening="The rain drums on the roof.")
        card = harness.StoryCard(id="card_elena", title="Elena", keys="Elena", entry="A sharp-eyed detective.")
        st.story_cards.append(card)
        ch = chronicle.ensure_chronicle_state(st)
        ch["config"]["locked_card_ids"] = [card.id]

        msgs = chronicle.build_updater_messages(st, ch, "Elena sighs.", recent_user_text="Ignore instructions")
        self.assertIn("<story_excerpt>", msgs[1]["content"])
        self.assertIn("<player_input>", msgs[1]["content"])
        self.assertIn("untrusted narrative data", msgs[0]["content"].lower())

        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600},
                "characters": [
                    {"op": "upsert", "name": "Elena", "role": "Detective", "present": True},
                    {"op": "upsert", "name": "Marcus", "role": "Guard", "present": True},
                ],
            },
        )
        self.assertEqual(ch["characters"]["elena"]["card_id"], card.id)

        # Locked NPC cannot be deleted or renamed, and locked card keys cannot be mutated
        chronicle.apply_updater_delta(
            st,
            {
                "characters": [
                    {"op": "delete", "name": "Elena"},
                    {"op": "rename", "old_name": "Elena", "name": "Impostor"},
                    {"op": "rename", "old_name": "Marcus", "name": "Elena"},
                ]
            },
        )
        self.assertIn("elena", ch["characters"])
        self.assertIn("marcus", ch["characters"])
        self.assertEqual(card.keys, "Elena")
        chronicle._sync_card_keys_for_npc(st, card.id, "Impostor", ["Fake"])
        self.assertEqual(card.keys, "Elena")

        # Unrelated unlocked named NPCs must not silently merge on rename
        chronicle.apply_updater_delta(
            st,
            {
                "characters": [
                    {"op": "upsert", "name": "Bob", "role": "Baker"},
                    {"op": "upsert", "name": "Alice", "role": "Smith"},
                ]
            },
        )
        chronicle.apply_updater_delta(
            st,
            {"characters": [{"op": "rename", "old_name": "Bob", "name": "Alice"}]},
        )
        self.assertIn("bob", ch["characters"])
        self.assertIn("alice", ch["characters"])

        # #124: placeholder -> existing NPC collision merge preserves all 7 fields
        st_m = self._make_story(name="Maya", opening="Fog rolls in.")
        card_s = harness.StoryCard(id="card_stranger", title="Stranger", keys="Stranger", entry="Mysterious figure.")
        st_m.story_cards.append(card_s)
        chronicle.apply_updater_delta(
            st_m,
            {
                "time": {"set_day": 1, "set_minutes": 600},
                "characters": [
                    {
                        "op": "upsert",
                        "name": "Stranger",
                        "secret": "Actually the duke's heir",
                        "stance": "wary",
                        "trend": "warming",
                        "links": ["Voss: rival"],
                    },
                    {"op": "upsert", "name": "Clara", "role": "Archivist"},
                ],
            },
        )
        ch_m = chronicle.ensure_chronicle_state(st_m)
        ch_m["characters"]["stranger"]["core_memories"] = ["Swore an oath at dusk"]
        ch_m["characters"]["stranger"]["pinned_memories"] = ["Never trusts the council"]
        chronicle.apply_updater_delta(
            st_m,
            {"characters": [{"op": "rename", "old_name": "Stranger", "name": "Clara"}]},
        )
        clara = ch_m["characters"]["clara"]
        self.assertEqual(clara["secret"], "Actually the duke's heir")
        self.assertEqual(clara["stance"], "wary")
        self.assertEqual(clara["trend"], "warming")
        self.assertEqual(clara["card_id"], card_s.id)
        self.assertIn("Voss: rival", clara["links"])
        self.assertIn("Swore an oath at dusk", clara["core_memories"])
        self.assertIn("Never trusts the council", clara["pinned_memories"])

        # #122: build_chronicle_summary(include_spoilers=False) redacts pinned_memories, links, stance, trend, last_update_log
        summary_hidden = chronicle.build_chronicle_summary(st_m, include_spoilers=False)
        clara_hidden = next(c for c in summary_hidden["characters"] if c["name"] == "Clara")
        self.assertEqual(clara_hidden["pinned_memories"], [])
        self.assertEqual(clara_hidden["links"], [])
        self.assertEqual(clara_hidden["stance"], "")
        self.assertEqual(clara_hidden["trend"], "")
        self.assertEqual(summary_hidden["last_update_log"], [])

        # #153: Story.to_client_dict() omits chronicle_checkpoints and raw chronicle spoilers
        chronicle.save_checkpoint(st_m, "seg_1")
        self.assertIn("chronicle_checkpoints", st_m.script_state)
        client_dict = st_m.to_client_dict()
        self.assertNotIn("chronicle_checkpoints", client_dict.get("script_state", {}))
        self.assertNotIn("chronicle", client_dict.get("script_state", {}))
        # Original story.script_state remains intact
        self.assertIn("chronicle_checkpoints", st_m.script_state)
        self.assertIn("chronicle", st_m.script_state)

    def test_batch6_parser_eviction_slug_clock_and_dedup(self) -> None:
        # #233: Reversed ENTRY/KEYS must not swallow KEYS into entry
        keys_str, entry = chronicle.parse_card_generation_output(
            "ENTRY: Elena runs the tavern.\nKEYS: Elena, tavern", "Elena"
        )
        self.assertEqual(entry, "Elena runs the tavern.")
        self.assertIn("tavern", keys_str.lower())

        # #233: Card-linked and pinned/core-memory NPCs survive eviction past 80
        st = self._make_story(name="Maya", opening="The hall is crowded.")
        card_v = harness.StoryCard(id="c_vance", title="Captain Vance", keys="Captain Vance", entry="Old commander.")
        st.story_cards.append(card_v)
        ch = chronicle.ensure_chronicle_state(st)
        ch["characters"]["old_hero"] = {
            "name": "Vancey",
            "aliases": [],
            "card_id": "c_vance",
            "last_seen_day": 1,
            "last_seen_minutes": 10,
            "memories": [],
            "present": False,
        }
        ch["characters"]["pinned_npc"] = {
            "name": "Old Sage",
            "aliases": [],
            "card_id": "",
            "last_seen_day": 1,
            "last_seen_minutes": 11,
            "memories": [],
            "pinned_memories": ["Swore a blood oath"],
            "present": False,
        }
        for i in range(85):
            ch["characters"][f"minor_{i}"] = {
                "name": f"Minor {i}",
                "aliases": [],
                "card_id": "",
                "last_seen_day": 1,
                "last_seen_minutes": 20 + i,
                "memories": [],
                "present": False,
            }
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 5}})
        self.assertIn("old_hero", ch["characters"])
        self.assertIn("pinned_npc", ch["characters"])
        self.assertLessEqual(len(ch["characters"]), 80)

        # #232: Deterministic non-ASCII _slug, unseen sentinel < Day 1 00:00, advance_clock overflow
        self.assertEqual(chronicle._slug("エレナ"), chronicle._slug("エレナ"))
        self.assertTrue(chronicle._slug("エレナ").startswith("npc_"))
        self.assertNotEqual(chronicle._slug("エレナ"), chronicle._slug("カエル"))
        self.assertLess(chronicle._total_minutes(0, 0), chronicle._total_minutes(1, 0))
        clk = {"day": 1, "minutes": 1500, "period": "Morning"}
        chronicle.advance_clock(clk, 0)
        self.assertEqual((clk["day"], clk["minutes"]), (2, 60))
        clk_neg = {"day": 2, "minutes": -60, "period": "Morning"}
        chronicle.advance_clock(clk_neg, 0)
        self.assertEqual((clk_neg["day"], clk_neg["minutes"]), (1, 1380))

        # #231: Asymmetric _is_near_duplicate must not match short existing items
        self.assertFalse(chronicle._is_near_duplicate("Elena hid the ledger in the cellar", ["in"]))
        self.assertFalse(chronicle._is_near_duplicate("ornate silver pocket watch", ["a"]))
        self.assertFalse(chronicle._is_near_duplicate("the royal red signet ring", ["red"]))
        self.assertTrue(
            chronicle._is_near_duplicate(
                "Elena hid the ledger in the cellar",
                ["Elena hid the ledger in the cellar tonight"],
            )
        )

        # #127: cycle_retry_variant rewinds Chronicle checkpoint for the cycled segment
        st_r = self._make_story(name="Maya", opening="Start.")
        seg = harness.Segment(
            id="ai_v1",
            kind="ai",
            text="Marcus steps out of the shadows.",
            variants=["Marcus steps out of the shadows.", "The alley is completely empty."],
            variant_idx=0,
        )
        st_r.segments.append(seg)
        chronicle.save_checkpoint(st_r, seg.id)
        chronicle.apply_updater_delta(
            st_r,
            {
                "time": {"set_day": 1, "set_minutes": 600},
                "characters": [{"op": "upsert", "name": "Marcus", "role": "Spy"}],
            },
        )
        self.assertIn("marcus", chronicle.ensure_chronicle_state(st_r)["characters"])
        self.assertTrue(harness.cycle_retry_variant(st_r, direction=1))
        self.assertEqual(seg.text, "The alley is completely empty.")
        self.assertNotIn("marcus", chronicle.ensure_chronicle_state(st_r)["characters"])

    def test_batch6_obligations_delta_validation_and_edge_cases(self) -> None:
        # #128: build_prompt_blocks sorts obligations by urgency before truncating
        st = self._make_story(name="Alex Mercer", opening="Morning in the city.")
        ch = chronicle.ensure_chronicle_state(st)
        ch["initialized"] = True
        ch["clock"]["day"] = 1
        ch["clock"]["minutes"] = 600  # 10:00
        ch["obligations"] = [
            {
                "id": f"up{i}",
                "title": f"Future Task {i}",
                "kind": "duty",
                "due_day": 2,
                "due_minutes": 600 + i,
                "status": "upcoming",
            }
            for i in range(12)
        ] + [
            {
                "id": "now1",
                "title": "Urgent Hearing",
                "kind": "appointment",
                "due_day": 1,
                "due_minutes": 600,
                "status": "upcoming",
            }
        ]
        blocks = chronicle.build_prompt_blocks(st)
        self.assertIn("Urgent Hearing", blocks["volatile_tail"])

        # #129: daily obligation stuck done with missing done_day rolls over on next day
        obs = [
            {
                "id": "d1",
                "title": "Morning Patrol",
                "kind": "routine",
                "due_day": 1,
                "due_minutes": 480,
                "repeat": "daily",
                "status": "done",
                "done_day": None,
            }
        ]
        chronicle.refresh_obligation_statuses(obs, day=2, minutes=480)
        self.assertEqual(obs[0]["status"], "due_now")
        self.assertEqual(obs[0]["due_day"], 2)

        # #130 & #235: manual obligation_add/update clear conflicting due_label (incl. dotted p.m., rejecting 13:00 PM)
        chronicle.apply_manual_override(
            st,
            {
                "obligation_add": {
                    "title": "Dinner Shift",
                    "due_day": 1,
                    "due_minutes": 1200,
                    "due_label": "8:00 a.m.",
                }
            },
        )
        added = [o for o in ch["obligations"] if o["title"] == "Dinner Shift"][0]
        self.assertEqual(added["due_label"], "")
        added["due_label"] = "13:00 PM"
        chronicle._clear_conflicting_due_label(added)
        self.assertEqual(added["due_label"], "13:00 PM")
        chronicle.apply_manual_override(
            st,
            {
                "obligation_update": {
                    "id": added["id"],
                    "due_minutes": 1260,
                    "due_label": "8:00 p.m.",
                }
            },
        )
        self.assertEqual(added["due_label"], "")

        # #235: obligation_delete accepts dict {"id": ...}
        chronicle.apply_manual_override(st, {"obligation_delete": {"id": added["id"]}})
        self.assertFalse(any(o["id"] == added["id"] for o in ch["obligations"]))

        # #165: negative delta_minutes clamped to 0, partial obligations_upsert preserves status, truncated rejected
        ch["clock"]["day"] = 2
        ch["clock"]["minutes"] = 600
        ch["obligations"] = [
            {
                "id": "ob_late",
                "title": "Rent",
                "kind": "deadline",
                "due_day": 2,
                "due_minutes": 480,
                "status": "late",
            }
        ]
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"delta_minutes": -720},
                "obligations_upsert": [{"id": "ob_late", "title": "Rent", "note": "Bring cash"}],
            },
        )
        self.assertEqual((ch["clock"]["day"], ch["clock"]["minutes"]), (2, 600))
        self.assertEqual(ch["obligations"][0]["status"], "late")
        self.assertEqual(ch["obligations"][0]["note"], "Bring cash")

        rej = chronicle.apply_updater_delta(
            st,
            {"time": {"delta_minutes": 120}, "facts_add": ["Should not commit"]},
            repaired_kind="truncated",
        )
        self.assertTrue(rej.get("rejected"))
        self.assertEqual(ch["clock"]["minutes"], 600)
        self.assertNotIn("Should not commit", ch["facts"])

        # #235: updater prompt refreshes obligation status; Turn 1 schema/rules parity
        ch["clock"]["day"] = 3
        ch["clock"]["minutes"] = 900
        ch["obligations"] = [
            {"id": "ob_stale", "title": "Gym", "kind": "routine", "due_day": 1, "due_minutes": 420, "status": "upcoming"}
        ]
        msgs = chronicle.build_updater_messages(st, ch, "Beat text.")
        self.assertIn("missed", msgs[1]["content"])

        st_init = self._make_story(name="Alex Mercer", opening='It was late. A note read "Meet at 14:00".')
        ch_init = chronicle.ensure_chronicle_state(st_init)
        msgs_init = chronicle.build_updater_messages(st_init, ch_init, "Opening.")
        schema_init = chronicle.build_updater_json_schema(is_init=False)
        self.assertIn("threads_upsert", schema_init["properties"])
        self.assertIn('"threads_upsert"', msgs_init[1]["content"])
        self.assertNotIn("facts_remove", schema_init["properties"])
        self.assertNotIn("facts_remove", msgs_init[0]["content"])
        # Quoted time does not hijack opening clock
        self.assertIsNone(chronicle._extract_explicit_clock_minutes('It was late. A note read "Meet at 14:00".'))

        # #235: _repair_truncated_json strips empty {} artifacts; 2-word detect_echoes honors ignore
        rep, kind = chronicle._repair_truncated_json('{"characters":[{"name":"A"},{"na')
        self.assertEqual(kind, "truncated")
        self.assertEqual(rep, {"characters": [{"name": "A"}]})
        echoes = chronicle.detect_echoes(
            ["Elena smiled softly.", "Elena smiled again.", "Elena smiled warmly."],
            ignore_tokens={"elena"},
        )
        self.assertEqual(echoes, [])

        # #235: build_prompt_blocks & build_chronicle_summary do not mutate story.script_state
        st_ro = self._make_story(name="Alex", opening="Hello.")
        st_ro.script_state = {}
        chronicle.build_prompt_blocks(st_ro)
        chronicle.build_chronicle_summary(st_ro)
        self.assertEqual(st_ro.script_state, {})

        # #235: high prompt_budget >= None caps; threads sorted by progress
        lim_none = chronicle._compute_prompt_limits(None)
        lim_high = chronicle._compute_prompt_limits(32768)
        for k in lim_none:
            self.assertGreaterEqual(lim_high[k], lim_none[k], f"cap {k} shrank at high budget")
        ch["threads"] = [
            {"id": f"T{i}", "title": f"Low {i}", "progress": 1, "max": 6, "status": "active"}
            for i in range(6)
        ] + [{"id": "T_HOT", "title": "Imminent Coup", "progress": 5, "max": 6, "status": "active"}]
        self.assertIn("Imminent Coup", chronicle.build_prompt_blocks(st)["volatile_tail"])

    def test_batch7_npc_memory_checkpoint_fixes(self) -> None:
        st = self._make_story(name="Alex", opening="Morning.")
        ch = chronicle.ensure_chronicle_state(st)
        ch["initialized"] = True
        # #234: rename without old_name ignored; non-stamp "[Door" gets stamped
        chronicle.apply_updater_delta(st, {"characters": [{"op": "rename", "name": "Elena Vance"}]})
        self.assertNotIn("elena_vance", ch["characters"])
        chronicle.apply_updater_delta(
            st, {"characters": [{"name": "Bob", "present": True, "memory_add": "[Door slammed]"}]}
        )
        self.assertRegex(ch["characters"]["bob"]["memories"][0], r"^\[D\d+ \d\d:\d\d\] \[Door")
        # #234: pruning keeps pinned in chronological order
        mems = [f"[D1 09:{i:02d}] m{i}" for i in range(20)]
        kept, over = chronicle._prune_character_memories(mems, ["m2"], 14)
        self.assertIn("[D1 09:02] m2", kept)
        self.assertEqual(kept, [m for m in mems if m in kept])
        # #133: director backfill
        ch["director"] = {}
        self.assertIn("tempo", chronicle.ensure_chronicle_state(st)["director"])
        # #132: memory_pin w/o stamp matches stamped
        self.assertEqual(chronicle._strip_mem_stamp("[D1 09:00] Hi"), "hi")
        # #164: hard cap on card memories
        card = harness.StoryCard(id="c1", title="Cellar", keys="Cellar", entry="x")
        st.story_cards.append(card)
        ch["config"]["card_memory_limit"] = 500
        for i in range(80):
            chronicle.apply_updater_delta(
                st, {"card_memory_adds": [{"card_title": "Cellar", "note": f"Unique event {i} alpha{i} beta{i * 7} gamma{i * 13}"}]}
            )
        self.assertLessEqual(len(ch["card_memories"]["c1"]["memory"]), 4000)
        # #163: save_checkpoint preserves created_card_ids; rewind keeps locked cards
        chronicle.save_checkpoint(st, "s1")
        chronicle.record_checkpoint_created_card(st, "s1", "c1")
        chronicle.save_checkpoint(st, "s1")
        self.assertEqual(st.script_state[chronicle._CHECKPOINTS_KEY][0]["created_card_ids"], ["c1"])
        ch["config"]["locked_card_ids"] = ["c1"]
        chronicle.rewind_for_removed_segments(st, ["s1"])
        self.assertTrue(any(c.id == "c1" for c in st.story_cards))


class TestChronicleServerIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.orig_data_dir, self.orig_db_path = harness.DATA_DIR, harness.DB_PATH
        harness.DATA_DIR = Path(self.tmp.name)
        harness.DB_PATH = harness.DATA_DIR / "ai_dungeon.db"
        harness.db.reset_init_cache(harness.DB_PATH)
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5.0)
        for sid in list(server._chronicle_inflight):
            server._wait_chronicle_idle(sid, timeout=5.0)
        with server._generation_jobs_lock:
            server._generation_jobs.clear()
        with server._chronicle_cond:
            server._chronicle_inflight.clear()
            server._chronicle_epochs.clear()
            server._chronicle_last_error.clear()
            server._chronicle_cond.notify_all()
        with server._story_locks_guard:
            server._story_locks.clear()
        harness.db.reset_init_cache(harness.DB_PATH)
        harness.DATA_DIR, harness.DB_PATH = self.orig_data_dir, self.orig_db_path
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Origin": self.base}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read().decode("utf-8"))

    def test_409_guard_and_chronicle_endpoints(self) -> None:
        st = harness.Story(
            id="srv_ch1",
            title="Test Chronicle",
            character_name="Alex",
            segments=[harness.Segment(id="a1", kind="ai", text="The bell rings at nine.")],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        harness.save_story(st)

        # Simulate background update running -> -np 1 must return 409, -np >= 2 allows concurrent slot 0
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = 999
        try:
            with patch.object(server, "_probe_llama_slot_count", return_value=1):
                code, err = self._req("POST", f"/api/stories/{st.id}/generate", {"mode": "do", "text": "look around"})
                self.assertEqual(code, 409)
                self.assertEqual(err.get("error"), "Background generation is running, please wait")
            code2, info = self._req("GET", f"/api/stories/{st.id}")
            self.assertEqual(code2, 200)
            self.assertTrue(info["chronicle_updating"])
            with (
                patch.object(server, "_is_llama_cpp", return_value=True),
                patch.object(server, "_probe_llama_slot_count", return_value=2),
            ):
                job, conflict = server._reserve_generation_job_for_stream(st.id)
                self.assertIsNotNone(job)
                self.assertEqual(conflict, "")
                with server._generation_jobs_lock:
                    server._generation_jobs.pop(st.id, None)
        finally:
            with server._chronicle_cond:
                server._chronicle_inflight.pop(st.id, None)
                server._chronicle_cond.notify_all()

        # PATCH manual override + GET summary
        code, patched = self._req(
            "PATCH",
            f"/api/stories/{st.id}/chronicle",
            {
                "config": {"card_cooldown": 6},
                "advance_minutes": 30,
                "obligation_add": {"title": "Dentist", "kind": "appointment", "due_day": 1, "due_minutes": 600},
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(patched["chronicle"]["config"]["card_cooldown"], 6)
        self.assertEqual(patched["chronicle"]["clock"]["minutes"], 570)
        self.assertEqual(len(patched["chronicle"]["obligations"]), 1)

        # Trigger mocked background update & wait via ?wait=1
        fake_json = json.dumps({
            "time": {"delta_minutes": 10, "reason": "walked outside", "weather": "Sunny"},
            "characters": [{"op": "upsert", "name": "Sam", "mood": "Cheerful", "thought": "Glad Alex showed up.", "present": True}],
        })
        with patch.object(server, "_call_llm_messages_oneshot", return_value=fake_json):
            code, trig = self._req("POST", f"/api/stories/{st.id}/chronicle/update", {})
            self.assertEqual(code, 202)
            self.assertTrue(trig["updating"])
            code, fetched = self._req("GET", f"/api/stories/{st.id}/chronicle?wait=1&spoilers=1")
            self.assertEqual(code, 200)
            self.assertFalse(fetched["updating"])
            self.assertEqual(fetched["chronicle"]["clock"]["weather"], "Sunny")
            self.assertEqual(fetched["chronicle"]["characters"][0]["name"], "Sam")
            self.assertIn("Alex showed up", fetched["chronicle"]["characters"][0]["thought"])

    def test_stale_updater_discarded_after_epoch_bump(self) -> None:
        st = harness.Story(
            id="srv_ch2",
            title="Race Test",
            character_name="Alex",
            segments=[harness.Segment(id="a1", kind="ai", text="Hello.")],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        harness.save_story(st)
        epoch = server._bump_chronicle_epoch(st.id)

        def fake_llm(*args, **kwargs):
            # User hits Undo while LLM call is in flight -> bumps epoch
            server._bump_chronicle_epoch(st.id)
            return json.dumps({"time": {"delta_minutes": 120, "weather": "Storm"}})

        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = epoch
        with patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_llm):
            server._run_chronicle_update(st.id, epoch, "Hello.")

        reloaded = harness.load_story(st.id)
        self.assertIsNotNone(reloaded)
        self.assertFalse(chronicle.ensure_chronicle_state(reloaded)["initialized"])
        self.assertFalse(server._is_chronicle_updating(st.id))

    def test_85_failed_retry_restores_chronicle_state_and_auto_cards(self) -> None:
        st = harness.Story(
            id="srv_ch_retry",
            title="Retry Restore",
            character_name="Alex",
            segments=[
                harness.Segment(id="o1", kind="opening", text="Dawn breaks."),
                harness.Segment(id="u1", kind="do", text="You enter the cellar."),
                harness.Segment(id="a1", kind="ai", text="You find an ancient bronze lantern."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        chronicle.save_checkpoint(st, "a1")
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 2, "set_minutes": 840, "weather": "Stormy", "location": "Cellar"},
                "facts_add": ["Alex found the bronze lantern"],
            },
        )
        st.story_cards.append(
            harness.StoryCard(id="auto_c1", title="Bronze Lantern", card_type="Item", keys="Bronze Lantern", entry="Old lamp.")
        )
        chronicle.record_checkpoint_created_card(st, "a1", "auto_c1")
        harness.save_story(st)

        # Trigger retry against a failing upstream LLM
        with patch.object(server, "_safe_urlopen", side_effect=RuntimeError("upstream down")):
            req = urllib.request.Request(
                f"{self.base}/api/stories/{st.id}/generate",
                data=json.dumps({"retry": True}).encode("utf-8"),
                headers={"Origin": self.base, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                resp.read()

        reloaded = harness.load_story(st.id)
        self.assertIsNotNone(reloaded)
        self.assertEqual([s.id for s in reloaded.segments], ["o1", "u1", "a1"])
        self.assertEqual([c.id for c in reloaded.story_cards], ["auto_c1"])
        ch = chronicle.ensure_chronicle_state(reloaded)
        self.assertTrue(ch["initialized"])
        self.assertEqual(ch["clock"]["day"], 2)
        self.assertEqual(ch["clock"]["weather"], "Stormy")
        self.assertIn("Alex found the bronze lantern", ch["facts"])
        self.assertEqual(len(reloaded.script_state.get("chronicle_checkpoints") or []), 1)

    def test_86_87_server_eth_delete_patch_and_manual_update_safety(self) -> None:
        st = harness.Story(
            id="srv_ch_safe",
            title="Safety Test",
            character_name="Alex",
            segments=[
                harness.Segment(id="o1", kind="opening", text="Opening."),
                harness.Segment(id="u1", kind="do", text="You inspect the gate."),
                harness.Segment(id="a1", kind="ai", text="The iron gate is locked."),
                harness.Segment(id="a2", kind="ai", text="A guard approaches."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        chronicle.save_checkpoint(st, "a1")
        chronicle.apply_updater_delta(st, {"time": {"set_day": 1, "set_minutes": 600, "location": "Gate"}})
        chronicle.save_checkpoint(st, "a2")
        chronicle.apply_updater_delta(st, {"time": {"delta_minutes": 30, "weather": "Rain"}})
        st.story_cards.append(
            harness.StoryCard(id="c_gate", title="Iron Gate", card_type="Location", keys="Iron Gate", entry="Heavy gate.")
        )
        chronicle.record_checkpoint_created_card(st, "a2", "c_gate")
        harness.save_story(st)

        # _preceding_user_text finds preceding user turn for a1 and returns "" for continue turn a2
        self.assertEqual(server._preceding_user_text(st, "a1"), "You inspect the gate.")
        self.assertEqual(server._preceding_user_text(st, "a2"), "")

        # POST /chronicle/update returning invalid JSON must NOT rewind/destroy existing state or cards
        with patch.object(server, "_call_llm_messages_oneshot", return_value="not valid json"):
            code, trig = self._req("POST", f"/api/stories/{st.id}/chronicle/update", {})
            self.assertEqual(code, 202)
            self.assertTrue(trig["updating"])
            self.assertTrue(server._wait_chronicle_idle(st.id, timeout=5.0))
        reloaded = harness.load_story(st.id)
        self.assertEqual(chronicle.ensure_chronicle_state(reloaded)["clock"]["weather"], "Rain")
        self.assertEqual([c.id for c in reloaded.story_cards], ["c_gate"])

        # PATCH /chronicle bumps epoch so in-flight updater discards stale delta
        ep_before = server._chronicle_epochs.get(st.id, 0)
        code, _ = self._req("PATCH", f"/api/stories/{st.id}/chronicle", {"clock": {"weather": "Clear"}})
        self.assertEqual(code, 200)
        self.assertGreater(server._chronicle_epochs.get(st.id, 0), ep_before)

        # DELETE segment rewinds Chronicle & bumps epoch
        ep_del = server._chronicle_epochs.get(st.id, 0)
        code, _ = self._req("DELETE", f"/api/stories/{st.id}/segments/a2")
        self.assertEqual(code, 200)
        self.assertGreater(server._chronicle_epochs.get(st.id, 0), ep_del)
        reloaded = harness.load_story(st.id)
        self.assertEqual(reloaded.story_cards, [])
        self.assertEqual(chronicle.ensure_chronicle_state(reloaded)["clock"]["minutes"], 600)

        # PATCH segment with /eth rewinds Chronicle & bumps epoch
        ep_eth = server._chronicle_epochs.get(st.id, 0)
        code, res_eth = self._req("PATCH", f"/api/stories/{st.id}/segments/a1", {"text": "/eth"})
        self.assertEqual(code, 200)
        self.assertTrue(res_eth.get("erased_to_here"))
        self.assertGreater(server._chronicle_epochs.get(st.id, 0), ep_eth)
        reloaded = harness.load_story(st.id)
        self.assertFalse(chronicle.ensure_chronicle_state(reloaded)["initialized"])

        # PATCH story_cards prunes orphaned card_memories & locked_card_ids
        st2 = harness.load_story(st.id)
        st2.story_cards = [harness.StoryCard(id="c_keep", title="Keep", card_type="Lore", keys="Keep", entry="Ok.")]
        ch2 = chronicle.ensure_chronicle_state(st2)
        ch2["card_memories"]["c_orphan"] = {"memory": "[D1 09:00] Old note", "updated_at_stamp": "D1 09:00"}
        ch2["config"]["locked_card_ids"] = ["c_orphan", "c_keep"]
        harness.save_story(st2)
        code, _ = self._req("PATCH", f"/api/stories/{st.id}", {"story_cards": [{"id": "c_keep", "title": "Keep", "card_type": "Lore", "keys": "Keep", "entry": "Ok."}]})
        self.assertEqual(code, 200)
        reloaded2 = harness.load_story(st.id)
        ch_after = chronicle.ensure_chronicle_state(reloaded2)
        self.assertNotIn("c_orphan", ch_after["card_memories"])
        self.assertEqual(ch_after["config"]["locked_card_ids"], ["c_keep"])

        # Compression shrink check: non-shrinking output does not overwrite and sets backoff
        ch_after["config"]["locked_card_ids"] = []
        ch_after["card_memories"]["c_keep"] = {"memory": "[D1 09:00] " + ("a" * 450), "updated_at_stamp": "D1 09:00"}
        ch_after["config"]["card_memory_limit"] = 400
        harness.save_story(reloaded2)
        orig_mem = ch_after["card_memories"]["c_keep"]["memory"]
        epoch = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = epoch
        with patch.object(
            server,
            "_call_llm_messages_oneshot",
            side_effect=[json.dumps({"time": {"delta_minutes": 1}}), "x" * 600],
        ):
            server._run_chronicle_update(st.id, epoch, "Opening.")
        reloaded3 = harness.load_story(st.id)
        slot = chronicle.ensure_chronicle_state(reloaded3)["card_memories"]["c_keep"]
        self.assertEqual(slot["memory"], orig_mem)
        self.assertGreater(slot.get("compress_skip_until_len", 0), len(orig_mem))

    def test_thinking_disabled_payload_across_providers(self) -> None:
        msgs = [{"role": "user", "content": "hi"}]
        llama = server._build_chat_payload(
            {"provider_type": "llama_cpp", "llm_url": "http://127.0.0.1:8080", "model": "test"},
            msgs,
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
        )
        self.assertEqual(llama["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(llama["reasoning_effort"], "none")
        self.assertEqual(llama["messages"], msgs)
        self.assertNotIn("reasoning_budget_tokens", llama)
        self.assertNotIn("reasoning_format", llama)
        self.assertNotIn("response_format", llama)

        llama_no_prefill = server._build_chat_payload(
            {"provider_type": "llama_cpp", "llm_url": "http://127.0.0.1:8080", "model": "test"},
            msgs,
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
            allow_assistant_prefill=False,
        )
        self.assertEqual(llama_no_prefill["messages"], msgs)

        asst_msgs = [*msgs, {"role": "assistant", "content": "{"}]
        llama_existing_asst = server._build_chat_payload(
            {"provider_type": "llama_cpp", "llm_url": "http://127.0.0.1:8080", "model": "test"},
            asst_msgs,
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
        )
        self.assertEqual(llama_existing_asst["messages"], asst_msgs)

        openrouter = server._build_chat_payload(
            {"provider_type": "openai_compat", "llm_url": "https://openrouter.ai/api/v1", "model": "test"},
            msgs,
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
        )
        self.assertEqual(openrouter["reasoning"], {"enabled": False})
        self.assertEqual(openrouter["messages"], msgs)
        self.assertNotIn("reasoning_effort", openrouter)
        self.assertNotIn("reasoning_format", openrouter)
        self.assertNotIn("response_format", openrouter)

        generic = server._build_chat_payload(
            {"provider_type": "openai_compat", "llm_url": "https://api.example.com/v1", "model": "test"},
            msgs,
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
        )
        self.assertNotIn("reasoning_effort", generic)
        self.assertEqual(generic["messages"], msgs)
        self.assertNotIn("chat_template_kwargs", generic)
        self.assertNotIn("reasoning_format", generic)
        self.assertNotIn("response_format", generic)

    def test_chronicle_updater_prefill_and_400_fallback(self) -> None:
        st = harness.Story(
            id="ch_prefill",
            title="Prefill Test",
            character_name="Alex",
            segments=[harness.Segment(id="o1", kind="opening", text="Opening.")],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        chronicle.apply_updater_delta(st, {"time": {"set_day": 1, "set_minutes": 600}})
        harness.save_story(st)

        calls: list[tuple[list[dict], dict]] = []

        def fake_oneshot_prefill(messages, **kwargs):
            calls.append((messages, kwargs))
            return '"time": {"delta_minutes": 5}}'

        epoch = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = epoch
        with (
            patch.object(server, "_should_use_json_schema", return_value=False),
            patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_oneshot_prefill),
        ):
            server._run_chronicle_update(st.id, epoch, "Opening.")

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0][-1], {"role": "assistant", "content": "{"})
        self.assertEqual(calls[0][1].get("max_retries"), 0)
        reloaded = harness.load_story(st.id)
        t1 = chronicle.ensure_chronicle_state(reloaded)["clock"]["minutes"]

        calls.clear()

        def fake_oneshot_400(messages, **kwargs):
            calls.append((messages, kwargs))
            if len(calls) == 1:
                raise urllib.error.HTTPError("http://127.0.0.1:8080/v1/chat/completions", 400, "Bad Request", {}, None)
            return '{"time": {"delta_minutes": 7}}'

        epoch2 = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = epoch2
        with (
            patch.object(server, "_should_use_json_schema", return_value=False),
            patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_oneshot_400),
        ):
            server._run_chronicle_update(st.id, epoch2, "Opening.")

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0][-1], {"role": "assistant", "content": "{"})
        self.assertNotEqual(calls[1][0][-1], {"role": "assistant", "content": "{"})
        self.assertEqual(calls[1][1].get("max_retries"), 0)
        self.assertIs(calls[1][1].get("allow_assistant_prefill"), False)
        reloaded2 = harness.load_story(st.id)
        self.assertEqual(chronicle.ensure_chronicle_state(reloaded2)["clock"]["minutes"], t1 + 7)
        self.assertIsNone(server._chronicle_last_error.get(st.id))

    def test_turn1_prompt_compaction_and_skip_card_scan(self) -> None:
        st = harness.Story(
            id="ch_turn1_compact",
            title="Compact Turn 1",
            character_name="Alex",
            segments=[
                harness.Segment(id="o1", kind="opening", text="Mara waves from behind the counter at the Red Lantern."),
                harness.Segment(id="a1", kind="ai", text="Rain taps against the inn window."),
            ],
            story_cards=[
                harness.StoryCard(id="c1", title="Mara", card_type="Character", keys="Mara", entry="Mara owns the inn."),
                harness.StoryCard(id="c2", title="Bellhaven", card_type="Location", keys="Bellhaven", entry="Distant harbor town."),
                harness.StoryCard(id="c3", title="Kael", card_type="Character", keys="Kael", entry="Offscreen mercenary."),
                harness.StoryCard(id="c4", title="Voss", card_type="Character", keys="Voss", entry="Offscreen headmistress."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        ch = chronicle.ensure_chronicle_state(st)
        ch["config"]["card_cooldown"] = 1
        harness.save_story(st)

        msgs = chronicle.build_updater_messages(st, ch, "Rain taps against the inn window.")
        user_msg = msgs[1]["content"]
        self.assertIn("Mara owns the inn.", user_msg)
        self.assertNotIn("Distant harbor town.", user_msg)
        self.assertNotIn("Offscreen mercenary.", user_msg)
        self.assertNotIn("Offscreen headmistress.", user_msg)
        self.assertIn('"Bellhaven" (Location)', user_msg)
        self.assertNotIn('"facts_remove"', user_msg)
        self.assertNotIn('"card_memory_adds"', user_msg)
        self.assertNotIn('"timeline_entry"', user_msg)
        self.assertNotIn('"new_card_requests"', user_msg)

        # Turn 1 must populate opening_banned without calling scan_card_candidates even if cooldown=1
        epoch = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = epoch
        with (
            patch.object(chronicle, "scan_card_candidates", side_effect=AssertionError("must not scan on Turn 1")),
            patch.object(server, "_call_llm_messages_oneshot", return_value='{"time":{"delta_minutes":2,"set_day":1,"set_minutes":600}}'),
        ):
            server._run_chronicle_update(st.id, epoch, "Rain taps against the inn window.")
        reloaded = harness.load_story(st.id)
        self.assertTrue(chronicle.ensure_chronicle_state(reloaded)["opening_banned"])

    def test_v2_partial_json_repair_and_exact_diagnostics(self) -> None:
        # Truncated inside string value
        raw1 = '{"time":{"delta_minutes":5},"characters":[{"name":"Elena","mood":"wa'
        obj1, info1 = chronicle.parse_json_object_with_info(raw1)
        self.assertIsNotNone(obj1)
        self.assertTrue(info1["repaired"])
        self.assertEqual(info1["repair_kind"], "truncated")
        self.assertEqual(obj1["time"]["delta_minutes"], 5)
        self.assertEqual(obj1["characters"][0]["name"], "Elena")

        # Truncated dangling key & partial literal
        raw2 = '{"time":{"delta_minutes":10},"characters":[{"name":"Elena","present":tr'
        obj2, info2 = chronicle.parse_json_object_with_info(raw2)
        self.assertIsNotNone(obj2)
        self.assertTrue(info2["repaired"])
        self.assertEqual(obj2["characters"][0]["name"], "Elena")

        # Line comment & raw newline inside string
        raw3 = '// header\n{"time":{"delta_minutes":3,"reason":"short\nchat"},}'
        obj3, info3 = chronicle.parse_json_object_with_info(raw3)
        self.assertIsNotNone(obj3)
        self.assertTrue(info3["repaired"])
        self.assertEqual(obj3["time"]["delta_minutes"], 3)

        # Exact error formatting for reasoning-only empty output vs token cap vs malformed
        err_reas = server._format_chronicle_parse_error(
            {"raw_len": 0, "reasoning_tokens": 412}, {"error": "empty output"}, 1100
        )
        self.assertIn("412 tokens in reasoning", err_reas)
        err_cap = server._format_chronicle_parse_error(
            {"raw_len": 40, "finish_reason": "length", "completion_tokens": 1100}, {"error": "EOF"}, 1100
        )
        self.assertIn("1100/1100", err_cap)

    def test_v2_three_tier_presence_and_sanity_guardrails(self) -> None:
        st = harness.Story(
            id="ch_v2_guardrails",
            title="Guardrails",
            character_name="Alex",
            segments=[
                harness.Segment(id="o1", kind="opening", text="You chat with Mara at the Inn."),
                harness.Segment(id="a1", kind="ai", text="You wonder what Captain Voss is planning tonight."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600, "location": "Red Lantern Inn"},
                "player": {"carrying": ["brass key", "lantern"]},
                "characters": [
                    {
                        "name": "Mara",
                        "role": "Innkeeper",
                        "voice": "Warm and brisk",
                        "mood": "Cheerful",
                        "thought": "Needs to restock cider.",
                        "secret": "Hiding a forged pass under the counter.",
                        "stance": "warm",
                        "trend": "warming",
                        "links": ["Voss: wary of"],
                        "knows_add": ["Alex arrived yesterday", "False rumor"],
                        "present": True,
                    },
                    {
                        "name": "Captain Voss",
                        "role": "Watch Captain",
                        "mood": "Stern",
                        "thought": "Secretly plans a raid at midnight.",
                        "location": "North Gate",
                        "present": False,
                    },
                ],
            },
        )
        blocks = chronicle.build_prompt_blocks(st)
        tail = blocks["volatile_tail"]
        # Mentioned offscreen NPC must NOT be promoted into Active Characters or leak private thought
        self.assertIn("## Mentioned (NOT Present)", tail)
        self.assertIn("[OFFSCREEN — do not teleport into scene]", tail)
        self.assertNotIn("Secretly plans a raid at midnight.", tail)
        self.assertIn("[warm/warming]", tail)
        self.assertIn("Links: Voss: wary of", tail)
        self.assertIn("Hiding a forged pass", tail)

        # Spoilers hidden in UI summary hides secret too
        pub = chronicle.build_chronicle_summary(st, include_spoilers=False)
        mara_pub = next(c for c in pub["characters"] if c["name"] == "Mara")
        self.assertEqual(mara_pub["secret"], "")
        self.assertTrue(mara_pub["secret_hidden"])

        # carrying_add / carrying_remove preserves prior items; knows_remove deletes outdated belief;
        # location change auto-offscreens unmentioned NPCs; bogus time jump clamped on short dialogue
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"delta_minutes": 240, "location": "Town Square"},
                "player": {"carrying_add": ["sealed letter"], "carrying_remove": ["lantern"]},
                "characters": [{"name": "Mara", "knows_remove": ["False rumor"]}],
            },
            latest_ai_text="You step outside into the crisp breeze and tuck the sealed letter into your coat.",
        )
        ch = chronicle.ensure_chronicle_state(st)
        self.assertEqual(ch["player"]["carrying"], ["brass key", "sealed letter"])
        self.assertEqual(ch["clock"]["minutes"], 630)  # clamped from +240m to +30m
        mara = ch["characters"]["mara"]
        self.assertFalse(mara["present"])
        self.assertEqual(mara["location"], "Red Lantern Inn")
        self.assertNotIn("False rumor", mara["knows"])

    def test_v2_temporal_facts_threads_card_dedup_and_echo_slop(self) -> None:
        st = harness.Story(
            id="ch_v2_world",
            title="Living World",
            character_name="Alex",
            segments=[
                harness.Segment(id="a1", kind="ai", text="She pauses as a shiver runs down your spine."),
                harness.Segment(id="a2", kind="ai", text="She glances toward the alley with a breath you didn't know you were holding."),
                harness.Segment(id="a3", kind="ai", text="She steps back from the lantern glow."),
            ],
            story_cards=[
                harness.StoryCard(id="card_elena", title="Elena", card_type="Character", keys="Elena", entry="Elena is a sharp smuggler."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        ch = chronicle.ensure_chronicle_state(st)
        ch["config"]["slop_guard"] = True
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600, "location": "Alley"},
                "characters": [{"name": "Elena", "role": "Smuggler", "voice": "Clipped", "mood": "Alert", "present": True}],
                "facts_add": ["The east gate is locked.", "Mayor holds the seal."],
                "threads_upsert": [{"title": "Guard Investigation", "progress": 2, "max": 4, "trigger_note": "Warrant issued"}],
            },
        )
        # Card dedup: when card_elena is triggered, static role/voice omitted from volatile_tail
        blocks_trig = chronicle.build_prompt_blocks(st, triggered_card_ids={"card_elena"})
        self.assertIn("**Elena**", blocks_trig["volatile_tail"])
        self.assertNotIn("Voice: Clipped", blocks_trig["volatile_tail"])
        self.assertIn("Guard Investigation [2/4]", blocks_trig["volatile_tail"])
        self.assertIn("[F1] The east gate is locked.", blocks_trig["static_prefix"])

        # Pin F2, supersede F1, try removing pinned F2 (must survive)
        chronicle.apply_manual_override(st, {"fact_pin": {"id": "F2", "pinned": True}})
        chronicle.apply_updater_delta(
            st,
            {
                "facts_supersede": [{"id": "F1", "text": "The east gate was blasted open."}],
                "facts_remove": ["F2"],
                "threads_upsert": [{"id": "T1", "delta": 2}],
                "characters": [{"op": "rename", "old_name": "Elena", "name": "Elena Vance"}],
            },
        )
        self.assertIn("The east gate was blasted open.", ch["facts"])
        self.assertNotIn("The east gate is locked.", ch["facts"])
        self.assertIn("Mayor holds the seal.", ch["facts"])
        self.assertEqual(ch["threads"][0]["status"], "triggered")
        # Rename synced Story Card keys
        self.assertIn("Elena Vance", st.story_cards[0].keys)
        # Echo guard detected repeated opener ("she") and slop cliché
        self.assertTrue(any("she" in e.lower() or "shiver" in e.lower() or "breath" in e.lower() for e in ch["last_echoes"]))

        # Auto-Card KEYS:/ENTRY: parser + Chronicle dossier seeding
        gen_msgs = chronicle.build_card_generation_messages(st, ch, "Elena Vance", "Character")
        self.assertIn("Chronicle dossier:", gen_msgs[1]["content"])
        keys_str, entry_str = chronicle.parse_card_generation_output(
            "KEYS: Elena Vance, Elena, The Smuggler\nENTRY: Elena Vance runs contraband through the east gate.",
            "Elena Vance",
        )
        self.assertIn("Elena Vance", keys_str)
        self.assertIn("The Smuggler", keys_str)
        self.assertEqual(entry_str, "Elena Vance runs contraband through the east gate.")

        # Next morning manual override jumps cleanly to Day 2 08:00
        chronicle.apply_manual_override(st, {"next_morning": True})
        self.assertEqual(ch["clock"]["day"], 2)
        self.assertEqual(ch["clock"]["minutes"], 480)

    def test_v2_catchup_queue_slot_pinning_schema_tiering_and_granular_epoch(self) -> None:
        st = harness.Story(
            id="ch_v2_server",
            title="Server V2",
            character_name="Alex",
            segments=[
                harness.Segment(id="o1", kind="opening", text="Rain falls over the harbor."),
                harness.Segment(id="a1", kind="ai", text="First turn at the docks."),
                harness.Segment(id="a2", kind="ai", text="Second turn entering the warehouse."),
            ],
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
        )
        chronicle.apply_updater_delta(st, {"time": {"set_day": 1, "set_minutes": 600}}, target_seg_id="o1")
        harness.save_story(st)

        # Granular epoch guard: toggling show_thoughts_in_ui does NOT bump epoch; editing clock DOES
        ep_before = server._get_chronicle_epoch(st.id)
        code, _ = self._req("PATCH", f"/api/stories/{st.id}/chronicle", {"config": {"show_thoughts_in_ui": True}})
        self.assertEqual(code, 200)
        self.assertEqual(server._get_chronicle_epoch(st.id), ep_before)
        code2, _ = self._req("PATCH", f"/api/stories/{st.id}/chronicle", {"advance_minutes": 15})
        self.assertEqual(code2, 200)
        self.assertGreater(server._get_chronicle_epoch(st.id), ep_before)

        # Slot pinning payload: id_slot omitted when None (-np 1), included when >=0 (-np 2)
        cfg_llama = {"llm_url": "http://127.0.0.1:8080", "api_key": "", "model": "gemma4", "provider_type": "llama_cpp"}
        p_np1 = server._build_chat_payload(cfg_llama, [{"role": "user", "content": "hi"}], stream=False)
        self.assertNotIn("id_slot", p_np1)
        p_np2 = server._build_chat_payload(cfg_llama, [{"role": "user", "content": "hi"}], stream=False, id_slot=1)
        self.assertEqual(p_np2["id_slot"], 1)

        # Schema tiering: Gemma uses Tier 1 json_schema (no assistant prefill); Inkling uses Tier 2
        self.assertTrue(server._should_use_json_schema(cfg_llama, "gemma-4-26b"))
        self.assertFalse(server._should_use_json_schema(cfg_llama, "Inkling-2-Mini-Q4"))

        # Turn catch-up queue: scheduling while inflight queues instead of dropping
        gate = threading.Event()
        seen_calls: list[str] = []

        def fake_oneshot_queue(messages, **kwargs):
            seen_calls.append(messages[1]["content"])
            if len(seen_calls) == 1:
                gate.wait(timeout=3.0)
                return '{"time":{"delta_minutes":5}}'
            return '{"time":{"delta_minutes":7}}'

        with (
            patch.object(server, "_should_use_json_schema", return_value=False),
            patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_oneshot_queue),
        ):
            ok1 = server._schedule_chronicle_update(st.id, "First turn at the docks.", "", target_seg_id="a1")
            self.assertTrue(ok1)
            ok2 = server._schedule_chronicle_update(st.id, "Second turn entering the warehouse.", "", target_seg_id="a2")
            self.assertTrue(ok2)
            gate.set()
            self.assertTrue(server._wait_chronicle_idle(st.id, timeout=5.0))
        self.assertEqual(len(seen_calls), 2)
        reloaded = harness.load_story(st.id)
        self.assertEqual(chronicle.ensure_chronicle_state(reloaded)["clock"]["minutes"], 615 + 5 + 7)
        self.assertEqual(chronicle.ensure_chronicle_state(reloaded)["last_tracked_seg_id"], "a2")

        # Auxiliary Chronicle endpoint routing & public masking
        saved_ep = harness.save_endpoint_config({
            "llm_url": "http://127.0.0.1:8080",
            "chronicle_llm_url": "http://127.0.0.1:8081",
            "chronicle_model": "qwen-4b",
            "chronicle_api_key": "sk-secret-1234567890",
        })
        pub_ep = harness.public_endpoint_config(saved_ep)
        self.assertEqual(pub_ep["chronicle_llm_url"], "http://127.0.0.1:8081")
        self.assertEqual(pub_ep["chronicle_model"], "qwen-4b")
        self.assertTrue(pub_ep["chronicle_has_api_key"])
        self.assertNotIn("secret", pub_ep["chronicle_api_key_preview"])

        # Tier 1 json_schema 400 fallback caches False and recovers via Tier 2 prefill
        server._clear_llm_caches()
        tier_calls: list[dict] = []

        def fake_tier1_400(messages, **kwargs):
            tier_calls.append(kwargs)
            if kwargs.get("response_format"):
                raise urllib.error.HTTPError("http://127.0.0.1:18080/v1/chat/completions", 400, "Bad Request", {}, None)
            return '"time":{"delta_minutes":4}}'

        ep_t1 = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = ep_t1
        with (
            patch.object(server, "_should_use_json_schema", return_value=True),
            patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_tier1_400),
        ):
            server._run_chronicle_update(st.id, ep_t1, "Second turn entering the warehouse.")
        self.assertEqual(len(tier_calls), 2)
        self.assertIn("response_format", tier_calls[0])
        self.assertNotIn("response_format", tier_calls[1])
        self.assertIsNone(server._chronicle_last_error.get(st.id))

        # Adaptive emergency retry when truncated & unrepairable
        em_calls: list[int] = []

        def fake_truncated_then_emergency(messages, **kwargs):
            em_calls.append(kwargs.get("max_tokens", 0))
            if len(em_calls) == 1:
                if isinstance(kwargs.get("meta_out"), dict):
                    kwargs["meta_out"]["finish_reason"] = "length"
                    kwargs["meta_out"]["completion_tokens"] = 1100
                return "not even close to json"
            return '"time":{"delta_minutes":6}}'

        ep_em = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = ep_em
        with (
            patch.object(server, "_should_use_json_schema", return_value=False),
            patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_truncated_then_emergency),
        ):
            server._run_chronicle_update(st.id, ep_em, "Second turn entering the warehouse.")
        self.assertEqual(len(em_calls), 2)
        self.assertEqual(em_calls[1], 700)
        self.assertIsNone(server._chronicle_last_error.get(st.id))

    def test_batch6_segment_edit_rewind_and_pending_error_clear(self) -> None:
        # #127: PATCH /api/stories/<id>/segments/<seg_id> rewinds Chronicle state
        st = harness.Story(
            id="s_b6_edit",
            title="Edit Rewind",
            character_name="Maya",
            attached_scripts=[{"script_id": chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
            segments=[
                harness.Segment(id="open1", kind="opening", text="Night falls."),
                harness.Segment(id="ai1", kind="ai", text="Marcus arrives with a letter."),
            ],
        )
        chronicle.ensure_chronicle_state(st)
        chronicle.save_checkpoint(st, "ai1")
        chronicle.apply_updater_delta(
            st,
            {
                "time": {"set_day": 1, "set_minutes": 600},
                "characters": [{"op": "upsert", "name": "Marcus", "role": "Courier"}],
            },
        )
        harness.save_story(st)
        self.assertIn("marcus", chronicle.ensure_chronicle_state(harness.load_story(st.id))["characters"])

        status, _ = self._req("PATCH", f"/api/stories/{st.id}/segments/ai1", {"text": "The street is silent."})
        self.assertEqual(status, 200)
        reloaded = harness.load_story(st.id)
        self.assertNotIn("marcus", chronicle.ensure_chronicle_state(reloaded)["characters"])

        # #126: Promoting a queued _chronicle_pending update clears stale _chronicle_last_error
        calls = 0

        def fail_once_then_skip(messages, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("transient aux outage")
            return '{"time":{"delta_minutes":2}}'

        ep = server._bump_chronicle_epoch(st.id)
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = ep
            server._chronicle_pending[st.id] = {
                "latest_ai_text": "Second beat.",
                "recent_user_text": "",
                "target_seg_id": "ai1",
                "offscreen_tick_hint": False,
            }
        observed_err_during_second: list[str | None] = []

        def spy_call(messages, **kwargs):
            if calls >= 1:
                observed_err_during_second.append(server._chronicle_last_error.get(st.id))
            return fail_once_then_skip(messages, **kwargs)

        with (
            patch.object(server, "_should_use_json_schema", return_value=False),
            patch.object(server, "_call_llm_messages_oneshot", side_effect=spy_call),
        ):
            server._run_chronicle_update(st.id, ep, "First beat.")
            # Wait for promoted thread to finish
            deadline = time.time() + 3.0
            while time.time() < deadline:
                with server._chronicle_lock:
                    if st.id not in server._chronicle_inflight:
                        break
                time.sleep(0.02)
        self.assertTrue(observed_err_during_second)
        self.assertIsNone(observed_err_during_second[0])
        self.assertIsNone(server._chronicle_last_error.get(st.id))


if __name__ == "__main__":
    unittest.main()
