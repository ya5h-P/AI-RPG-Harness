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
        self.assertIn("Established Facts", plan["messages"][0]["content"])
        self.assertIn("Timeline", plan["messages"][0]["content"])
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
        self.assertIn('"title": "Mara"', later_user)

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
        self.assertIn("Know 0", large["volatile_tail"])
        self.assertIn("Unknown 0", large["volatile_tail"])
        self.assertIn("Event 0", large["static_prefix"])
        self.assertIn("Mem 0", large["volatile_tail"])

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


class TestChronicleServerIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.orig_data_dir, self.orig_db_path = harness.DATA_DIR, harness.DB_PATH
        self.orig_scenarios, self.orig_stories = harness.SCENARIOS_DIR, harness.STORIES_DIR
        harness.DATA_DIR = Path(self.tmp.name)
        harness.DB_PATH = harness.DATA_DIR / "ai_dungeon.db"
        harness.SCENARIOS_DIR = harness.DATA_DIR / "scenarios"
        harness.STORIES_DIR = harness.DATA_DIR / "stories"
        harness.db.reset_init_cache(harness.DB_PATH)
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        harness.db.reset_init_cache(harness.DB_PATH)
        harness.DATA_DIR, harness.DB_PATH = self.orig_data_dir, self.orig_db_path
        harness.SCENARIOS_DIR, harness.STORIES_DIR = self.orig_scenarios, self.orig_stories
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

        # Simulate background update running -> generate must return 409 with exact message
        with server._chronicle_lock:
            server._chronicle_inflight[st.id] = 999
        try:
            code, err = self._req("POST", f"/api/stories/{st.id}/generate", {"mode": "do", "text": "look around"})
            self.assertEqual(code, 409)
            self.assertEqual(err.get("error"), "Background generation is running, please wait")
            code2, info = self._req("GET", f"/api/stories/{st.id}")
            self.assertEqual(code2, 200)
            self.assertTrue(info["chronicle_updating"])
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


if __name__ == "__main__":
    unittest.main()
