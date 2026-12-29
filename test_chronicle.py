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
        tracked_line = next(line for line in user_msg.splitlines() if line.startswith("Tracked NPCs: "))
        tracked_json = json.loads(tracked_line.split("Tracked NPCs: ", 1)[1])
        self.assertLessEqual(len(tracked_json), chronicle._MAX_CHARACTERS_IN_UPDATER)
        self.assertIn("PresentNPC", tracked_json)
        self.assertIn("MentionedNPC", tracked_json)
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
        self.assertEqual(llama["messages"][-1], {"role": "assistant", "content": "\n"})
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
        self.assertEqual(generic["reasoning_effort"], "none")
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
        with patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_oneshot_prefill):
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
        with patch.object(server, "_call_llm_messages_oneshot", side_effect=fake_oneshot_400):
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
        self.assertIn('"title": "Bellhaven"', user_msg)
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


if __name__ == "__main__":
    unittest.main()
