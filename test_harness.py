import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import urllib.error
import urllib.request

import harness
import script_runner
import server


class TestHarness(unittest.TestCase):
    def test_format_player_text_modes(self):
        self.assertEqual(harness.format_player_text("say", "hello there"), 'You say, "hello there"')
        self.assertEqual(harness.format_player_text("say", '"Already quoted"'), 'You say, "Already quoted"')
        self.assertEqual(harness.format_player_text("do", "pick up a bucket"), "You pick up a bucket.")
        self.assertEqual(harness.format_player_text("do", "Open the door!"), "You open the door!")
        self.assertEqual(harness.format_player_text("do", "you look around"), "You look around.")
        self.assertEqual(harness.format_player_text("do", "i look around"), "You look around.")
        self.assertEqual(harness.format_player_text("do", "I'm checking my pockets"), "You're checking your pockets.")
        self.assertEqual(harness.format_player_text("do", "I am bracing myself"), "You are bracing yourself.")
        self.assertEqual(
            harness.format_player_text("do", "she pulls me closer"),
            "She pulls you closer.",
        )
        self.assertEqual(
            harness.format_player_text("do", "he grips my shoulders"),
            "He grips your shoulders.",
        )
        self.assertEqual(
            harness.format_player_text("do", "they start at a slow pace"),
            "They start at a slow pace.",
        )
        self.assertEqual(
            harness.format_player_text("do", "we keep moving"),
            "We keep moving.",
        )
        self.assertEqual(
            harness.format_player_text("do", "A man walks up and puts down a coin"),
            "A man walks up and puts down a coin.",
        )
        self.assertEqual(
            harness.format_player_text("do", "slowly the laps finish"),
            "Slowly the laps finish.",
        )
        self.assertEqual(
            harness.format_player_text("do", "slowly walk up to her"),
            "You slowly walk up to her.",
        )
        self.assertEqual(harness.format_player_text("do", "smile,"), "You smile.")
        self.assertEqual(
            harness.format_player_text("story", "A cold wind blows across the hall."),
            "A cold wind blows across the hall.",
        )

    def test_format_player_text_third_person(self):
        self.assertEqual(
            harness.format_player_text("say", "hello", third_person=True, character_name="Kael"),
            'Kael says, "hello"',
        )
        self.assertEqual(
            harness.format_player_text("say", "hello", third_person=True, character_name=""),
            'They say, "hello"',
        )
        self.assertEqual(
            harness.format_player_text("do", "i look around", third_person=True, character_name="Kael"),
            "Kael look around.",
        )
        self.assertEqual(
            harness.format_player_text("do", "picks up a bucket", third_person=True, character_name="Kael"),
            "Kael picks up a bucket.",
        )

    def test_build_chat_messages_alternates_roles(self):
        story = harness.Story(
            id="s1",
            title="Test",
            ai_instructions="Custom GM instructions.",
            story_summary="You entered the cave.",
            plot_essentials="You carry a lantern.",
            authors_note="Use 17th century language.",
            segments=[
                harness.Segment(id="1", kind="opening", text="Darkness surrounds you."),
                harness.Segment(id="2", kind="do", text="You light the lantern."),
                harness.Segment(id="3", kind="ai", text="Warm amber light fills the cave."),
                harness.Segment(id="4", kind="story", text="A distant drip echoes."),
                harness.Segment(id="5", kind="say", text='You say, "Hello?"'),
            ],
        )
        msgs = harness.build_chat_messages(story)
        self.assertEqual([m["role"] for m in msgs], ["system", "user", "assistant", "user"])
        self.assertIn("Custom GM instructions.", msgs[0]["content"])
        self.assertIn("You entered the cave.", msgs[0]["content"])
        self.assertIn("You carry a lantern.", msgs[0]["content"])
        self.assertIn("Darkness surrounds you.", msgs[1]["content"])
        self.assertIn("You light the lantern.", msgs[1]["content"])
        self.assertEqual(msgs[2]["content"], "Warm amber light fills the cave.")
        self.assertIn("A distant drip echoes.", msgs[3]["content"])
        self.assertIn('You say, "Hello?"', msgs[3]["content"])
        self.assertIn("Use 17th century language.", msgs[3]["content"])

    def test_build_chat_messages_back_to_back_ai_continue(self):
        story = harness.Story(
            id="s2",
            title="Test2",
            segments=[
                harness.Segment(id="1", kind="opening", text="Scene."),
                harness.Segment(id="2", kind="ai", text="First beat."),
                harness.Segment(id="3", kind="ai", text="Second beat."),
            ],
        )
        msgs = harness.build_chat_messages(story)
        self.assertEqual(
            [m["role"] for m in msgs],
            ["system", "user", "assistant", "user", "assistant", "user"],
        )

    def test_unicode_memory_ranking(self):
        for word in ("Москва", "東京", "龍", "Été"):
            with self.subTest(word=word):
                match = harness.MemoryItem(id="old", text=word, created_at="2026-01-01")
                other = harness.MemoryItem(id="new", text="lantern", created_at="2026-01-02")
                ranked = harness.rank_memories([match, other], word.lower())
                self.assertEqual(ranked[0], (match, 1.0))

    def test_trim_pinned_lore_without_mutating_story(self):
        entry = "龍" * 30
        card = harness.StoryCard(id="c", title="Dragon", keys="", entry=entry, is_pinned=True)
        story = harness.Story(id="s", title="Story", story_cards=[card])
        selected = harness.find_triggered_story_cards(story, card_budget_tokens=8)
        self.assertEqual([c.entry for c in selected], ["龍" * 5])
        self.assertEqual(card.entry, entry)
        self.assertEqual(harness.find_triggered_story_cards(story), [card])
        self.assertEqual(harness.find_triggered_story_cards(story, card_budget_tokens=3), [])

    def test_story_card_budget_includes_heading_and_separator(self):
        cards = [harness.StoryCard(id=k, title=k, keys=k, entry=k) for k in ("gate", "rune")]
        story = harness.Story(id="s", title="Story", story_cards=cards, world_description="gate rune")
        self.assertEqual(harness.find_triggered_story_cards(story, card_budget_tokens=5), cards[:1])
        self.assertEqual(harness.find_triggered_story_cards(story, card_budget_tokens=6), cards)

    def test_rank_memories_and_dropped_memories_warning(self):
        self.assertEqual(harness.rank_memories([], "lantern"), [])
        m_old = harness.MemoryItem(id="m_old", text="Bronze key in the cellar.", created_at="2026-01-01T00:00:00Z")
        m_new = harness.MemoryItem(id="m_new", text="Bronze key in the cellar.", created_at="2026-01-02T00:00:00Z")
        # Short/stop-only query falls back to reversed order with 0.0 score
        short_ranked = harness.rank_memories([m_old, m_new], "a")
        self.assertEqual([(m.id, s) for m, s in short_ranked], [("m_new", 0.0), ("m_old", 0.0)])
        # Tie-break by created_at descending
        tie_ranked = harness.rank_memories([m_old, m_new], "bronze key")
        self.assertEqual([m.id for m, _ in tie_ranked], ["m_new", "m_old"])
        self.assertEqual(tie_ranked[0][1], tie_ranked[1][1])

        # Tight mem_budget drops excess memories and emits warning
        many_mems = [
            harness.MemoryItem(id=f"m{i}", text=f"Lantern clue number {i} " + ("detail " * 40))
            for i in range(6)
        ]
        st = harness.Story(
            id="drop_mem",
            title="Drop Mem",
            settings=harness.StorySettings(context_length=1024, max_tokens=200, memory_bank_enabled=True),
            memories=many_mems,
            segments=[harness.Segment(id="s1", kind="do", text="You inspect the lantern clue.")],
        )
        plan = harness.build_context_plan(st, apply_context_scripts=False)
        self.assertTrue(any("Memory Bank item(s) omitted" in w for w in plan["warnings"]))

    def test_context_splicing_and_edge_cases(self):
        # 1. max_context_limit < 1024 clamps context_limit, whitespace-only segments skipped
        st_small = harness.Story(
            id="small_max_ctx",
            title="Small Max",
            settings=harness.StorySettings(context_length=4096, max_tokens=100),
            segments=[
                harness.Segment(id="w1", kind="story", text="   \n  "),
                harness.Segment(id="s1", kind="do", text="You knock."),
            ],
        )
        plan_small = harness.build_context_plan(st_small, apply_context_scripts=False, max_context_limit=512)
        self.assertEqual(plan_small["context_limit"], 512)
        sec_small = {s["key"]: s["text"] for s in plan_small["sections"]}
        self.assertEqual(sec_small["history"], "> You knock.")

        # 2. find_triggered_story_cards with card_budget_tokens > 500
        big_cards = [
            harness.StoryCard(id="c1", title="Rune", keys="rune", entry="Glowing rune. " * 20),
            harness.StoryCard(id="c2", title="Gate", keys="gate", entry="Iron gate. " * 300),
        ]
        st_cards = harness.Story(
            id="card_budget",
            title="Card Budget",
            story_cards=big_cards,
            segments=[harness.Segment(id="s1", kind="do", text="You touch the rune and gate.")],
        )
        selected = harness.find_triggered_story_cards(st_cards, scan_segments=4, card_budget_tokens=600)
        self.assertEqual([c.id for c in selected], ["c1"])

        # 3. Mocked run_js_hook: clearing Plot Essentials, mid-history edit collapse, and ok=False fallback
        st_script = harness.Story(
            id="ctx_splice",
            title="Ctx Splice",
            plot_essentials="Secret rule.",
            builtin_script={"enabled": True, "context": "return text;"},
            segments=[
                harness.Segment(id="s1", kind="opening", text="Opening beat."),
                harness.Segment(id="s2", kind="ai", text="Middle beat."),
                harness.Segment(id="s3", kind="do", text="Latest beat."),
            ],
        )
        # 3a. Clearing Plot Essentials to ""
        with mock.patch(
            "harness.run_js_hook",
            side_effect=lambda **kw: {
                "ok": True,
                "text": kw["text"].replace("Secret rule.", ""),
                "stop": False,
                "state": {},
                "storyCards": kw["story_cards"],
                "quests": [],
                "logs": [],
            },
        ):
            p_clear = harness.build_context_plan(st_script, apply_context_scripts=True)
        self.assertNotIn("Secret rule.", p_clear["messages"][1]["content"])

        # 3b. Multi-turn mid-history edit preserves turn boundaries
        with mock.patch(
            "harness.run_js_hook",
            side_effect=lambda **kw: {
                "ok": True,
                "text": kw["text"].replace("Middle beat.", "Edited middle beat."),
                "stop": False,
                "state": {},
                "storyCards": kw["story_cards"],
                "quests": [],
                "logs": [],
            },
        ):
            p_preserved = harness.build_context_plan(st_script, apply_context_scripts=True)
        self.assertEqual([m["role"] for m in p_preserved["messages"]], ["system", "user", "assistant", "user"])
        self.assertIn("Edited middle beat.", p_preserved["messages"][2]["content"])

        # 3c. ok=False preserves original messages and records script error
        with mock.patch(
            "harness.run_js_hook",
            return_value={"ok": False, "error": "boom", "text": "ignored", "stop": False, "logs": []},
        ):
            p_err = harness.build_context_plan(st_script, apply_context_scripts=True)
        self.assertEqual(len(p_err["messages"]), 4)
        self.assertTrue(any("boom" in e for e in st_script.script_logs))

    def test_overlap_continuation_and_trim_guards(self):
        # _strip_suffix_prefix_overlap mid-word and all-overlap guards
        self.assertEqual(harness._strip_suffix_prefix_overlap("alking away", "walk"), ("alking away", ""))
        self.assertEqual(
            harness._strip_suffix_prefix_overlap("Exact trailing clause", "Exact trailing clause"),
            ("Exact trailing clause", ""),
        )
        # Complete tail requires >=4 words & >=16 chars; incomplete tail allows >=2 words & >=6 chars
        self.assertEqual(
            harness._strip_suffix_prefix_overlap("red door opens", "You see the red door."),
            ("red door opens", ""),
        )
        self.assertEqual(
            harness._strip_suffix_prefix_overlap("red door creaks", "You push the red door"),
            ("creaks", "red door"),
        )

        # join_ai_continuation punctuation, em-dash, quote, lowercase, complete-sentence
        self.assertEqual(harness.join_ai_continuation("She paused", ", then spoke."), "She paused, then spoke.")
        self.assertEqual(harness.join_ai_continuation("Wait—", "he whispered."), "Wait—he whispered.")
        self.assertEqual(harness.join_ai_continuation("She said, \u201c", "Hello.\u201d"), "She said, \u201cHello.\u201d")
        self.assertEqual(harness.join_ai_continuation("The wind", "howls loudly."), "The wind howls loudly.")
        self.assertEqual(harness.join_ai_continuation("The door shuts.", "Rain falls."), "The door shuts.\n\nRain falls.")

        # trim_incomplete_sentence len // 4 guard
        early_dot = "Hi. " + ("a " * 40) + "unfinished"
        self.assertEqual(harness.trim_incomplete_sentence(early_dot), early_dot)

        # trim_incomplete_sentence skips abbreviations, decimals, dangling newline colons, and unclosed quotes
        self.assertEqual(
            harness.trim_incomplete_sentence("The door opens. Dr. Miller enters the"),
            "The door opens.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence("The gauge holds steady. Pressure hits 3.5 bars and"),
            "The gauge holds steady.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence('She turns back. He says, "Wait here. I need'),
            "She turns back.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence('She freezes. He calls out, "'),
            "She freezes.",
        )

        # _strip_suffix_prefix_overlap preserves opening quote of the next sentence
        self.assertEqual(
            harness._strip_suffix_prefix_overlap(
                'You step into the dark hall "Come in."',
                'You step into the dark hall.',
            ),
            ('"Come in."', 'You step into the dark hall'),
        )
        # remove_repeated_leading_sentences keeps abbreviations intact while matching
        cleaned_abbr, removed_abbr = harness.remove_repeated_leading_sentences(
            "Dr. Miller enters the ward. She checks the chart.",
            ["Alarm bells fade. Dr. Miller enters the ward."],
        )
        self.assertEqual(cleaned_abbr, "She checks the chart.")
        self.assertEqual(removed_abbr, ["Dr. Miller enters the ward."])

        # Short dialogue echoes like "Good night." are NOT stripped
        cleaned_short, removed_short = harness.remove_repeated_leading_sentences(
            '"Good night." She turns off the lamp.',
            ['Good night.'],
        )
        self.assertEqual(cleaned_short, '"Good night." She turns off the lamp.')
        self.assertEqual(removed_short, [])

        # NPC echoing a player `You say,` phrase is preserved as a valid reply
        cleaned_reply, removed_reply = harness.remove_repeated_leading_sentences(
            'She smiles softly. "Good night, sleep well."',
            ['You say, "Good night, sleep well."'],
        )
        self.assertEqual(cleaned_reply, 'She smiles softly. "Good night, sleep well."')
        self.assertEqual(removed_reply, [])
        cleaned_reply_direct, removed_reply_direct = harness.remove_repeated_leading_sentences(
            '"Good night, sleep well." She turns off the lamp.',
            ['You say, "Good night, sleep well."'],
        )
        self.assertEqual(cleaned_reply_direct, '"Good night, sleep well." She turns off the lamp.')
        self.assertEqual(removed_reply_direct, [])

    def test_undo_redo_erase_and_retry_variant_edges(self):
        # 1. undo_story on opening-only returns False; on non-opening without undo_stack pops segment
        opening_only = harness.Story(
            id="u1",
            title="U1",
            segments=[harness.Segment(id="o", kind="opening", text="Start.")],
        )
        self.assertFalse(harness.undo_story(opening_only))

        no_stack = harness.Story(
            id="u2",
            title="U2",
            segments=[
                harness.Segment(id="o", kind="opening", text="Start."),
                harness.Segment(id="s1", kind="do", text="You step forward."),
            ],
        )
        self.assertTrue(harness.undo_story(no_stack))
        self.assertEqual(len(no_stack.segments), 1)
        self.assertTrue(harness.redo_story(no_stack))
        self.assertEqual(len(no_stack.segments), 2)

        # 2. 25-entry undo/redo cap + push_undo_snapshot clears redo_stack
        capped = harness.Story(
            id="u3",
            title="U3",
            segments=[harness.Segment(id="o", kind="opening", text="Start.")],
        )
        for i in range(30):
            harness.push_undo_snapshot(capped)
            capped.segments.append(harness.Segment(id=f"s{i}", kind="do", text=f"Step {i}."))
        self.assertEqual(len(capped.undo_stack), 25)
        self.assertEqual(capped.redo_stack, [])
        for _ in range(25):
            self.assertTrue(harness.undo_story(capped))
        self.assertEqual(len(capped.redo_stack), 25)
        harness.push_undo_snapshot(capped)
        self.assertEqual(capped.redo_stack, [])

        # 3. erase_to_here no-op preserves redo_stack
        capped.redo_stack = [[{"id": "r1", "kind": "do", "text": "Redo item."}]]
        self.assertEqual(harness.erase_to_here(capped, "nonexistent"), 0)
        self.assertEqual(len(capped.redo_stack), 1)

        # 4. cycle_retry_variant: non-AI no-op, explicit variant_idx (clamped & same-idx), wrap-around
        non_ai = harness.Story(id="c1", title="C1", segments=[harness.Segment(id="s1", kind="do", text="Do.")])
        self.assertFalse(harness.cycle_retry_variant(non_ai))

        ai_story = harness.Story(
            id="c2",
            title="C2",
            segments=[harness.Segment(id="a1", kind="ai", text="V0", variants=["V0", "V1", "V2"], variant_idx=0)],
        )
        self.assertFalse(harness.cycle_retry_variant(ai_story, variant_idx=0))
        self.assertTrue(harness.cycle_retry_variant(ai_story, variant_idx=99))
        self.assertEqual(ai_story.segments[0].variant_idx, 2)
        self.assertEqual(ai_story.segments[0].text, "V2")
        self.assertTrue(harness.cycle_retry_variant(ai_story, direction=1))
        self.assertEqual(ai_story.segments[0].variant_idx, 0)
        self.assertTrue(harness.cycle_retry_variant(ai_story, direction=-1))
        self.assertEqual(ai_story.segments[0].variant_idx, 2)

    def test_memory_index_sync_and_context_script_roles(self):
        self.assertEqual(harness.resolve_context_limit(16384, 512), 512)
        self.assertEqual(harness.resolve_context_limit(256, 512), 256)

        mem_story = harness.Story(
            id="mem_sync_story",
            title="Memory Sync",
            segments=[
                harness.Segment(id="op", kind="opening", text="Start."),
                harness.Segment(id="u1", kind="do", text="You walk."),
                harness.Segment(id="a1", kind="ai", text="Wind blows."),
            ],
            memories=[
                harness.MemoryItem(id="m_early", text="Started.", start_idx=0, end_idx=1),
                harness.MemoryItem(id="m_late", text="Walked and felt wind.", start_idx=1, end_idx=3),
            ],
            last_summarized_count=3,
            last_memory_bank_count=3,
        )
        self.assertTrue(harness.erase_last_segment(mem_story))
        self.assertEqual(len(mem_story.segments), 2)
        self.assertEqual(mem_story.last_summarized_count, 2)
        self.assertEqual(mem_story.last_memory_bank_count, 2)
        self.assertEqual([m.id for m in mem_story.memories], ["m_early"])

        self.assertEqual(harness.erase_to_here(mem_story, "op"), 1)
        self.assertEqual(len(mem_story.segments), 1)
        self.assertEqual(mem_story.last_summarized_count, 1)

        ctx_story = harness.Story(
            id="ctx_roles_story",
            title="Context Roles",
            plot_essentials="Hero is tired.",
            builtin_script={"enabled": True, "context": "return text;"},
            segments=[
                harness.Segment(id="op", kind="opening", text="Rain falls."),
                harness.Segment(id="a1", kind="ai", text="A guard yawns."),
                harness.Segment(id="u2", kind="do", text="You duck behind a cart."),
            ],
        )
        with mock.patch(
            "harness.run_js_hook",
            side_effect=lambda **kw: {
                "ok": True,
                "text": kw["text"] + "\n[Tag: Stealth]",
                "stop": False,
                "state": {},
                "storyCards": kw["story_cards"],
                "quests": [],
                "logs": [],
            },
        ):
            ctx_plan = harness.build_context_plan(ctx_story, apply_context_scripts=True)
        msgs = ctx_plan["messages"]
        self.assertEqual([m["role"] for m in msgs], ["system", "user", "assistant", "user"])
        self.assertIn("Hero is tired.", msgs[0]["content"])
        self.assertNotIn("Hero is tired.", msgs[1]["content"])
        self.assertIn("[Tag: Stealth]", msgs[-1]["content"])

        scan_story = harness.Story(
            id="scan_cards",
            title="Scan Consistency",
            settings=harness.StorySettings(context_length=4096, max_tokens=200),
            story_cards=[
                harness.StoryCard(id="recent_kw", title="Small", keys="recent", entry="Small active note."),
                harness.StoryCard(id="old_kw", title="Huge Old Relic", keys="relic", entry=("Ancient gold artifact lore. " * 250)),
            ],
            segments=[
                harness.Segment(id="seg0", kind="story", text="You spotted the relic long ago."),
                *[harness.Segment(id=f"seg{i}", kind="story", text=f"Quiet room {i}.") for i in range(1, 6)],
                harness.Segment(id="seg_last", kind="story", text="A recent clue shines."),
            ],
        )
        scan_plan = harness.build_context_plan(scan_story, apply_context_scripts=False)
        self.assertIn("1 triggered Story Card(s) omitted due to context budget.", scan_plan["warnings"])
        card_sec = next(s for s in scan_plan["sections"] if s["key"] == "story_cards")
        self.assertIn("1/2 triggered", card_sec["label"])

        card_story = harness.Story(id="card_imp", title="Cards")
        imp_res = harness.import_story_cards_aidungeon(
            card_story,
            [
                {"title": "World Rule", "keys": "", "value": "Magic costs blood.", "isPinned": True},
                {"title": "Knight Class", "keys": "", "value": "Starts with iron sword.", "useForCharacterCreation": True},
                {"title": "Broken", "keys": "", "value": "Should be skipped."},
            ],
        )
        self.assertEqual(imp_res["imported"], 2)
        self.assertEqual(imp_res["skipped"], 1)
        exported = harness.export_story_cards_aidungeon(card_story)
        self.assertEqual(len(exported), 2)
        self.assertTrue(all("id" in c and c["id"] for c in exported))

        ws_story = harness.Story(
            id="ws_ctx",
            title="Whitespace & Sections",
            ai_instructions="Custom GM rules.",
            segments=[harness.Segment(id="ws1", kind="story", text="   \n\t  ")],
            script_state={"memory": {"frontMemory": "Stay dramatic."}},
        )
        ws_plan = harness.build_context_plan(ws_story, apply_context_scripts=False, guide_text="Reveal the traitor.", retry_instructions="Make it shorter.")
        self.assertNotIn("Custom GM rules.", ws_plan["messages"][-1]["content"])
        sec_keys = {s["key"] for s in ws_plan["sections"]}
        self.assertTrue({"front_memory", "guide_text", "retry_instructions"}.issubset(sec_keys))

        tiny_story = harness.Story(
            id="tiny_ctx",
            title="Budget Exhausted",
            ai_instructions="Custom GM rules.",
            authors_note="Important note " * 40,
            settings=harness.StorySettings(context_length=1024, max_tokens=900),
            script_state={"memory": {"frontMemory": "Front " * 30}},
        )
        tiny_plan = harness.build_context_plan(tiny_story, apply_context_scripts=False)
        self.assertIn("Custom GM rules.", tiny_plan["messages"][0]["content"])

        mem_stop_story = harness.Story(
            id="mem_stop",
            title="Mem Stop",
            settings=harness.StorySettings(memory_bank_enabled=True),
            memories=[harness.MemoryItem(id="m1", text="Found the silver key in the cellar.", uses=0)],
            segments=[harness.Segment(id="seg_m", kind="do", text="You inspect the cellar door.")],
            builtin_script={"enabled": True, "context": "stop = true; text;"},
        )
        harness.build_chat_messages(mem_stop_story, apply_context_scripts=False)
        self.assertEqual(mem_stop_story.memories[0].uses, 0)
        with mock.patch("harness.run_js_hook", return_value={"ok": True, "text": "x", "stop": True, "logs": []}):
            stop_plan = harness.build_context_plan(mem_stop_story, apply_context_scripts=True, bump_memory_uses=True)
        self.assertTrue(stop_plan["script_stop"])
        self.assertEqual(mem_stop_story.memories[0].uses, 0)
        with mock.patch("harness.run_js_hook", return_value={"ok": True, "text": "x", "stop": False, "logs": []}):
            go_plan = harness.build_context_plan(mem_stop_story, apply_context_scripts=True, bump_memory_uses=True)
        self.assertFalse(go_plan["script_stop"])
        self.assertEqual(mem_stop_story.memories[0].uses, 1)


def _start_http_server(handler_cls) -> tuple[ThreadingHTTPServer, int, threading.Thread]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    port = httpd.server_address[1]
    thread = threading.Thread(
        target=httpd.serve_forever,
        kwargs={"poll_interval": 0.01},
        daemon=True,
    )
    thread.start()
    return httpd, port, thread


_UNSET = object()


def _check_node_permission() -> bool:
    node_bin = shutil.which("node")
    if not node_bin:
        return False
    try:
        proc = subprocess.run(
            [node_bin, "--permission", "-e", "1"],
            capture_output=True,
            timeout=3,
        )
        return proc.returncode == 0
    except Exception:
        return False


_HAS_NODE_PERMISSION = _check_node_permission()


class MockLLMServer:
    """Reusable parameterized mock OpenAI-compatible / llama.cpp LLM server."""

    def __init__(
        self,
        *,
        models=_UNSET,
        props=_UNSET,
        slots=_UNSET,
        health_ok: bool = True,
        tokenize_fn=None,
        chat_responder=None,
        raw_sse_responder=None,
        split_crlf: bool = False,
        append_done: bool = True,
    ):
        self.models = [{"id": "mock-model"}] if models is _UNSET else models
        self.props = (
            {"default_generation_settings": {"n_ctx": 8192}}
            if props is _UNSET
            else props
        )
        self.slots = [{"n_ctx": 8192}] if slots is _UNSET else slots
        self.health_ok = health_ok
        self.tokenize_fn = tokenize_fn
        self.chat_responder = chat_responder
        self.raw_sse_responder = raw_sse_responder
        self.split_crlf = split_crlf
        self.append_done = append_done
        self.requests: list[tuple[str, str, dict[str, str], object]] = []
        self._lock = threading.Lock()
        self._chat_calls = 0

        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def _send_json(self, status: int, payload: object) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                headers = {k.lower(): v for k, v in self.headers.items()}
                with outer._lock:
                    outer.requests.append(("GET", path, headers, None))
                if path == "/health":
                    if outer.health_ok:
                        self._send_json(200, {"status": "ok"})
                    else:
                        self._send_json(503, {"status": "error"})
                elif path == "/v1/models" and outer.models is not None:
                    self._send_json(200, {"data": outer.models})
                elif path == "/props" and outer.props is not None:
                    self._send_json(200, outer.props)
                elif path == "/slots" and outer.slots is not None:
                    self._send_json(200, outer.slots)
                else:
                    self._send_json(404, {"error": "Not found"})

            def do_POST(self):
                path = self.path.split("?", 1)[0]
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length)
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                except Exception:
                    body = raw_body.decode("utf-8", errors="replace")
                headers = {k.lower(): v for k, v in self.headers.items()}
                with outer._lock:
                    outer.requests.append(("POST", path, headers, body))

                if path == "/tokenize":
                    if outer.tokenize_fn is not None:
                        tokens = outer.tokenize_fn(body)
                    else:
                        content = body.get("content", "") if isinstance(body, dict) else ""
                        tokens = list(range(len(str(content).split())))
                    self._send_json(200, {"tokens": tokens})
                    return

                if path != "/v1/chat/completions":
                    self._send_json(404, {"error": "Not found"})
                    return

                with outer._lock:
                    call_idx = outer._chat_calls
                    outer._chat_calls += 1

                if outer.raw_sse_responder is not None:
                    outer.raw_sse_responder(self, body, headers, call_idx)
                    return

                if outer.chat_responder is None:
                    self._send_json(200, {"choices": [{"message": {"content": "Mock reply."}}]})
                    return

                res = outer.chat_responder(body, headers, call_idx)
                if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], int):
                    self._send_json(res[0], res[1])
                    return
                if isinstance(res, dict):
                    self._send_json(200, res)
                    return

                sep = "\r\n\r\n" if outer.split_crlf else "\n\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                saw_done = False
                for item in res:
                    if callable(item):
                        item()
                        continue
                    if isinstance(item, str):
                        if "[DONE]" in item:
                            saw_done = True
                        payload_bytes = item.encode("utf-8")
                    else:
                        payload_bytes = f"data: {json.dumps(item)}{sep}".encode("utf-8")
                    try:
                        if outer.split_crlf:
                            for off in range(0, len(payload_bytes), 13):
                                self.wfile.write(payload_bytes[off : off + 13])
                                self.wfile.flush()
                        else:
                            self.wfile.write(payload_bytes)
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
                if outer.append_done and not saw_done:
                    try:
                        self.wfile.write(f"data: [DONE]{sep}".encode("utf-8"))
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass

        self.httpd, self.port, self.thread = _start_http_server(_Handler)
        self.url = f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)

    def __enter__(self) -> "MockLLMServer":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class _FakeStreamResp:
    status = 200

    def __init__(self, chunks):
        self._it = iter(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def readline(self, _limit=-1):
        return next(self._it, b"")


class _IsolatedStateMixin(unittest.TestCase):
    _TEST_LLM_SENTINEL = "http://127.0.0.1:1"

    @staticmethod
    def _reset_global_runtime_state() -> None:
        server._clear_llm_caches()
        with server._generation_jobs_lock:
            server._generation_jobs.clear()
        with server._story_locks_guard:
            server._story_locks.clear()
            server._maintenance_inflight.clear()
        with harness._ENTITY_LOCK_GUARD:
            harness._SCRIPT_LOCKS.clear()
            harness._SCENARIO_LOCKS.clear()

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.orig_data_dir = harness.DATA_DIR
        self.orig_db_path = harness.DB_PATH
        self.orig_scripts_dir = harness.SCRIPTS_DIR
        self.orig_logs_dir = server.LOGS_DIR
        self.orig_llm_env = {
            k: os.environ.get(k) for k in ("LLM_URL", "LLM_API_KEY", "LLM_MODEL")
        }
        self.orig_server_llm_url = server.LLM_URL
        self.orig_boot_llm_url = server._BOOT_LLM_URL

        os.environ["LLM_URL"] = self._TEST_LLM_SENTINEL
        os.environ.pop("LLM_API_KEY", None)
        os.environ.pop("LLM_MODEL", None)
        server.LLM_URL = self._TEST_LLM_SENTINEL
        server._BOOT_LLM_URL = self._TEST_LLM_SENTINEL

        harness.DATA_DIR = Path(self.tmp.name) / "data"
        harness.DB_PATH = harness.DATA_DIR / "ai_dungeon.db"
        harness.db.reset_init_cache(harness.DB_PATH)
        harness.SCRIPTS_DIR = harness.DATA_DIR / "scripts"
        server.LOGS_DIR = harness.DATA_DIR / "logs"
        self._reset_global_runtime_state()

    def tearDown(self):
        self._reset_global_runtime_state()
        server.LLM_URL = self.orig_server_llm_url
        server._BOOT_LLM_URL = self.orig_boot_llm_url
        for k, v in self.orig_llm_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        harness.db.reset_init_cache(harness.DB_PATH)
        harness.DATA_DIR = self.orig_data_dir
        harness.DB_PATH = self.orig_db_path
        harness.SCRIPTS_DIR = self.orig_scripts_dir
        server.LOGS_DIR = self.orig_logs_dir
        self.tmp.cleanup()


class TestServerAPI(_IsolatedStateMixin):
    def setUp(self):
        super().setUp()
        self.orig_auto_tag = server._auto_tag_imported_scenario
        server._auto_tag_imported_scenario = lambda sc: sc
        self.httpd, self.port, self.thread = _start_http_server(server.RPGRequestHandler)

    def tearDown(self):
        with server._generation_jobs_lock:
            active_jobs = list(server._generation_jobs.values())
        for job in active_jobs:
            job.cancel_event.set()
            with job.cond:
                job.cond.wait_for(lambda: job.done, timeout=2.0)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            with server._story_locks_guard:
                if not server._maintenance_inflight:
                    break
            time.sleep(0.01)
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)
        server._auto_tag_imported_scenario = self.orig_auto_tag
        super().tearDown()

    def _req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_scenario_selection_creation_and_fixed_opening(self):
        # Starter scenarios seeded, zero stories initially
        st, sc_list = self._req("GET", "/api/scenarios")
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(sc_list["scenarios"]), 2)

        st, stories_list = self._req("GET", "/api/stories")
        self.assertEqual(st, 200)
        self.assertEqual(stories_list["stories"], [])

        # Create a custom scenario with name + fixed opening
        st, created = self._req(
            "POST",
            "/api/scenarios",
            {"name": "Clockwork Spire", "opening": "Brass gears hum beneath your boots."},
        )
        self.assertEqual(st, 201)
        sc_id = created["scenario"]["id"]

        # Update scenario
        st, updated = self._req(
            "PATCH",
            f"/api/scenarios/{sc_id}",
            {"name": "Clockwork Spire II"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(updated["scenario"]["name"], "Clockwork Spire II")

        # Start story from scenario -> fixed opening is first segment
        st, story_res = self._req("POST", "/api/stories", {"scenario_id": sc_id})
        self.assertEqual(st, 201)
        story = story_res["story"]
        self.assertEqual(story["title"], "Clockwork Spire II")
        self.assertEqual(story["segments"][0]["kind"], "opening")
        self.assertEqual(story["segments"][0]["text"], "Brass gears hum beneath your boots.")

        # Undo stops when no undo snapshot exists (just started from scenario)
        st, undo_res = self._req("POST", f"/api/stories/{story['id']}/undo", {})
        self.assertEqual(st, 200)
        self.assertFalse(undo_res["undone"])
        self.assertEqual(len(undo_res["story"]["segments"]), 1)

        # Delete scenario
        st, del_res = self._req("DELETE", f"/api/scenarios/{sc_id}")
        self.assertEqual(st, 200)
        self.assertTrue(del_res["deleted"])

    def test_story_crud_and_3_modes(self):
        st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        self.assertEqual(st, 201)
        story_id = created["story"]["id"]

        for mode, raw, expected in [
            ("say", "hello", 'You say, "hello"'),
            ("do", "pick up a bucket", "You pick up a bucket."),
            ("story", "The lantern flickers.", "The lantern flickers."),
        ]:
            st, res = self._req(
                "POST",
                f"/api/stories/{story_id}/append",
                {"mode": mode, "text": raw},
            )
            self.assertEqual(st, 200)
            self.assertEqual(res["segment"]["text"], expected)
            self.assertEqual(res["segment"]["kind"], mode)

        st, undo_res = self._req("POST", f"/api/stories/{story_id}/undo", {})
        self.assertEqual(st, 200)
        self.assertTrue(undo_res["undone"])
        self.assertEqual(len(undo_res["story"]["segments"]), 3)

    def test_generate_sse_streaming_with_mock_llm(self):
        captured_payloads = []

        def responder(body, headers, call_idx):
            captured_payloads.append(body)
            return [
                {"choices": [{"delta": {"content": "The bucket "}}]},
                {"choices": [{"delta": {"content": "clatters loudly."}}]},
            ]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=responder) as mock_llm:
            server.LLM_URL = mock_llm.url
            try:
                _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                story_id = created["story"]["id"]

                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "kick the bucket"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    raw_sse = resp.read().decode("utf-8")

                self.assertEqual(
                    captured_payloads[0]["chat_template_kwargs"],
                    {"enable_thinking": False},
                )
                self.assertIn("event: user_segment", raw_sse)
                self.assertIn("You kick the bucket.", raw_sse)
                self.assertIn("event: token", raw_sse)
                self.assertIn("The bucket ", raw_sse)
                self.assertIn("event: done", raw_sse)

                _, updated = self._req("GET", f"/api/stories/{story_id}")
                kinds = [s["kind"] for s in updated["story"]["segments"]]
                self.assertEqual(kinds[-2:], ["do", "ai"])
                self.assertEqual(updated["story"]["segments"][-1]["text"], "The bucket clatters loudly.")
            finally:
                server.LLM_URL = orig_llm_url

    def test_story_cards_trigger_and_context_viewer(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]

        cards = [
            {
                "id": "c1",
                "title": "Wooden Bucket",
                "card_type": "Item",
                "keys": "bucket, pail",
                "entry": "A sturdy oak bucket bound with iron hoops.",
            },
            {
                "id": "c2",
                "title": "Silver Dragon",
                "card_type": "Character",
                "keys": "dragon, wyrm",
                "entry": "A slumbering silver dragon beneath the mountain.",
            },
        ]
        st, patched = self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {
                "story_cards": cards,
                "authors_note": "Keep prose tense and atmospheric.",
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(patched["story"]["story_cards"]), 2)

        # The Rusty Lantern opening mentions "bucket" -> c1 triggers, c2 does not
        # World Lore prefixes card title when entry does not already start with it (#83).
        st, ctx = self._req("GET", f"/api/stories/{story_id}/context")
        self.assertEqual(st, 200)
        triggered_titles = [c["title"] for c in ctx["triggered_cards"]]
        self.assertEqual(triggered_titles, ["Wooden Bucket"])
        self.assertGreater(ctx["total_tokens"], 0)
        self.assertIn("Wooden Bucket: A sturdy oak bucket bound with iron hoops.", ctx["messages"][-1]["content"])
        self.assertIn("Keep prose tense and atmospheric.", ctx["messages"][-1]["content"])

    def test_placeholders_multiple_choice_and_character_creator(self):
        # 1. Story scenario with case-sensitive placeholders and ${character.name}
        st, sc_res = self._req(
            "POST",
            "/api/scenarios",
            {
                "name": "Kingdom Gate",
                "scenario_type": "story",
                "opening": "You are ${character.name}, ${role} from ${Role}. Hail ${character.name}!",
                "plot_essentials": "${character.name} serves ${Role}.",
                "third_person": True,
                "story_cards": [
                    {
                        "id": "card1",
                        "title": "${character.name}'s Crest",
                        "card_type": "Item",
                        "keys": "${character.name}",
                        "entry": "${character.name} wears the crest of ${Role}.",
                    }
                ],
            },
        )
        self.assertEqual(st, 201)
        sc_id = sc_res["scenario"]["id"]

        st, play_res = self._req(
            "POST",
            "/api/stories",
            {
                "scenario_id": sc_id,
                "placeholder_answers": {
                    "character.name": "Peach",
                    "role": "a princess",
                    "Role": "Larion",
                },
            },
        )
        self.assertEqual(st, 201)
        story = play_res["story"]
        self.assertEqual(story["character_name"], "Peach")
        self.assertEqual(
            story["segments"][0]["text"],
            "You are Peach, a princess from Larion. Hail Peach!",
        )
        self.assertEqual(story["plot_essentials"], "Peach serves Larion.")
        self.assertEqual(story["story_cards"][0]["title"], "Peach's Crest")
        self.assertEqual(story["story_cards"][0]["entry"], "Peach wears the crest of Larion.")

        # 2. Multiple Choice scenario
        st, mc_res = self._req(
            "POST",
            "/api/scenarios",
            {
                "name": "Night Hunt",
                "scenario_type": "multiple_choice",
                "choices": [
                    {"id": "vamp", "label": "Vampire", "opening": "You awaken in a velvet coffin."},
                    {"id": "hunt", "label": "Hunter", "opening": "You check your silver bolts."},
                ],
            },
        )
        self.assertEqual(st, 201)
        st, mc_play = self._req(
            "POST",
            "/api/stories",
            {"scenario_id": mc_res["scenario"]["id"], "choice_id": "hunt"},
        )
        self.assertEqual(st, 201)
        self.assertEqual(mc_play["story"]["segments"][0]["text"], "You check your silver bolts.")

        # 3. Character Creator scenario (no fixed opening; selected cards populate Plot Essentials)
        st, cc_res = self._req(
            "POST",
            "/api/scenarios",
            {
                "name": "Faerun",
                "scenario_type": "character_creator",
                "story_cards": [
                    {"id": "orc", "title": "Orc", "card_type": "Character", "keys": "orc", "entry": "You are a towering Orc warrior."},
                    {"id": "elf", "title": "Elf", "card_type": "Character", "keys": "elf", "entry": "You are a sharp-eyed Elf."},
                ],
            },
        )
        self.assertEqual(st, 201)
        st, cc_play = self._req(
            "POST",
            "/api/stories",
            {"scenario_id": cc_res["scenario"]["id"], "selected_card_ids": ["orc"]},
        )
        self.assertEqual(st, 201)
        self.assertEqual(cc_play["story"]["segments"], [])
        self.assertIn("towering Orc warrior", cc_play["story"]["plot_essentials"])

    def test_scripting_hooks_state_and_reusable_scripts(self):
        # 1. Create a reusable script via API
        input_code = """
        const modifier = (text) => {
          if (text.includes('grab a sword')) {
            state.items = ['sword'];
            state.memory = { context: 'You have a sword.' };
            state.message = 'You got a sword!';
            addStoryCard('sword', 'A gleaming iron sword.', 'Item', 'Iron Sword');
            console.log('Added sword');
            return { text: text + '\\nYou also now have a sword!' };
          }
          if (text.includes(':status')) {
            state.message = 'Status OK';
            return { text: null, stop: true };
          }
          return { text };
        };
        modifier(text);
        """
        output_code = """
        const modifier = (text) => ({ text: text.replace(/ not /gi, ' ') });
        modifier(text);
        """
        st, sc_res = self._req(
            "POST",
            "/api/scripts",
            {
                "name": "Sword & Cleanse",
                "description": "Adds sword and removes 'not'.",
                "input": input_code,
                "output": output_code,
            },
        )
        self.assertEqual(st, 201)
        script_id = sc_res["script"]["id"]

        # 2. Test /api/scripts/test sandbox
        st, test_res = self._req(
            "POST",
            "/api/scripts/test",
            {"hook": "input", "code": input_code, "text": "You grab a sword."},
        )
        self.assertEqual(st, 200)
        self.assertTrue(test_res["ok"])
        self.assertIn("You also now have a sword!", test_res["text"])
        self.assertEqual(test_res["state"]["message"], "You got a sword!")
        self.assertEqual(len(test_res["storyCards"]), 1)

        # 3. Attach script to a Story and run input hook + stop + output hook
        _, story_res = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = story_res["story"]["id"]
        self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"attached_scripts": [{"script_id": script_id, "enabled": True}]},
        )

        # Input hook mutates text, state, story_cards, and logs
        st, app_res = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "do", "text": "grab a sword"},
        )
        self.assertEqual(st, 200)
        self.assertIn("You also now have a sword!", app_res["segment"]["text"])
        self.assertEqual(app_res["story"]["script_state"]["message"], "You got a sword!")
        self.assertEqual(app_res["story"]["story_cards"][0]["title"], "Iron Sword")

        # state.memory.context overrides Plot Essentials in Context Viewer
        st, ctx = self._req("GET", f"/api/stories/{story_id}/context")
        self.assertEqual(ctx["sections"][2]["text"], "You have a sword.")

        # Stop: true via :status does not add a segment or call LLM
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
            data=json.dumps({"mode": "do", "text": ":status"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw_sse = resp.read().decode("utf-8")
        self.assertNotIn("event: user_segment", raw_sse)
        self.assertIn("Status OK", raw_sse)

        # Mock LLM to verify output modifier runs on AI output
        orig_llm_url = server.LLM_URL
        with MockLLMServer(
            chat_responder=lambda body, headers, idx: [
                {"choices": [{"delta": {"content": "You are not afraid."}}]}
            ]
        ) as mock_llm:
            server.LLM_URL = mock_llm.url
            try:
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=5) as resp:
                    resp.read()
                _, final_story = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(final_story["story"]["segments"][-1]["text"], "You are afraid.")
            finally:
                server.LLM_URL = orig_llm_url

    def test_import_aidungeon_metadata_json(self):
        raw = {
            "exportedAt": "2026-01-01T00:00:00.000Z",
            "adventure": {
                "title": "Republic City Tales",
                "description": "An episodic elemental city adventure.",
                "memory": "Republic City blends four elemental traditions.",
                "authorsNote": "Tone: warm, lighthearted, energetic.",
                "thirdPerson": False,
                "tags": ["fantasy", "city"],
            },
            "state": {
                "storySummary": "You arrived in the city at dawn.",
                "instructions": {"scenario": "Write vivid character-driven scenes."},
                "storyCards": [
                    {
                        "id": "card_tenzin",
                        "title": "Tenzin",
                        "type": "character",
                        "keys": "Tenzin,master",
                        "value": "Master airbender and calm mentor.",
                        "isPinned": False,
                        "useForCharacterCreation": True,
                    }
                ],
            },
        }

        st, res = self._req("POST", "/api/scenarios/import", {"data": raw})
        self.assertEqual(st, 201)
        sc = res["scenario"]
        self.assertEqual(sc["name"], raw["adventure"]["title"])
        self.assertEqual(sc["description"], raw["adventure"]["description"])
        self.assertEqual(sc["plot_essentials"], raw["adventure"]["memory"])
        self.assertEqual(sc["authors_note"], raw["adventure"]["authorsNote"])
        self.assertEqual(sc["third_person"], raw["adventure"]["thirdPerson"])
        self.assertEqual(sc["story_summary"], raw["state"]["storySummary"])
        self.assertEqual(sc["ai_instructions"], raw["state"]["instructions"]["scenario"])
        self.assertEqual(len(sc["story_cards"]), len(raw["state"]["storyCards"]))

        for orig, imp in zip(raw["state"]["storyCards"], sc["story_cards"]):
            self.assertEqual(imp["id"], orig["id"])
            self.assertEqual(imp["title"], orig["title"])
            self.assertEqual(imp["card_type"], orig["type"])
            self.assertEqual(imp["keys"], orig["keys"])
            self.assertEqual(imp["entry"], orig["value"])
            self.assertEqual(imp["is_pinned"], orig["isPinned"])
            self.assertEqual(imp["use_for_character_creation"], orig["useForCharacterCreation"])

        # Play imported scenario and verify Story Card triggering works
        st, play_res = self._req("POST", "/api/stories", {"scenario_id": sc["id"]})
        self.assertEqual(st, 201)
        story_id = play_res["story"]["id"]
        self._req("POST", f"/api/stories/{story_id}/append", {"mode": "say", "text": "Hi Tenzin!"})
        _, ctx = self._req("GET", f"/api/stories/{story_id}/context")
        self.assertIn("Tenzin", [c["title"] for c in ctx["triggered_cards"]])

    def test_required_dynamic_budget_and_memory_bank(self):
        # Verify trim_incomplete_sentence
        self.assertEqual(
            harness.trim_incomplete_sentence("The door shuts. Wind howls down the"),
            "The door shuts.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence("Single unfinished clause without punctuation"),
            "Single unfinished clause without punctuation",
        )

        story = harness.Story(
            id="budget-test",
            title="Budget Test",
            ai_instructions="Write crisply in second person present tense.",
            plot_essentials="You carry a bronze compass.",
            authors_note="Gothic mystery tone.",
            story_summary="Earlier, you escaped the sunken library " + ("with ancient maps " * 300),
            memories=[
                harness.MemoryItem(id="m1", text="Captain Veyra warned you about the lighthouse fog horn."),
                harness.MemoryItem(id="m2", text="A bakery in Oakhaven sells saffron rolls on Tuesdays."),
            ],
            settings=harness.StorySettings(
                context_length=1024,
                memory_bank_enabled=True,
                auto_summarize=True,
            ),
            segments=[
                harness.Segment(id="s0", kind="story", text="Old scene " + ("filler words " * 120)),
                harness.Segment(id="s1", kind="story", text="Another old scene " + ("filler words " * 120)),
                harness.Segment(id="s2", kind="do", text="You listen for the lighthouse fog horn."),
            ],
        )

        plan = harness.build_context_plan(story, apply_context_scripts=False, bump_memory_uses=True)
        self.assertEqual(plan["context_limit"], 1024)
        sec = {s["key"]: s["text"] for s in plan["sections"]}
        # Required elements: Front Memory / Last Action, Author's Note, Plot Essentials, AI Instructions preserved;
        # huge Story Summary should be truncated if it exceeds remaining Required budget (70% = ~716 tokens).
        self.assertIn("lighthouse fog horn", sec["history"])
        self.assertEqual(sec["authors_note"], "Gothic mystery tone.")
        self.assertEqual(sec["plot_essentials"], "You carry a bronze compass.")
        self.assertLess(len(sec["story_summary"]), len(story.story_summary))
        self.assertTrue(sec["story_summary"].startswith("Earlier, you escaped the sunken library"))
        # Old filler segments should be trimmed while keeping the last action
        self.assertNotIn("Old scene filler", sec["history"])
        # Memory Bank TF-IDF should prefer lighthouse memory m1 over bakery m2 and bump m1 uses
        used_ids = [m["id"] for m in plan["used_memories"]]
        self.assertIn("m1", used_ids)
        self.assertEqual(story.memories[0].uses, 1)

    def test_undo_redo_and_erase_to_here(self):
        st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        self.assertEqual(st, 201)
        story_id = created["story"]["id"]
        s0_id = created["story"]["segments"][0]["id"]

        _, a1 = self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "step one"})
        _, a2 = self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "step two"})
        self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "step three"})
        s1_id = a1["segment"]["id"]
        s2_id = a2["segment"]["id"]

        # Undo then Redo
        st, undo_res = self._req("POST", f"/api/stories/{story_id}/undo", {})
        self.assertEqual(st, 200)
        self.assertTrue(undo_res["undone"])
        self.assertEqual(len(undo_res["story"]["segments"]), 3)

        st, redo_res = self._req("POST", f"/api/stories/{story_id}/redo", {})
        self.assertEqual(st, 200)
        self.assertTrue(redo_res["redone"])
        self.assertEqual(len(redo_res["story"]["segments"]), 4)

        # Erase to Here via dedicated endpoint on s2 keeps opening + s1 (erases s2 + s3)
        st, eth_res = self._req("POST", f"/api/stories/{story_id}/erase-to-here", {"seg_id": s2_id})
        self.assertEqual(st, 200)
        self.assertEqual(eth_res["erased"], 2)
        self.assertEqual([s["id"] for s in eth_res["story"]["segments"]], [s0_id, s1_id])

        # Undo restores erased segments
        st, undo_eth = self._req("POST", f"/api/stories/{story_id}/undo", {})
        self.assertEqual(st, 200)
        self.assertTrue(undo_eth["undone"])
        self.assertEqual(len(undo_eth["story"]["segments"]), 4)

        # Inline /eth command via segment PATCH also erases from s1 onward
        st, patch_eth = self._req(
            "PATCH",
            f"/api/stories/{story_id}/segments/{s1_id}",
            {"text": "/eth"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(patch_eth.get("erased_to_here"))
        self.assertEqual([s["id"] for s in patch_eth["story"]["segments"]], [s0_id])

    def test_rewind_to_cursor(self):
        st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        self.assertEqual(st, 201)
        story_id = created["story"]["id"]
        s0_id = created["story"]["segments"][0]["id"]

        _, a1 = self._req("POST", f"/api/stories/{story_id}/append", {"mode": "story", "text": "First half. Second half."})
        _, a2 = self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "later action"})
        s1_id = a1["segment"]["id"]

        # Mid-segment rewind truncates s1 and drops s2 in one atomic step
        st, rw_res = self._req(
            "POST",
            f"/api/stories/{story_id}/rewind-to-cursor",
            {"seg_id": s1_id, "text_before": "First half. "},
        )
        self.assertEqual(st, 200)
        self.assertEqual(rw_res["rewound"], 2)
        self.assertEqual([s["id"] for s in rw_res["story"]["segments"]], [s0_id, s1_id])
        self.assertEqual(rw_res["story"]["segments"][-1]["text"], "First half.")

        # No-op at end of last segment with unchanged text
        st, noop_res = self._req(
            "POST",
            f"/api/stories/{story_id}/rewind-to-cursor",
            {"seg_id": s1_id, "text_before": "First half."},
        )
        self.assertEqual(st, 200)
        self.assertEqual(noop_res["rewound"], 0)

        # Single undo restores full s1 text and s2
        st, undo_res = self._req("POST", f"/api/stories/{story_id}/undo", {})
        self.assertEqual(st, 200)
        self.assertEqual([s["id"] for s in undo_res["story"]["segments"]], [s0_id, s1_id, a2["segment"]["id"]])
        self.assertEqual(undo_res["story"]["segments"][1]["text"], "First half. Second half.")

        # Blank text_before erases s1 and following segments
        st, blank_res = self._req(
            "POST",
            f"/api/stories/{story_id}/rewind-to-cursor",
            {"seg_id": s1_id, "text_before": "   "},
        )
        self.assertEqual(st, 200)
        self.assertEqual(blank_res["rewound"], 2)
        self.assertEqual([s["id"] for s in blank_res["story"]["segments"]], [s0_id])

    def test_cards_import_export_and_adventure_zip(self):
        import io
        import zipfile

        st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        self.assertEqual(st, 201)
        story_id = created["story"]["id"]

        # Import Story Cards JSON array with duplicate + invalid item
        import_payload = {
            "cards": [
                {
                    "keys": "elara, sage",
                    "value": "Elara guards the lantern archive.",
                    "type": "character",
                    "title": "Elara",
                    "description": "Keeper of lanterns",
                    "isPinned": True,
                    "useForCharacterCreation": False,
                },
                {
                    "keys": "elara, sage",
                    "value": "Elara guards the lantern archive.",
                    "type": "character",
                    "title": "Elara Dup",
                },
                {
                    "keys": "broken",
                    "value": "",
                },
            ]
        }
        st, imp_res = self._req("POST", f"/api/stories/{story_id}/cards/import", import_payload)
        self.assertEqual(st, 200)
        self.assertEqual(imp_res["stats"], {"imported": 1, "duplicates": 1, "skipped": 1})

        # Export Story Cards JSON array
        st, exp_cards = self._req("GET", f"/api/stories/{story_id}/cards/export")
        self.assertEqual(st, 200)
        self.assertEqual(len(exp_cards["cards"]), 1)
        self.assertEqual(exp_cards["cards"][0]["title"], "Elara")
        self.assertTrue(exp_cards["cards"][0]["isPinned"])

        # Update details & download Adventure .zip
        st, patched = self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"title": "Lantern Archive", "description": "A rainy night.", "tags": ["mystery", "fantasy"]},
        )
        self.assertEqual(st, 200)
        self.assertEqual(patched["story"]["description"], "A rainy night.")

        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/stories/{story_id}/export", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            zip_bytes = resp.read()
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = set(zf.namelist())
            self.assertTrue({"story.txt", "adventure.json", "story_cards.json"}.issubset(names))
            adv = json.loads(zf.read("adventure.json").decode("utf-8"))
            self.assertEqual(adv["title"], "Lantern Archive")
            self.assertEqual(adv["tags"], ["mystery", "fantasy"])

    def test_memory_maintenance_mock_llm(self):
        prompts_seen = []

        def responder(body, headers, call_idx):
            self.assertFalse(body.get("stream", True))
            prompts_seen.append(body["messages"][-1]["content"])
            if call_idx < 2:
                reply = "The traveler unlocked the iron grate. A brass owl warned of rising tides."
            else:
                reply = "You unlocked the grate below the lighthouse as a brass owl warned of rising tides."
            return {"choices": [{"message": {"content": reply}}]}

        old_llm = server.LLM_URL
        with MockLLMServer(chat_responder=responder) as llm:
            server.LLM_URL = llm.url
            try:
                st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                self.assertEqual(st, 201)
                story_id = created["story"]["id"]
                # Toggle Memory Bank + Auto Summarization on and append 17 actions (18 total segs -> 2 Memory Bank chunks + Auto Summary)
                self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"memory_bank_enabled": True, "auto_summarize": True}},
                )
                for i in range(17):
                    self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": f"inspect rune {i}"})

                server._run_memory_maintenance(story_id)
                _, after = self._req("GET", f"/api/stories/{story_id}")
                story = after["story"]
                self.assertEqual(len(story["memories"]), 2)
                self.assertEqual(story["memories"][0]["start_idx"], 0)
                self.assertEqual(story["memories"][0]["end_idx"], 6)
                self.assertEqual(story["memories"][1]["start_idx"], 6)
                self.assertEqual(story["memories"][1]["end_idx"], 12)
                self.assertEqual(story["last_memory_bank_count"], 12)
                self.assertGreater(story["last_summarized_count"], 0)
                self.assertIn("brass owl", story["memories"][0]["text"])
                self.assertIn("brass owl", story["story_summary"])
                self.assertEqual(len(prompts_seen), 3)
            finally:
                server.LLM_URL = old_llm

    def test_import_url_and_character_creator_parity(self):
        # 1. Validation error when URL is empty
        with self.assertRaises(urllib.request.HTTPError) as cm:
            self._req("POST", "/api/scenarios/import-url", {"url": ""})
        self.assertEqual(cm.exception.code, 400)
        cm.exception.close()

        # 2. Mock Playwright URL fetch returning AI Dungeon characterCreator payload
        mock_payload = {
            "details": {
                "title": "Faerun Sample",
                "description": "High fantasy sandbox.",
                "type": "characterCreator",
                "thirdPerson": False,
            },
            "scenario": {
                "id": "sc123",
                "shortId": "demoCC12",
                "type": "characterCreator",
                "state": {
                    "prompt": "A land of wizards for ${character.name} (${character.gender}).",
                    "plotEssentials": "Keep magic wondrous.",
                    "authorsNote": "Epic fantasy tone.",
                    "instructions": {"scenario": "Follow character choices faithfully."},
                    "storySummary": "",
                },
                "inheritedStoryCards": [
                    {
                        "id": "c_inh",
                        "type": "location",
                        "keys": "Waterdeep",
                        "value": "A bustling port metropolis.",
                        "title": "Waterdeep",
                        "description": "City of Splendors",
                        "useForCharacterCreation": True,
                    }
                ],
                "storyCards": [
                    {
                        "id": "c_race",
                        "type": "race",
                        "keys": "Elf",
                        "value": "Graceful long-lived folk of the forests.",
                        "title": "Elf",
                        "description": "Forest-born elf",
                        "useForCharacterCreation": True,
                    },
                    {
                        "id": "c_del",
                        "type": "race",
                        "keys": "Deleted",
                        "value": "Should be ignored",
                        "title": "Deleted",
                        "deletedAt": "2026-01-01T00:00:00Z",
                        "useForCharacterCreation": True,
                    },
                ],
            },
        }
        orig_fetch = server.fetch_aidungeon_url_payload
        server.fetch_aidungeon_url_payload = lambda url: mock_payload
        try:
            st, imp = self._req(
                "POST",
                "/api/scenarios/import-url",
                {"url": "https://play.aidungeon.com/scenario/demoCC12/faerun-sample"},
            )
            self.assertEqual(st, 201)
            sc = imp["scenario"]
            self.assertEqual(sc["scenario_type"], "character_creator")
            self.assertEqual(sc["name"], "Faerun Sample")
            self.assertEqual(len(sc["story_cards"]), 2)  # deletedAt filtered out
            self.assertEqual(sc["story_cards"][0]["description"], "City of Splendors")

            # Custom character creation preserves premise + selected cards + pins chosen cards
            st, custom_story_res = self._req(
                "POST",
                "/api/stories",
                {
                    "scenario_id": sc["id"],
                    "placeholder_answers": {"character.name": "Lyra", "character.gender": "Female"},
                    "selected_card_ids": ["c_race"],
                },
            )
            self.assertEqual(st, 201)
            cs = custom_story_res["story"]
            self.assertEqual(cs["segments"], [])
            self.assertIn("wizards for Lyra (Female)", cs["world_description"])
            self.assertIn("CHARACTER INFORMATION", cs["plot_essentials"])
            self.assertIn("Name: Lyra", cs["plot_essentials"])
            self.assertIn("Gender: Female", cs["plot_essentials"])
            self.assertIn("Race: Elf", cs["plot_essentials"])
            self.assertIn("You are Lyra, [Female, Elf]", cs["plot_essentials"])
            pinned_ids = [c["id"] for c in cs["story_cards"] if c["is_pinned"]]
            self.assertEqual(pinned_ids, ["c_race"])

            # Empty segments on Character Creator builds an opening generation prompt
            plan = harness.build_context_plan(harness.load_story(cs["id"]))
            self.assertIn("opening scene", plan["messages"][-1]["content"].lower())
            self.assertIn("World Description", plan["messages"][0]["content"])

            # Quickstart selects random name, gender, and one card per category
            st, qs_res = self._req(
                "POST",
                "/api/stories",
                {"scenario_id": sc["id"], "quickstart": True},
            )
            self.assertEqual(st, 201)
            qs = qs_res["story"]
            self.assertEqual(len([c for c in qs["story_cards"] if c["is_pinned"]]), 2)
            self.assertIn("CHARACTER INFORMATION", qs["plot_essentials"])
            self.assertIn("wizards for ", qs["world_description"])
            self.assertNotIn("${character.name}", qs["world_description"])
            self.assertNotIn("${character.gender}", qs["world_description"])
        finally:
            server.fetch_aidungeon_url_payload = orig_fetch

        # 3. Multiple-choice scenario options imported as multiple_choice
        mc_sc = harness.import_aidungeon_json(
            {
                "details": {"title": "Crossroads", "type": "multiple_choice"},
                "scenario": {
                    "options": [
                        {"shortId": "opt1", "title": "Rogue Path", "prompt": "Shadows cling to your cloak."},
                        {"shortId": "opt2", "title": "Mage Path", "prompt": "Arcane sparks dance at your fingertips."},
                    ]
                },
            }
        )
        self.assertEqual(mc_sc.scenario_type, "multiple_choice")
        self.assertEqual(len(mc_sc.choices), 2)
        self.assertEqual(mc_sc.choices[0]["label"], "Rogue Path")
        self.assertEqual(mc_sc.choices[1]["opening"], "Arcane sparks dance at your fingertips.")

    def test_guide_mode_and_retry_with_changes_sse(self):
        seen_payloads = []

        def responder(body, headers, call_idx):
            seen_payloads.append(body)
            reply = "A raven drops a silver key." if call_idx == 0 else "A golden owl drops a brass key."
            return [
                {"choices": [{"delta": {"content": reply}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]

        old_llm = server.LLM_URL
        with MockLLMServer(chat_responder=responder) as llm:
            server.LLM_URL = llm.url
            try:
                st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                self.assertEqual(st, 201)
                story_id = created["story"]["id"]
                init_count = len(created["story"]["segments"])

                # Guide mode triggers AI response with guidance without adding a visible user prose segment
                req1 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "guide", "text": "Introduce a mysterious raven"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req1, timeout=5) as resp:
                    resp.read()

                _, after_guide = self._req("GET", f"/api/stories/{story_id}")
                s1 = after_guide["story"]
                self.assertEqual(len(s1["segments"]), init_count + 1)
                self.assertEqual(s1["segments"][-1]["kind"], "ai")
                self.assertIn("Player Guidance", seen_payloads[0]["messages"][-1]["content"])
                self.assertEqual(s1["last_generation_context"]["guide_text"], "Introduce a mysterious raven")

                # Retry with changes pops old AI segment and passes revision note + previous draft
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"retry": True, "retry_instructions": "Make it a golden owl instead"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=5) as resp:
                    resp.read()

                _, after_retry = self._req("GET", f"/api/stories/{story_id}")
                s2 = after_retry["story"]
                self.assertEqual(len(s2["segments"]), init_count + 1)
                self.assertIn("golden owl", s2["segments"][-1]["text"])
                last_msg = seen_payloads[1]["messages"][-1]["content"]
                self.assertIn("Make it a golden owl instead", last_msg)
                self.assertIn("A raven drops a silver key.", last_msg)

                # Retry Stack stores both variants and cycles cleanly
                self.assertEqual(len(s2["segments"][-1]["variants"]), 2)
                self.assertEqual(s2["segments"][-1]["variant_idx"], 1)
                st, cyc = self._req("POST", f"/api/stories/{story_id}/retry-cycle", {"direction": -1})
                self.assertEqual(st, 200)
                self.assertTrue(cyc["changed"])
                self.assertEqual(cyc["story"]["segments"][-1]["text"], "A raven drops a silver key.")
                self.assertEqual(cyc["story"]["segments"][-1]["variant_idx"], 0)

                # Erase pops last action and is undoable
                st, er = self._req("POST", f"/api/stories/{story_id}/erase", {})
                self.assertEqual(st, 200)
                self.assertTrue(er["erased"])
                self.assertEqual(len(er["story"]["segments"]), init_count)
                st, un = self._req("POST", f"/api/stories/{story_id}/undo", {})
                self.assertEqual(st, 200)
                self.assertTrue(un["undone"])
                self.assertEqual(len(un["story"]["segments"]), init_count + 1)

                # GET /api/scripts works cleanly (no NameError regression)
                st, scripts_list = self._req("GET", "/api/scripts")
                self.assertEqual(st, 200)
                self.assertIsInstance(scripts_list["scripts"], list)

                # Presence/frequency penalty forwarding
                self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"presence_penalty": 0.4, "frequency_penalty": 0.25}},
                )
                req3 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req3, timeout=5) as resp:
                    resp.read()
                self.assertAlmostEqual(seen_payloads[-1]["presence_penalty"], 0.4)
                self.assertAlmostEqual(seen_payloads[-1]["frequency_penalty"], 0.25)
            finally:
                server.LLM_URL = old_llm

    def test_generate_story_card_entry_mock_llm(self):
        old_llm = server.LLM_URL
        with MockLLMServer(
            chat_responder=lambda body, headers, idx: {
                "choices": [{"message": {"content": "Captain Veyra commands the Silver Gale."}}]
            }
        ) as llm:
            server.LLM_URL = llm.url
            try:
                st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                self.assertEqual(st, 201)
                story_id = created["story"]["id"]
                st, res = self._req(
                    "POST",
                    f"/api/stories/{story_id}/cards/generate",
                    {"title": "Captain Veyra", "card_type": "Character", "wrap": "[]"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(res["entry"], "[Captain Veyra commands the Silver Gale.]")
                post_reqs = [r for r in llm.requests if r[0] == "POST"]
                self.assertEqual(len(post_reqs), 1)
                self.assertEqual(post_reqs[0][1], "/v1/chat/completions")
                self.assertFalse(post_reqs[0][3].get("stream", True))
                self.assertIn("Captain Veyra", json.dumps(post_reqs[0][3]["messages"]))
            finally:
                server.LLM_URL = old_llm

    def test_nested_multiple_choice_inheritance_and_dedup(self):
        # Root -> Branch (era, cards, plot_essentials) -> Leaf (mage class, inherits cards, overrides opening)
        st, created_sc = self._req(
            "POST",
            "/api/scenarios",
            {
                "name": "Grand Chronicles",
                "scenario_type": "multiple_choice",
                "plot_essentials": "World rule: Mana shapes all.",
                "ai_instructions": "Root instructions.",
                "story_cards": [
                    {"id": "c_root", "title": "Root Lore", "card_type": "Concept", "keys": "mana", "entry": "Mana flows everywhere."}
                ],
                "choices": [
                    {
                        "id": "era_ash",
                        "label": "Ashen Age",
                        "plot_essentials": "Era: The sky is always ember-lit.",
                        "authors_note": "Gritty dark fantasy.",
                        "story_cards": [
                            {"id": "c_ash", "title": "Ash Ward", "card_type": "Location", "keys": "ash", "entry": "Cursed citadel."}
                        ],
                        "choices": [
                            {
                                "id": "cls_mage",
                                "label": "Pyromancer",
                                "opening": "You kindle a flame as ${character.name} in ${city}.",
                                "plot_essentials": "World rule: Mana shapes all.",
                                "choices": [
                                    {
                                        "id": "origin_noble",
                                        "label": "Exiled Noble Pyromancer",
                                        "description": "Start as an exiled court mage.",
                                        "story_cards": [
                                            {"id": "c_leaf", "title": "Pyro Crest", "card_type": "Item", "keys": "crest", "entry": "Signet of the ember court."}
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
        )
        self.assertEqual(st, 201)
        sc = created_sc["scenario"]
        sc_id = sc["id"]

        # Create story selecting leaf via choice_path
        st, story_res = self._req(
            "POST",
            "/api/stories",
            {
                "scenario_id": sc_id,
                "choice_path": ["era_ash", "cls_mage", "origin_noble"],
                "placeholder_answers": {"character.name": "Ignis", "city": "Valen"},
            },
        )
        self.assertEqual(st, 201)
        story = story_res["story"]
        # Leaf label inherited as story title, opening inherited from parent cls_mage
        self.assertEqual(story["title"], "Exiled Noble Pyromancer")
        self.assertEqual(story["segments"][0]["text"], "You kindle a flame as Ignis in Valen.")
        # Inherited branch story cards + authors_note + deduplicated plot_essentials
        self.assertEqual(story["authors_note"], "Gritty dark fantasy.")
        self.assertEqual(story["ai_instructions"], "Root instructions.")
        self.assertEqual(
            [c["title"] for c in story["story_cards"]],
            ["Root Lore", "Ash Ward", "Pyro Crest"],
        )
        self.assertEqual(story["plot_essentials"].count("World rule: Mana shapes all."), 1)
        self.assertIn("Era: The sky is always ember-lit.", story["plot_essentials"])

        # Direct leaf lookup by choice_id alone works too
        st, by_leaf = self._req(
            "POST",
            "/api/stories",
            {
                "scenario_id": sc_id,
                "choice_id": "origin_noble",
                "placeholder_answers": {"character.name": "Lyra", "city": "Sol"},
            },
        )
        self.assertEqual(st, 201)
        self.assertEqual(by_leaf["story"]["title"], "Exiled Noble Pyromancer")
        self.assertEqual(by_leaf["story"]["segments"][0]["text"], "You kindle a flame as Lyra in Sol.")

    def test_action_markers_warnings_and_remove_repeated_sentences(self):
        # 1. Verify remove_repeated_leading_sentences strips duplicated opening sentences
        cleaned, removed = harness.remove_repeated_leading_sentences(
            "You step into the tavern. A bard tunes her lute by the fire.",
            ["The rain pours outside. You step into the tavern."],
        )
        self.assertEqual(cleaned, "A bard tunes her lute by the fire.")
        self.assertEqual(removed, ["You step into the tavern."])

        # 2. Verify Do/Say get `>` prefix and tight context produces warnings + reserved_response_tokens
        st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        self.assertEqual(st, 201)
        story_id = created["story"]["id"]
        self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "inspect the bar"})
        self._req("POST", f"/api/stories/{story_id}/append", {"mode": "say", "text": "Any news tonight?"})

        story = harness.load_story(story_id)
        plan = harness.build_context_plan(story)
        history_sec = next(s for s in plan["sections"] if s["key"] == "history")
        self.assertIn("> You inspect the bar.", history_sec["text"])
        self.assertIn('> You say, "Any news tonight?"', history_sec["text"])
        self.assertIn("> You inspect the bar.", plan["messages"][-1]["content"])
        self.assertGreater(plan["reserved_response_tokens"], 0)

        # Trigger context warning at minimum valid context_length (1024) with large pinned cards
        story.settings.context_length = 1024
        story.settings.max_tokens = 120
        for i in range(8):
            story.story_cards.append(
                harness.StoryCard(
                    id=f"sc_w_{i}",
                    title=f"Lore {i}",
                    keys="bar",
                    entry=" ".join([f"detail{i}"] * 120),
                    is_pinned=True,
                )
            )
        harness.save_story(story)
        st, report = self._req("GET", f"/api/stories/{story_id}/context")
        self.assertEqual(st, 200)
        self.assertTrue(len(report.get("warnings") or []) > 0)
        self.assertGreater(report.get("reserved_response_tokens", 0), 0)

        # 3. Verify SSE generation records removed_context when model repeats previous sentence
        old_llm = server.LLM_URL
        with MockLLMServer(
            chat_responder=lambda body, headers, idx: [
                {"choices": [{"delta": {"content": '> You say, "Any news tonight?" The barkeep leans closer.'}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]
        ) as llm:
            server.LLM_URL = llm.url
            try:
                story.settings.context_length = 98304
                harness.save_story(story)
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    resp.read()
                _, after = self._req("GET", f"/api/stories/{story_id}")
                lgc = after["story"]["last_generation_context"]
                self.assertEqual(after["story"]["segments"][-1]["text"], "The barkeep leans closer.")
                self.assertIn('> You say, "Any news tonight?"', lgc["removed_context"])
                self.assertIn("warnings", lgc)
                self.assertIn("reserved_response_tokens", lgc)
            finally:
                server.LLM_URL = old_llm

    def test_global_ai_settings_persistence(self):
        # Default settings can be inspected and updated globally
        st, got = self._req("GET", "/api/settings")
        self.assertEqual(st, 200)
        self.assertAlmostEqual(got["settings"]["temperature"], 0.85)

        st, patched = self._req(
            "PATCH",
            "/api/settings",
            {"settings": {"temperature": 0.0, "max_tokens": 512, "memory_bank_enabled": True}},
        )
        self.assertEqual(st, 200)
        self.assertAlmostEqual(patched["settings"]["temperature"], 0.0)
        self.assertEqual(patched["settings"]["max_tokens"], 512)
        self.assertTrue(patched["settings"]["memory_bank_enabled"])

        # Newly created stories inherit persisted global AI settings
        st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        self.assertEqual(st, 201)
        story = created["story"]
        self.assertAlmostEqual(story["settings"]["temperature"], 0.0)
        self.assertEqual(story["settings"]["max_tokens"], 512)
        self.assertTrue(story["settings"]["memory_bank_enabled"])

        # PATCH /api/stories/<id> with save_as_default updates future stories too
        st, _ = self._req(
            "PATCH",
            f"/api/stories/{story['id']}",
            {"settings": {"temperature": 0.65, "context_length": 16384}, "save_as_default": True},
        )
        self.assertEqual(st, 200)
        st, created2 = self._req("POST", "/api/stories", {"scenario_id": "station"})
        self.assertEqual(st, 201)
        self.assertAlmostEqual(created2["story"]["settings"]["temperature"], 0.65)
        self.assertEqual(created2["story"]["settings"]["context_length"], 16384)

    def test_endpoint_switching_and_auth_header(self):
        with MockLLMServer(
            models=[{"id": "solo-model-v1"}],
            props=None,
            slots=None,
            chat_responder=lambda body, headers, idx: [
                {"choices": [{"delta": {"content": "The cloud model replies."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ],
        ) as llm:
            base_v1 = f"{llm.url}/v1"

            # Verify /api/llm/models queries /v1/models cleanly without double /v1/v1
            st, mres = self._req(
                "POST",
                "/api/llm/models",
                {"llm_url": base_v1, "api_key": "sk-test-secret-9999"},
            )
            self.assertEqual(st, 200)
            self.assertEqual(mres["models"], ["solo-model-v1"])
            seen_paths = [p for _, p, _, _ in llm.requests]
            seen_auth = [h.get("authorization") for _, _, h, _ in llm.requests]
            self.assertIn("/v1/models", seen_paths)
            self.assertIn("Bearer sk-test-secret-9999", seen_auth)

            # Persist endpoint config with masked API key on GET
            st, cres = self._req(
                "POST",
                "/api/llm/config",
                {"llm_url": base_v1, "api_key": "sk-test-secret-9999", "model": ""},
            )
            self.assertEqual(st, 200)
            self.assertTrue(cres["config"]["has_api_key"])
            self.assertNotIn("sk-test-secret-9999", json.dumps(cres))
            self.assertEqual(cres["status"]["state"], "ready")
            self.assertEqual(cres["status"]["model"], "solo-model-v1")

            st, gcfg = self._req("GET", "/api/llm/config")
            self.assertEqual(st, 200)
            self.assertEqual(gcfg["config"]["llm_url"], base_v1)
            self.assertTrue(gcfg["config"]["has_api_key"])

            # Verify generation uses configured URL, Bearer token, and discovered model
            st, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
            self.assertEqual(st, 201)
            story_id = created["story"]["id"]
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                data=json.dumps({}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                resp.read()
            seen_paths = [p for _, p, _, _ in llm.requests]
            seen_auth = [h.get("authorization") for _, _, h, _ in llm.requests]
            seen_payloads = [b for m, p, _, b in llm.requests if m == "POST" and p == "/v1/chat/completions"]
            self.assertIn("/v1/chat/completions", seen_paths)
            self.assertEqual(seen_payloads[-1]["model"], "solo-model-v1")
            self.assertEqual(seen_auth[-1], "Bearer sk-test-secret-9999")
            # /v1 OpenAI-compat URL should not send llama-cpp-only top_k / chat_template_kwargs
            self.assertNotIn("top_k", seen_payloads[-1])
            self.assertNotIn("chat_template_kwargs", seen_payloads[-1])

    def test_inline_continue_anchor_overlap_and_merge(self):
        # 1. Suffix-prefix word overlap & echoed trailing quote stripping
        prev_block = 'Rain hits the glass. Elena leans close and whispers, "Do not trust the captain tonight."'
        cleaned_word, removed_word = harness.remove_repeated_leading_sentences(
            'Do not trust the captain tonight. She slips a brass key into your palm.',
            [prev_block],
        )
        self.assertEqual(cleaned_word, "She slips a brass key into your palm.")
        self.assertTrue(len(removed_word) >= 1)

        cleaned_quote, removed_quote = harness.remove_repeated_leading_sentences(
            'She whispers, "Do not trust the captain tonight." Footsteps echo outside.',
            [prev_block],
        )
        self.assertEqual(cleaned_quote, "Footsteps echo outside.")
        self.assertTrue(len(removed_quote) >= 1)

        # Incomplete ellipsis / unclosed quote overlap & inline join (e.g. `"You are...` -> `"You are... quite incorrigible,"`)
        ellipsis_prev = 'She puffs her cheeks out.\n\n"You are...'
        ellipsis_cont = '"You are... quite incorrigible," she repeats, her voice low.'
        cleaned_ellipsis, removed_ellipsis = harness.remove_repeated_leading_sentences(
            ellipsis_cont,
            [ellipsis_prev],
        )
        self.assertEqual(cleaned_ellipsis, 'quite incorrigible," she repeats, her voice low.')
        self.assertTrue(len(removed_ellipsis) >= 1)
        self.assertEqual(
            harness.join_ai_continuation(ellipsis_prev, cleaned_ellipsis),
            'She puffs her cheeks out.\n\n"You are... quite incorrigible," she repeats, her voice low.',
        )

        # 2. join_ai_continuation handles mid-sentence vs paragraph break cleanly
        self.assertEqual(
            harness.join_ai_continuation("Elena reaches for", "the iron latch."),
            "Elena reaches for the iron latch.",
        )
        self.assertEqual(
            harness.join_ai_continuation('She glances back. "Ready?"', "You nod once."),
            'She glances back. "Ready?"\n\nYou nod once.',
        )

        # 3. Context placement: Author's Note sits before the latest turn/continuation anchor
        story = harness.Story(
            id="cont1",
            title="Continue Anchor",
            authors_note="Keep dialogue taut.",
            segments=[
                harness.Segment(id="1", kind="opening", text="The harbor fog thickens."),
                harness.Segment(id="2", kind="ai", text='Elena whispers, "Check the crate."'),
            ],
        )
        msgs = harness.build_chat_messages(story)
        last_user = msgs[-1]["content"]
        self.assertLess(last_user.index("Keep dialogue taut."), last_user.index('Elena whispers, "Check the crate."'))

        # 4. SSE Continue after AI merges inline into the existing AI segment and supports Undo
        def continue_responder(body, headers, call_idx):
            if call_idx == 0:
                reply = 'The innkeeper slides a mug across the oak bar and mutters, "Stay off the docks after midnight."'
                return [
                    {"choices": [{"delta": {"content": reply}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            return [
                {"choices": [{"delta": {"content": 'He mutters, "Stay off the docks after midnight." '}}]},
                {"choices": [{"delta": {"content": "A sudden cold gust of wind slams the heavy wooden shutters open against the stone wall, scattering parchment across the floor."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=continue_responder) as llm:
            server.LLM_URL = llm.url
            try:
                _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                story_id = created["story"]["id"]
                init_count = len(created["story"]["segments"])

                # First turn
                req1 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "sit at the bar"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req1, timeout=5) as resp:
                    resp.read()

                _, s_after_1 = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(len(s_after_1["story"]["segments"]), init_count + 2)
                first_ai_id = s_after_1["story"]["segments"][-1]["id"]

                # Continue adds a separate undoable/erasable AI segment with echoed dialogue stripped
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=5) as resp:
                    cont_sse = resp.read().decode("utf-8")
                self.assertIn("event: token", cont_sse)
                self.assertIn("event: done", cont_sse)

                _, s_after_2 = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(len(s_after_2["story"]["segments"]), init_count + 3)
                self.assertEqual(s_after_2["story"]["segments"][-2]["id"], first_ai_id)
                self.assertEqual(
                    s_after_2["story"]["segments"][-2]["text"],
                    'The innkeeper slides a mug across the oak bar and mutters, "Stay off the docks after midnight."',
                )
                self.assertEqual(
                    s_after_2["story"]["segments"][-1]["text"],
                    "A sudden cold gust of wind slams the heavy wooden shutters open against the stone wall, scattering parchment across the floor.",
                )

                # Erase removes ONLY the continuation segment, keeping the earlier AI segment intact
                st, er_res = self._req("POST", f"/api/stories/{story_id}/erase", {})
                self.assertEqual(st, 200)
                self.assertTrue(er_res["erased"])
                self.assertEqual(len(er_res["story"]["segments"]), init_count + 2)
                self.assertEqual(er_res["story"]["segments"][-1]["id"], first_ai_id)
                self.assertEqual(
                    er_res["story"]["segments"][-1]["text"],
                    'The innkeeper slides a mug across the oak bar and mutters, "Stay off the docks after midnight."',
                )

                # Undo restores the erased continuation segment
                st, undo_res = self._req("POST", f"/api/stories/{story_id}/undo", {})
                self.assertEqual(st, 200)
                self.assertTrue(undo_res["undone"])
                self.assertEqual(len(undo_res["story"]["segments"]), init_count + 3)
                self.assertEqual(
                    undo_res["story"]["segments"][-1]["text"],
                    "A sudden cold gust of wind slams the heavy wooden shutters open against the stone wall, scattering parchment across the floor.",
                )
            finally:
                server.LLM_URL = orig_llm_url

    def test_aidungeon_script_compat_autocards_innerself(self):
        # Simulate LewdLeah Auto-Cards / Inner-Self idioms:
        # 1) Calling library helper before modifier(text), reading global `stop`, returning [text, stop]
        # 2) Reading/mutating storyCards[i].value, .description, addStoryCard(..., description), updateStoryCard(..., description)
        # 3) Accessing state.memory without pre-initialization and reading info.maxChars / history[].type
        lib_code = """
        function AutoCompat(hook, t, s) {
          if (hook === 'input') {
            state.seenInfo = {
              hasMaxChars: typeof info.maxChars === 'number' && info.maxChars > 0,
              hasMemLen: typeof info.memoryLength === 'number',
              histStartType: history.length > 0 ? history[0].type : null,
            };
            // Verify state.memory exists by default without crashing
            const prevMem = state.memory.context || '';
            state.memory.context = prevMem ? prevMem : 'Active camp';
            // Create card with description (5th arg) and mutate via .value
            if (!storyCards.some((c) => c.title === 'Nera')) {
              const idx = addStoryCard('nera', 'Old bio', 'Character', 'Nera', 'Config notes v1');
              storyCards[idx].value = 'Updated Nera bio via .value';
              updateStoryCard(idx, 'nera,mage', storyCards[idx].value, 'Character', 'Nera', 'Config notes v2');
            }
            return t;
          }
          if (hook === 'context') {
            state.seenContextInfo = {
              hasMaxChars: typeof info.maxChars === 'number' && info.maxChars > 0,
              hasMemLen: typeof info.memoryLength === 'number',
            };
            const lastSeg = history.length > 0 ? history[history.length - 1].text : '';
            if (lastSeg.includes('HALT_CONTEXT')) {
              state.message = 'Paused by context script';
              return [t, true];
            }
            if (lastSeg.includes('HIJACK_CARD')) {
              return ['<CARD_GEN_PROMPT>Create a card for Aldric</CARD_GEN_PROMPT>', false];
            }
            return [t + '\\n[InnerThoughts: watchful]', s];
          }
          if (hook === 'output') {
            state.seenOutputInfo = {
              hasMaxChars: typeof info.maxChars === 'number' && info.maxChars > 0,
              hasMemLen: typeof info.memoryLength === 'number',
            };
            if (t.includes('CARD_JSON:')) {
              addStoryCard({ keys: 'aldric', value: 'Aldric is a stern blacksmith.', type: 'Character', title: 'Aldric', description: 'Auto-generated' });
              state.message = 'Auto-Cards created Aldric!';
              return '';
            }
            return t;
          }
          return t;
        }
        """
        input_code = """
        const modifier = (text) => {
          text = AutoCompat('input', text);
          return { text };
        };
        modifier(text);
        """
        context_code = """
        const modifier = (text) => {
          [text, stop] = AutoCompat('context', text, stop);
          return { text, stop };
        };
        modifier(text);
        """
        output_code = """
        const modifier = (text) => {
          text = AutoCompat('output', text);
          return { text };
        };
        modifier(text);
        """

        _, story_res = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = story_res["story"]["id"]
        self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {
                "builtin_script": {
                    "enabled": True,
                    "library": lib_code,
                    "input": input_code,
                    "context": context_code,
                    "output": output_code,
                }
            },
        )

        # Verify context script stop: true prevents LLM call cleanly while persisting user segment
        captured_bodies = []

        def compat_responder(body, headers, call_idx):
            captured_bodies.append(body)
            last_msg = body["messages"][-1]["content"]
            reply = (
                "CARD_JSON: Aldric the blacksmith"
                if "<CARD_GEN_PROMPT>" in last_msg
                else "She nods slowly."
            )
            return [{"choices": [{"delta": {"content": reply}, "finish_reason": "stop"}]}]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=compat_responder) as mock_llm:
            server.LLM_URL = mock_llm.url
            try:
                # Turn 1: HALT_CONTEXT -> context returns stop: true -> no LLM request fired
                req1 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "story", "text": "HALT_CONTEXT check"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req1, timeout=5) as resp:
                    sse1 = resp.read().decode("utf-8")
                self.assertIn("Paused by context script", sse1)
                self.assertEqual(len(captured_bodies), 0)

                _, st1 = self._req("GET", f"/api/stories/{story_id}")
                s1 = st1["story"]
                self.assertFalse(s1["script_state"]["seenInfo"]["hasMaxChars"])
                self.assertFalse(s1["script_state"]["seenInfo"]["hasMemLen"])
                self.assertTrue(s1["script_state"]["seenContextInfo"]["hasMaxChars"])
                self.assertTrue(s1["script_state"]["seenContextInfo"]["hasMemLen"])
                self.assertEqual(s1["script_state"]["seenInfo"]["histStartType"], "start")
                self.assertEqual(s1["story_cards"][0]["entry"], "Updated Nera bio via .value")
                self.assertEqual(s1["story_cards"][0]["description"], "Config notes v2")

                # Turn 2: HIJACK_CARD -> wholesale prompt replacement omits RPG system prompt,
                # output script turns response into Aldric Story Card and suppresses AI segment
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "story", "text": "HIJACK_CARD trigger"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=5) as resp:
                    resp.read()
                self.assertEqual(len(captured_bodies), 1)
                self.assertEqual(len(captured_bodies[0]["messages"]), 1)
                self.assertEqual(
                    captured_bodies[0]["messages"][0]["content"],
                    "<CARD_GEN_PROMPT>Create a card for Aldric</CARD_GEN_PROMPT>",
                )

                _, st2 = self._req("GET", f"/api/stories/{story_id}")
                s2 = st2["story"]
                self.assertFalse(s2["script_state"]["seenOutputInfo"]["hasMaxChars"])
                self.assertFalse(s2["script_state"]["seenOutputInfo"]["hasMemLen"])
                self.assertEqual(s2["script_state"]["message"], "Auto-Cards created Aldric!")
                self.assertEqual(len(s2["story_cards"]), 2)
                self.assertEqual(s2["story_cards"][1]["entry"], "Aldric is a stern blacksmith.")
                self.assertEqual(s2["story_cards"][1]["description"], "Auto-generated")
                self.assertEqual(s2["segments"][-1]["text"], "HIJACK_CARD trigger")

                # Turn 3: normal turn marks previous turn's state.message dismissed
                # while keeping script_state['message'] intact for Auto-Cards parity
                req3 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "look around quietly"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req3, timeout=5) as resp:
                    resp.read()
                _, st3 = self._req("GET", f"/api/stories/{story_id}")
                s3 = st3["story"]
                self.assertEqual(s3["script_state"]["message"], "Auto-Cards created Aldric!")
                self.assertEqual(s3["dismissed_script_message"], "Auto-Cards created Aldric!")
            finally:
                server.LLM_URL = orig_llm_url

    def test_multiple_choice_community_scripts_option(self):
        orig_fetch = harness._fetch_community_source
        fetch_calls = []

        def fake_fetch(raw_base, filename, timeout=20, expected_sha256=None):
            fetch_calls.append((raw_base, filename))
            if "Inner-Self" in raw_base:
                if filename == "library.js":
                    return "const MainSettings = { InnerSelf: { IS_AC_ENABLED_BY_DEFAULT: false } }; function InnerSelf() {}"
                if filename == "context.js":
                    return "InnerSelf('context'); const modifier = (text) => ({ text, stop }); modifier(text);"
                return "const modifier = (text) => ({ text }); modifier(text);"
            if filename == "library.js":
                return "function AutoCards(h, t) { return h === 'context' ? [t, false] : t; }"
            if filename == "context.js":
                return "const modifier = (text) => { [text, stop] = AutoCards('context', text, stop); return { text, stop }; }; modifier(text);"
            return "const modifier = (text) => ({ text }); modifier(text);"

        harness._fetch_community_source = fake_fetch
        try:
            # 1. Create a Multiple Choice scenario
            st, sc_res = self._req(
                "POST",
                "/api/scenarios",
                {
                    "name": "Guild Paths",
                    "scenario_type": "multiple_choice",
                    "choices": [
                        {"id": "c_mage", "label": "Mage", "opening": "You enter the arcane tower."},
                        {"id": "c_rogue", "label": "Rogue", "opening": "You slip into the alley."},
                    ],
                },
            )
            self.assertEqual(st, 201)
            sc_id = sc_res["scenario"]["id"]

            # 2. Start adventure with Auto-Cards only
            st, s_ac = self._req(
                "POST",
                "/api/stories",
                {"scenario_id": sc_id, "choice_id": "c_rogue", "enable_auto_cards": True},
            )
            self.assertEqual(st, 201)
            self.assertEqual(s_ac["story"]["attached_scripts"], [{"script_id": "community-auto-cards", "enabled": True}])

            # 3. Start adventure with BOTH Inner Self + Auto-Cards -> uses coordinated community-inner-self-ac
            st, s_both = self._req(
                "POST",
                "/api/stories",
                {
                    "scenario_id": sc_id,
                    "choice_id": "c_mage",
                    "enable_inner_self": True,
                    "enable_auto_cards": True,
                },
            )
            self.assertEqual(st, 201)
            self.assertEqual(
                s_both["story"]["attached_scripts"],
                [{"script_id": "community-inner-self-ac", "enabled": True}],
            )
            st, combo_res = self._req("GET", "/api/scripts/community-inner-self-ac")
            self.assertEqual(st, 200)
            self.assertIn("IS_AC_ENABLED_BY_DEFAULT: true", combo_res["script"]["library"])

            # 4. Cached scripts require zero additional fetches on subsequent calls
            count_before = len(fetch_calls)
            st, inst_res = self._req("POST", "/api/scripts/install-community", {"kind": "inner_self"})
            self.assertEqual(st, 200)
            self.assertEqual(inst_res["script"]["id"], "community-inner-self")
            self.assertEqual(len(fetch_calls), count_before)
        finally:
            harness._fetch_community_source = orig_fetch

    def test_llama_max_context_clamping(self):
        orig_llm_url = server.LLM_URL
        with MockLLMServer(
            models=[{"id": "gemma-4-26b-a4b-qat"}],
            props={"default_generation_settings": {"n_ctx": 32768}},
            slots=None,
        ) as mock_llm:
            mock_url = mock_llm.url
            server.LLM_URL = mock_url
            server._discovered_max_ctx_cache.pop(mock_url, None)
            try:
                st, status_res = self._req("GET", "/api/llm/status")
                self.assertEqual(st, 200)
                self.assertEqual(status_res["state"], "ready")
                self.assertEqual(status_res["max_context"], 32768)

                # Create a story and set context_length higher than llama.cpp's 32768
                st, sc_res = self._req("GET", "/api/scenarios")
                sc_id = sc_res["scenarios"][0]["id"]
                st, created = self._req("POST", "/api/stories", {"scenario_id": sc_id})
                story_id = created["story"]["id"]

                st, patched = self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"context_length": 65536}},
                )
                self.assertEqual(st, 200)
                self.assertEqual(patched["story"]["settings"]["context_length"], 65536)

                # Context inspection clamps effective context_limit to llama.cpp's 32768
                st, ctx_res = self._req("GET", f"/api/stories/{story_id}/context")
                self.assertEqual(st, 200)
                self.assertEqual(ctx_res["context_limit"], 32768)
                self.assertEqual(ctx_res["max_context"], 32768)
            finally:
                server._discovered_max_ctx_cache.pop(mock_url, None)
                server.LLM_URL = orig_llm_url

    def test_cloud_model_max_context_from_v1_models(self):
        orig_llm_url = server.LLM_URL
        with MockLLMServer(
            models=[
                {"id": "openrouter/model-a", "context_length": 131072},
                {"id": "openrouter/model-b", "top_provider": {"context_length": 49152}},
            ],
            props=None,
            slots=None,
        ) as mock_cloud:
            mock_url = mock_cloud.url
            server.LLM_URL = mock_url
            server._discovered_max_ctx_cache.pop(mock_url, None)
            server._discovered_model_max_ctx.pop(mock_url, None)
            try:
                st, status_res = self._req("GET", "/api/llm/status")
                self.assertEqual(st, 200)
                self.assertEqual(status_res["state"], "ready")
                self.assertEqual(status_res["model"], "openrouter/model-a")
                self.assertEqual(status_res["max_context"], 131072)
                self.assertEqual(status_res["max_context_source"], "model")

                # Story set higher than model-a's 131072 gets clamped to 131072
                st, sc_res = self._req("GET", "/api/scenarios")
                sc_id = sc_res["scenarios"][0]["id"]
                st, created = self._req("POST", "/api/stories", {"scenario_id": sc_id})
                story_id = created["story"]["id"]
                st, _ = self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"context_length": 200000}},
                )
                self.assertEqual(st, 200)
                st, ctx_res = self._req("GET", f"/api/stories/{story_id}/context")
                self.assertEqual(st, 200)
                self.assertEqual(ctx_res["context_limit"], 131072)
                self.assertEqual(ctx_res["max_context"], 131072)

                # Explicit openai_compat + openrouter/model-b picks top_provider.context_length (49152)
                server.LLM_URL = orig_llm_url
                st_cfg, cfg_res = self._req(
                    "POST",
                    "/api/llm/config",
                    {
                        "llm_url": f"{mock_url}/v1",
                        "model": "openrouter/model-b",
                        "provider_type": "openai_compat",
                    },
                )
                self.assertEqual(st_cfg, 200)
                self.assertEqual(cfg_res["status"]["max_context"], 49152)
                st, ctx_b = self._req("GET", f"/api/stories/{story_id}/context")
                self.assertEqual(st, 200)
                self.assertEqual(ctx_b["context_limit"], 49152)
            finally:
                server._discovered_max_ctx_cache.pop(mock_url, None)
                server._discovered_model_max_ctx.pop(mock_url, None)
                server.LLM_URL = orig_llm_url

    def test_thinking_mode_detection(self):
        self.assertEqual(server._infer_thinking_mode_from_model("gemma-4-26b-a4b-qat"), "toggle")
        self.assertEqual(server._infer_thinking_mode_from_model("gpt-oss-20b"), "effort")
        self.assertEqual(server._infer_thinking_mode_from_model("openai/o3-mini"), "effort")
        self.assertEqual(
            server._infer_thinking_mode_from_model("custom-model", ["temperature", "reasoning"]),
            "effort",
        )
        self.assertEqual(server._infer_thinking_mode_from_model("muse-12b"), "none")

    def test_llama_supported_effort_levels_and_coercion(self):
        captured_payloads = []

        def qwen4_responder(body, headers, call_idx):
            captured_payloads.append(body)
            return [
                {"choices": [{"delta": {"reasoning_content": "Thinking concisely."}}]},
                {"choices": [{"delta": {"content": "You step inside."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(
            models=[{"id": "qwen4-35b-a3b"}],
            props={
                "default_generation_settings": {"n_ctx": 32768},
                "chat_template_caps": {
                    "supports_reasoning_effort": True,
                    "reasoning_effort_levels": ["low", "high", "xhigh"],
                    "reasoning_effort_rejected": ["minimal", "medium", "max"],
                },
            },
            slots=None,
            chat_responder=qwen4_responder,
        ) as mock_llm:
            mock_url = mock_llm.url
            server.LLM_URL = mock_url
            try:
                st, status = self._req("GET", "/api/llm/status")
                self.assertEqual(st, 200)
                self.assertEqual(status["thinking_mode"], "effort")
                self.assertEqual(status["thinking_levels"], ["off", "low", "high", "xhigh"])
                self.assertNotIn("medium", status["thinking_levels"])
                self.assertEqual(server._resolve_supported_effort("medium", mock_url), "low")
                self.assertEqual(server._resolve_supported_effort("max", mock_url), "xhigh")

                _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                story_id = created["story"]["id"]
                self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"reasoning_effort": "medium", "enable_thinking": True}},
                )
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "enter the tavern"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    resp.read()

                self.assertEqual(len(captured_payloads), 1)
                self.assertEqual(captured_payloads[0]["reasoning_effort"], "low")
                self.assertTrue(captured_payloads[0]["cache_prompt"])
                self.assertGreater(captured_payloads[0]["reasoning_budget_tokens"], 0)
                self.assertEqual(
                    captured_payloads[0]["reasoning_budget_tokens"],
                    captured_payloads[0]["max_tokens"] - 320,
                )
                self.assertGreater(captured_payloads[0]["max_tokens"], 320)
            finally:
                server._detected_llama_urls.discard(mock_url)
                server._discovered_models_cache.pop(mock_url, None)
                server._discovered_max_ctx_cache.pop(mock_url, None)
                server._discovered_thinking_levels_cache.pop(mock_url, None)
                server.LLM_URL = orig_llm_url

    def test_cloud_api_thinking_payloads_and_levels(self):
        msgs = [{"role": "user", "content": "Hello"}]
        # 1. OpenRouter: uses reasoning={"max_tokens": ...} or {"effort": ...}, no llama.cpp-only fields
        or_cfg = {
            "llm_url": "https://openrouter.ai/api/v1",
            "api_key": "sk-or-test",
            "model": "anthropic/claude-sonnet-4",
            "provider_type": "auto",
        }
        p_or_budget = server._build_chat_payload(
            or_cfg,
            msgs,
            stream=True,
            max_tokens=832,
            enable_thinking=True,
            reasoning_effort="high",
            exact_max_tokens=True,
            reasoning_budget_tokens=512,
        )
        self.assertEqual(p_or_budget["reasoning"], {"max_tokens": 512})
        self.assertEqual(p_or_budget["max_tokens"], 832)
        self.assertNotIn("reasoning_effort", p_or_budget)
        for llama_key in ("cache_prompt", "top_k", "repeat_penalty", "chat_template_kwargs", "reasoning_budget_tokens"):
            self.assertNotIn(llama_key, p_or_budget)

        p_or_effort = server._build_chat_payload(
            or_cfg,
            msgs,
            stream=True,
            max_tokens=None,
            enable_thinking=True,
            reasoning_effort="high",
            exact_max_tokens=True,
            reasoning_budget_tokens=None,
        )
        self.assertEqual(p_or_effort["reasoning"], {"effort": "high"})
        self.assertNotIn("max_tokens", p_or_effort)

        # 2. OpenAI reasoning models (o1/o3/o4/gpt-5): max_completion_tokens + reasoning_effort
        oai_cfg = {
            "llm_url": "https://api.openai.com/v1",
            "api_key": "sk-test",
            "model": "o3-mini",
            "provider_type": "auto",
        }
        p_oai = server._build_chat_payload(
            oai_cfg,
            msgs,
            stream=True,
            max_tokens=1024,
            enable_thinking=True,
            reasoning_effort=server._resolve_supported_effort("xhigh", oai_cfg["llm_url"], model_id="o3-mini"),
            exact_max_tokens=True,
        )
        self.assertEqual(p_oai["max_completion_tokens"], 1024)
        self.assertNotIn("max_tokens", p_oai)
        self.assertEqual(p_oai["reasoning_effort"], "high")
        self.assertNotIn("reasoning", p_oai)
        self.assertNotIn("cache_prompt", p_oai)

        # 3. Cloud Qwen4 effort detection & coercion
        self.assertEqual(server._infer_thinking_mode_from_model("qwen/qwen4-35b-a3b"), "effort")
        self.assertEqual(
            server._infer_thinking_levels_from_model("qwen/qwen4-35b-a3b", "effort"),
            ["off", "low", "high", "xhigh"],
        )
        self.assertEqual(
            server._resolve_supported_effort("medium", "https://openrouter.ai/api/v1", model_id="qwen/qwen4-35b-a3b"),
            "low",
        )

    def test_final_say_turn_has_immediate_continuation_directive(self):
        story = harness.Story(
            id="test-say-cont",
            title="Say Turn Continuation",
            segments=[
                harness.Segment(id="open-1", kind="opening", text="Rain falls outside."),
                harness.Segment(id="ai-1", kind="ai", text="You walk toward the door together."),
                harness.Segment(id="say-1", kind="say", text='You say, "Can I drive today?"'),
            ],
        )
        msgs = harness.build_chat_messages(story)
        last_user = msgs[-1]["content"]
        self.assertIn('You say, "Can I drive today?"', last_user)
        self.assertIn("Continue immediately after the player's action/dialogue above", last_user)
        # Earlier turns in history should stay clean without the final-turn directive
        story.segments.append(
            harness.Segment(id="ai-2", kind="ai", text='She nods. "Sure."')
        )
        story.segments.append(
            harness.Segment(id="do-1", kind="do", text="You unlock the car.")
        )
        msgs2 = harness.build_chat_messages(story)
        prior_say_user = msgs2[-3]["content"]
        self.assertIn('You say, "Can I drive today?"', prior_say_user)
        self.assertNotIn("Continue immediately after the player's action/dialogue above", prior_say_user)
        self.assertIn("Continue immediately after the player's action/dialogue above", msgs2[-1]["content"])

    def test_thinking_and_output_independent_limits_single_turn(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"settings": {"max_tokens": 6, "reasoning_effort": "medium", "enable_thinking": True}},
        )

        captured_payloads = []

        def thinking_responder(body, headers, call_idx):
            captured_payloads.append(body)
            # Heavy reasoning must NOT eat into the 3-token content limit;
            # 4th+ content chunks must be stopped by max_content_tokens=3.
            # Include a >16-char chunk on later turns to exercise len//4 token counting.
            if call_idx == 0:
                return [
                    *[{"choices": [{"delta": {"reasoning_content": f"Step {i}. "}}]} for i in range(20)],
                    {"choices": [{"delta": {"content": "The door "}}]},
                    {"choices": [{"delta": {"content": "creaks open."}}]},
                    {"choices": [{"delta": {"content": " Silence"}}]},
                    {"choices": [{"delta": {"content": " should not appear."}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            if call_idx == 1:
                return [
                    *[{"choices": [{"delta": {"reasoning_content": f"Step {i}. "}}]} for i in range(5)],
                    {"choices": [{"delta": {"content": "Lantern light flickers along the damp walls."}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            return [
                *[{"choices": [{"delta": {"reasoning_content": f"Step {i}. "}}]} for i in range(5)],
                {"choices": [{"delta": {"content": "A cold draft sweeps across the stone floor."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=thinking_responder) as mock_llm:
            server.LLM_URL = mock_llm.url
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "open the door"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    raw_sse = resp.read().decode("utf-8")

                self.assertEqual(len(captured_payloads), 1)
                self.assertTrue(captured_payloads[0]["cache_prompt"])
                self.assertTrue(captured_payloads[0]["chat_template_kwargs"]["enable_thinking"])
                self.assertEqual(captured_payloads[0]["reasoning_effort"], "medium")
                self.assertGreater(captured_payloads[0]["reasoning_budget_tokens"], 0)
                self.assertEqual(
                    captured_payloads[0]["reasoning_budget_tokens"],
                    captured_payloads[0]["max_tokens"] - 6,
                )
                self.assertGreater(captured_payloads[0]["max_tokens"], 6)

                self.assertIn("event: reasoning", raw_sse)
                self.assertIn("The door creaks open.", raw_sse)
                self.assertNotIn("should not appear.", raw_sse)

                # StorySettings thinking_max_tokens normalization & native reasoning_budget_tokens
                self.assertIsNone(harness.StorySettings().thinking_max_tokens)
                for inf_val in (None, "", "inf", "∞", "unlimited", 0, -5):
                    self.assertIsNone(harness.StorySettings.from_dict({"thinking_max_tokens": inf_val}).thinking_max_tokens)
                self.assertEqual(harness.StorySettings.from_dict({"thinking_max_tokens": 10}).thinking_max_tokens, 64)
                self.assertEqual(harness.StorySettings.from_dict({"thinking_max_tokens": 512}).thinking_max_tokens, 512)

                self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"thinking_max_tokens": 256, "max_tokens": 12, "reasoning_effort": "medium", "enable_thinking": True}},
                )
                captured_payloads.clear()
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "peer inside"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=5) as resp2:
                    resp2.read()
                self.assertEqual(len(captured_payloads), 1)
                self.assertEqual(captured_payloads[0]["reasoning_budget_tokens"], 256)
                self.assertEqual(captured_payloads[0]["max_tokens"], 268)

                self._req(
                    "PATCH",
                    f"/api/stories/{story_id}",
                    {"settings": {"thinking_max_tokens": None}},
                )
                captured_payloads.clear()
                req3 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"mode": "do", "text": "step forward"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req3, timeout=5) as resp3:
                    resp3.read()
                self.assertEqual(len(captured_payloads), 1)
                self.assertGreater(captured_payloads[0]["reasoning_budget_tokens"], 0)
                self.assertEqual(
                    captured_payloads[0]["reasoning_budget_tokens"],
                    captured_payloads[0]["max_tokens"] - 12,
                )
                self.assertGreater(captured_payloads[0]["max_tokens"], 12)

                # Multi-char (>16 chars) chunk exercises len//4 token counting + persisted segment
                _, after_t = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(after_t["story"]["segments"][-1]["kind"], "ai")
                self.assertEqual(
                    after_t["story"]["segments"][-1]["text"],
                    "A cold draft sweeps across the stone floor.",
                )
            finally:
                server.LLM_URL = orig_llm_url

    def test_generation_continues_after_client_disconnect_and_resumes(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"settings": {"reasoning_effort": "medium", "enable_thinking": True}},
        )

        stop_test_mode = False
        resume_gate = threading.Event()
        stop_gate = threading.Event()

        def responder(body, headers, call_idx):
            if not stop_test_mode:
                return [
                    {"choices": [{"delta": {"reasoning_content": "Weighing options."}}]},
                    {"choices": [{"delta": {"content": "Torchlight flickers "}}]},
                    lambda: resume_gate.wait(timeout=5),
                    {"choices": [{"delta": {"content": "across the wet stone. "}}]},
                    {"choices": [{"delta": {"content": "Footsteps echo nearby."}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            return [
                {"choices": [{"delta": {"content": "First partial sentence. "}}]},
                lambda: stop_gate.wait(timeout=5),
                *[
                    {"choices": [{"delta": {"content": f"Extra chunk {i}. "}}]}
                    for i in range(15)
                ],
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=responder) as mock_llm:
            server.LLM_URL = mock_llm.url
            try:
                # 1. Client 1 starts generation, reads initial SSE lines, and disconnects abruptly
                conn1 = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                conn1.request(
                    "POST",
                    f"/api/stories/{story_id}/generate",
                    body=json.dumps({"mode": "do", "text": "peer down the hall"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                resp1 = conn1.getresponse()
                self.assertEqual(resp1.status, 200)
                first_bytes = b""
                while b"\n\n" not in first_bytes:
                    chunk = resp1.read1(256)
                    if not chunk:
                        break
                    first_bytes += chunk
                conn1.close()

                # Verify story reports generating=True and duplicate POST is rejected with 409
                st_get, story_state = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(st_get, 200)
                self.assertTrue(story_state["generating"])
                with self.assertRaises(urllib.error.HTTPError) as cm_409:
                    self._req("POST", f"/api/stories/{story_id}/generate", {"mode": "do", "text": "dup"})
                self.assertEqual(cm_409.exception.code, 409)
                cm_409.exception.close()

                # 2. Release gate and reattach via GET /generate/stream to receive full output + done
                resume_gate.set()
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate/stream",
                    method="GET",
                )
                with urllib.request.urlopen(req2, timeout=5) as resp2:
                    reattached_sse = resp2.read().decode("utf-8")

                self.assertIn("event: reasoning", reattached_sse)
                self.assertIn("Torchlight flickers ", reattached_sse)
                self.assertIn("Footsteps echo nearby.", reattached_sse)
                self.assertIn("event: done", reattached_sse)

                _, finished_state = self._req("GET", f"/api/stories/{story_id}")
                self.assertFalse(finished_state["generating"])
                last_seg = finished_state["story"]["segments"][-1]
                self.assertEqual(last_seg["kind"], "ai")
                self.assertIn("Torchlight flickers across the wet stone. Footsteps echo nearby.", last_seg["text"])

                # 3. Explicit /stop terminates active generation early and persists partial text
                stop_test_mode = True
                conn3 = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                conn3.request(
                    "POST",
                    f"/api/stories/{story_id}/generate",
                    body=json.dumps({"mode": "do", "text": "listen closely"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                resp3 = conn3.getresponse()
                self.assertEqual(resp3.status, 200)
                buf3 = b""
                while b"First partial sentence." not in buf3:
                    part = resp3.read1(256)
                    if not part:
                        break
                    buf3 += part
                st_stop, stop_res = self._req("POST", f"/api/stories/{story_id}/stop", {})
                self.assertEqual(st_stop, 200)
                self.assertTrue(stop_res["stopped"])
                stop_gate.set()
                rest3 = resp3.read().decode("utf-8", errors="replace")
                conn3.close()
                combined3 = buf3.decode("utf-8", errors="replace") + rest3
                self.assertIn("event: done", combined3)
                self.assertNotIn("Extra chunk", combined3)

                _, after_stop = self._req("GET", f"/api/stories/{story_id}")
                self.assertFalse(after_stop["generating"])
                self.assertIn("First partial sentence.", after_stop["story"]["segments"][-1]["text"])
            finally:
                server._generation_jobs.pop(story_id, None)
                server.LLM_URL = orig_llm_url

    @unittest.skipUnless(_HAS_NODE_PERMISSION, "Requires Node.js with --permission support")
    def test_script_sandbox_blocks_host_escape(self):
        codegen_probes = [
            "text = String(this.constructor.constructor('return typeof process')());",
            "text = String(storyCards.constructor.constructor('return typeof process')());",
            "text = String(addStoryCard.constructor('return typeof process')());",
            "text = String(console.log.constructor('return typeof process')());",
            "text = String(eval('1 + 1'));",
            "new WebAssembly.Module(new Uint8Array([0,97,115,109,1,0,0,0])); text = 'wasm';",
        ]
        for code in codegen_probes:
            st, res = self._req("POST", "/api/scripts/test", {"hook": "input", "code": code, "text": "seed"})
            self.assertEqual(st, 200)
            self.assertFalse(res.get("ok"), f"Expected codegen blocked for: {code}")
            self.assertIn("disallowed", str(res.get("error", "")).lower())
            self.assertEqual(res.get("text"), "seed")

        st, req_res = self._req(
            "POST",
            "/api/scripts/test",
            {
                "hook": "input",
                "code": "text = (() => { try { return typeof require; } catch { return 'blocked'; } })();",
                "text": "seed",
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(req_res.get("ok"))
        self.assertIn(req_res.get("text"), ("undefined", "blocked"))

        # Untrusted error getter / Proxy traps must not execute or hang in host catch block
        for trap_code in (
            "throw { get stack() { while (true) {} } };",
            "throw new Proxy({}, { getOwnPropertyDescriptor() { while (true) {} } });",
        ):
            trap_res = script_runner.run_js_hook(hook="input", code=trap_code, text="seed")
            self.assertFalse(trap_res.get("ok"))
            self.assertEqual(trap_res.get("text"), "seed")

        # Infinite Promise microtask loop is bounded by microtaskMode: afterEvaluate
        mt_res = script_runner.run_js_hook(
            hook="input",
            code="function loop() { Promise.resolve().then(loop); } loop(); text;",
            text="seed",
        )
        self.assertFalse(mt_res.get("ok"))
        self.assertIn("timed out", str(mt_res.get("error", "")).lower())

        # Non-object JSON from runner stdout is rejected cleanly
        fake_list_proc = mock.Mock(returncode=0, stdout=b"[1, 2, 3]", stderr=b"")
        with mock.patch("script_runner.subprocess.run", return_value=fake_list_proc):
            list_res = script_runner.run_js_hook(hook="input", code="text;", text="seed")
        self.assertFalse(list_res.get("ok"))
        self.assertIn("Invalid output", str(list_res.get("error", "")))

    def test_get_api_auth_host_dns_rebinding_and_non_loopback_bind(self):
        # 1. Host allowlist blocks DNS rebinding even when Origin == Host and Sec-Fetch-Site == same-origin
        for method, path, body in (
            ("GET", "/api/settings", None),
            ("GET", "/", None),
            ("POST", "/api/scripts/test", json.dumps({"hook": "input", "code": "text"}).encode("utf-8")),
        ):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            try:
                hdrs = {
                    "Host": f"evil.example:{self.port}",
                    "Origin": f"http://evil.example:{self.port}",
                    "Sec-Fetch-Site": "same-origin",
                }
                if body is not None:
                    hdrs["Content-Type"] = "application/json"
                    hdrs["Content-Length"] = str(len(body))
                conn.request(method, path, body=body, headers=hdrs)
                resp = conn.getresponse()
                _ = resp.read()
                self.assertEqual(resp.status, 403, f"Expected 403 for {method} {path} with untrusted Host")
            finally:
                conn.close()

        # ALLOWED_HOSTS env var explicitly permits configured hostnames
        with mock.patch.dict(os.environ, {"ALLOWED_HOSTS": "custom.local"}):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            try:
                conn.request("GET", "/api/settings", headers={"Host": f"custom.local:{self.port}"})
                resp = conn.getresponse()
                _ = resp.read()
                self.assertEqual(resp.status, 200)
            finally:
                conn.close()

        # 2. APP_AUTH_TOKEN enforces Bearer auth on all GET /api/* routes while allowing static GET /
        with mock.patch.dict(os.environ, {"APP_AUTH_TOKEN": "top-secret-token"}):
            for api_path in (
                "/api/stories",
                "/api/settings",
                "/api/llm/config",
                "/api/llm/status",
                "/api/scenarios",
                "/api/scripts",
            ):
                with self.assertRaises(urllib.error.HTTPError, msg=api_path) as cm_no_auth:
                    urllib.request.urlopen(f"http://127.0.0.1:{self.port}{api_path}", timeout=5)
                self.assertEqual(cm_no_auth.exception.code, 401)
                cm_no_auth.exception.close()

                bad_req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}{api_path}",
                    headers={"Authorization": "Bearer wrong-token"},
                )
                with self.assertRaises(urllib.error.HTTPError, msg=api_path) as cm_bad:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(cm_bad.exception.code, 401)
                cm_bad.exception.close()

                ok_req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}{api_path}",
                    headers={"Authorization": "Bearer top-secret-token"},
                )
                with urllib.request.urlopen(ok_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

            # Static UI shell remains reachable without API Bearer token
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)

        # Cross-site GET /api/* is blocked
        xs_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/stories",
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        with self.assertRaises(urllib.error.HTTPError) as cm_xs:
            urllib.request.urlopen(xs_req, timeout=5)
        self.assertEqual(cm_xs.exception.code, 403)
        cm_xs.exception.close()

        # 3. Non-loopback bind guard fails closed unless APP_AUTH_TOKEN or opt-in flag is set
        self.assertEqual(server._validate_bind_security(["127.0.0.1"], env={}, argv=[]), [])
        self.assertEqual(server._validate_bind_security(["localhost", "::1"], env={}, argv=[]), [])
        for bad_hosts in (["127.0.0.1", "100.64.0.10"], ["0.0.0.0"], ["::"]):
            with self.assertRaises(RuntimeError):
                server._validate_bind_security(bad_hosts, env={}, argv=[])
        self.assertEqual(
            server._validate_bind_security(
                ["127.0.0.1", "100.64.0.10"],
                env={"APP_AUTH_TOKEN": "tok-123456789012345678901234"},
                argv=[],
            ),
            ["100.64.0.10"],
        )
        self.assertEqual(
            server._validate_bind_security(["0.0.0.0"], env={}, argv=["--allow-unauthenticated"]),
            ["0.0.0.0"],
        )
        self.assertEqual(
            server._validate_bind_security(
                ["100.64.0.10"],
                env={"ALLOW_UNAUTHENTICATED_NON_LOOPBACK": "1"},
                argv=[],
            ),
            ["100.64.0.10"],
        )

    def test_csrf_and_content_type_protection(self):
        # Cross-origin Origin header -> 403
        req1 = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/scripts/test",
            data=json.dumps({"hook": "input", "code": "text"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as cm1:
            urllib.request.urlopen(req1, timeout=5)
        self.assertEqual(cm1.exception.code, 403)
        cm1.exception.close()

        # Sec-Fetch-Site: cross-site -> 403
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/scripts/test",
            data=json.dumps({"hook": "input", "code": "text"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Sec-Fetch-Site": "cross-site"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as cm2:
            urllib.request.urlopen(req2, timeout=5)
        self.assertEqual(cm2.exception.code, 403)
        cm2.exception.close()

        # Content-Type: text/plain with body -> 415
        req3 = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/scripts/test",
            data=json.dumps({"hook": "input", "code": "text"}).encode("utf-8"),
            headers={"Content-Type": "text/plain"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as cm3:
            urllib.request.urlopen(req3, timeout=5)
        self.assertEqual(cm3.exception.code, 415)
        cm3.exception.close()

    def test_context_budget_respects_max_tokens_world_desc_and_reclaims_unused(self):
        # Test 1: Prompt tokens stay under ctx_limit - max_tokens and huge world_description is truncated
        story = harness.Story(
            id="ctx_cap",
            title="Cap",
            world_description="A vast kingdom " + ("full of ancient marble towers " * 400),
            settings=harness.StorySettings(context_length=1024, max_tokens=256),
            segments=[
                harness.Segment(id="s1", kind="story", text="Older segment " + ("alpha beta " * 40)),
                harness.Segment(id="s2", kind="do", text="You inspect the gate."),
            ],
        )
        plan = harness.build_context_plan(story)
        sec = {s["key"]: s["text"] for s in plan["sections"]}
        self.assertLess(len(sec["world_description"]), len(story.world_description))
        self.assertIn("World Description truncated to fit Required context limit.", plan["warnings"])
        total_msg_toks = sum(harness.estimate_tokens(m["content"]) for m in plan["messages"])
        self.assertLessEqual(total_msg_toks, 1024 - 256)

        # Test 2: Unused card/memory dynamic budget rolls into history_budget, and last segment isn't double-counted
        history_story = harness.Story(
            id="ctx_reclaim",
            title="Reclaim",
            ai_instructions="Be concise.",
            settings=harness.StorySettings(context_length=1024, max_tokens=200, memory_bank_enabled=True),
            segments=[
                harness.Segment(id="h1", kind="story", text="First beat. " + ("stone archway " * 35)),
                harness.Segment(id="h2", kind="story", text="Second beat. " + ("bronze bell " * 35)),
                harness.Segment(id="h3", kind="do", text="Final action. " + ("silver lantern " * 30)),
            ],
        )
        plan2 = harness.build_context_plan(history_story)
        sec2 = {s["key"]: s["text"] for s in plan2["sections"]}
        # Dynamic budget ~ (1024 - 200 - 64 - ~150) = ~610; reclaiming unused cards & memory allows h1 + h2 + h3 to fit
        self.assertIn("First beat.", sec2["history"])
        self.assertIn("Second beat.", sec2["history"])
        self.assertIn("Final action.", sec2["history"])

    def test_concurrent_atomic_saves(self):
        import concurrent.futures

        story = harness.create_story_from_scenario("tavern")
        sc = harness.create_scenario(name="Concurrent Test", opening="A busy hall.")
        errors = []

        def worker(i: int):
            try:
                s_copy = harness.Story.from_dict(story.to_dict())
                s_copy.title = f"Concurrent {i}"
                harness.save_story(s_copy)

                sc_copy = harness.Scenario.from_dict(sc.to_dict())
                sc_copy.description = f"Desc {i}"
                harness.save_scenario(sc_copy)

                harness.save_default_settings(harness.StorySettings(temperature=0.7 + (i % 3) * 0.05))
            except Exception as e:
                errors.append(e)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, range(24)))

        self.assertEqual(errors, [])
        self.assertIsNotNone(harness.load_story(story.id))
        self.assertIsNotNone(harness.load_scenario(sc.id))
        self.assertIsNotNone(harness.load_default_settings())

    def test_llm_ssrf_and_api_key_exfiltration_blocked(self):
        auth_seen_primary = []
        auth_seen_secondary = []

        class CaptureModelsHandler(BaseHTTPRequestHandler):
            seen_list = auth_seen_primary

            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/redirect-external"):
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{secondary.server_address[1]}/v1/models")
                    self.end_headers()
                    return
                if self.path.startswith("/redirect-metadata"):
                    self.send_response(302)
                    self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                    self.end_headers()
                    return
                type(self).seen_list.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"data": [{"id": "mock-model"}]}).encode("utf-8"))

        class SecondaryModelsHandler(CaptureModelsHandler):
            seen_list = auth_seen_secondary

        primary = ThreadingHTTPServer(("127.0.0.1", 0), CaptureModelsHandler)
        secondary = ThreadingHTTPServer(("127.0.0.1", 0), SecondaryModelsHandler)
        threading.Thread(target=primary.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        threading.Thread(target=secondary.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        try:
            primary_url = f"http://127.0.0.1:{primary.server_address[1]}"
            secondary_url = f"http://127.0.0.1:{secondary.server_address[1]}"

            # Configure primary endpoint with a secret API key
            st, _ = self._req(
                "POST",
                "/api/llm/config",
                {"llm_url": primary_url, "api_key": "secret-key-123"},
            )
            self.assertEqual(st, 200)

            # Same-origin /api/llm/models forwards stored API key
            auth_seen_primary.clear()
            st, res = self._req("POST", "/api/llm/models", {"llm_url": primary_url})
            self.assertEqual(st, 200)
            self.assertEqual(res["models"], ["mock-model"])
            self.assertIn("Bearer secret-key-123", auth_seen_primary)

            # Different-origin /api/llm/models MUST NOT forward stored API key
            auth_seen_secondary.clear()
            st, res = self._req("POST", "/api/llm/models", {"llm_url": secondary_url})
            self.assertEqual(st, 200)
            self.assertEqual(auth_seen_secondary, [None])

            # Redirect across origins strips Authorization header
            req_redir = urllib.request.Request(
                f"{primary_url}/redirect-external",
                headers={"Authorization": "Bearer secret-key-123"},
                method="GET",
            )
            auth_seen_secondary.clear()
            with server._safe_urlopen(req_redir, timeout=3.0) as resp:
                self.assertEqual(resp.status, 200)
            self.assertEqual(auth_seen_secondary, [None])

            # Redirect to link-local metadata IP is blocked
            req_meta_redir = urllib.request.Request(f"{primary_url}/redirect-metadata", method="GET")
            with self.assertRaises((ValueError, urllib.error.URLError)):
                server._safe_urlopen(req_meta_redir, timeout=3.0)

            # Unsafe URL schemes & metadata hosts are rejected with 400
            for bad_url in (
                "file:///etc/passwd",
                "ftp://127.0.0.1/models",
                "http://169.254.169.254/latest/meta-data",
                "http://metadata.google.internal/computeMetadata/v1/",
            ):
                with self.assertRaises(urllib.error.HTTPError, msg=f"Expected 400 for {bad_url} on /api/llm/config") as cm_cfg:
                    self._req("POST", "/api/llm/config", {"llm_url": bad_url})
                self.assertEqual(cm_cfg.exception.code, 400)
                cm_cfg.exception.close()
                with self.assertRaises(urllib.error.HTTPError, msg=f"Expected 400 for {bad_url} on /api/llm/models") as cm_mod:
                    self._req("POST", "/api/llm/models", {"llm_url": bad_url})
                self.assertEqual(cm_mod.exception.code, 400)
                cm_mod.exception.close()

            # Changing origin in /api/llm/config without re-entering api_key clears stored key
            st, cfg_res = self._req("POST", "/api/llm/config", {"llm_url": secondary_url})
            self.assertEqual(st, 200)
            self.assertFalse(cfg_res["config"]["has_api_key"])
            self.assertEqual(harness.load_endpoint_config()["api_key"], "")
        finally:
            primary.shutdown()
            primary.server_close()
            secondary.shutdown()
            secondary.server_close()

    def test_delete_settings_returns_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("DELETE", "/api/settings")
        self.assertEqual(cm.exception.code, 404)
        body = json.loads(cm.exception.read().decode("utf-8"))
        cm.exception.close()
        self.assertIn("error", body)

    def test_script_output_size_limit_and_body_limit(self):
        res = script_runner.run_js_hook(
            hook="output",
            code="text = 'x'.repeat(9 * 1024 * 1024);",
            text="hello",
        )
        self.assertFalse(res["ok"])
        self.assertIn("exceeded size limit", res["error"])
        self.assertEqual(res["text"], "hello")

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request(
                "POST",
                "/api/settings",
                body=b"",
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(server.MAX_JSON_BODY_BYTES + 1),
                    "Host": f"127.0.0.1:{self.port}",
                },
            )
            resp = conn.getresponse()
            _ = resp.read()
            self.assertEqual(resp.status, 413)
        finally:
            conn.close()

    def test_build_context_plan_required_truncation_overflow_and_authors_note_override(self):
        # 1. Partial truncation + warnings for authors_note, plot_essentials, ai_instructions
        for field, warn_msg, kwargs in [
            (
                "authors_note",
                "Author's Note truncated to fit Required context limit.",
                {"authors_note": "Tone guidance. " * 260},
            ),
            (
                "plot_essentials",
                "Plot Essentials truncated to fit Required context limit.",
                {"authors_note": "Short note.", "plot_essentials": "World fact. " * 260},
            ),
            (
                "ai_instructions",
                "AI Instructions truncated to fit Required context limit.",
                {
                    "authors_note": "Short note.",
                    "plot_essentials": "Short plot.",
                    "ai_instructions": "GM rule. " * 260,
                },
            ),
        ]:
            st = harness.Story(
                id=f"trunc_{field}",
                title="Trunc Test",
                settings=harness.StorySettings(context_length=1024, max_tokens=150),
                **kwargs,
            )
            plan = harness.build_context_plan(st, apply_context_scripts=False)
            sec = {s["key"]: s["text"] for s in plan["sections"]}
            raw_val = getattr(st, field)
            self.assertGreater(len(sec[field]), 0)
            self.assertLess(len(sec[field]), len(raw_val))
            self.assertIn(warn_msg, plan["warnings"])

        # 2. Severe overflow: reserved_req > prompt_budget -> dynamic_budget == 0, all optional required dropped
        overflow_story = harness.Story(
            id="overflow_ctx",
            title="Overflow",
            ai_instructions="Custom GM rules.",
            plot_essentials="Essential plot.",
            authors_note="Important note.",
            story_summary="Long summary.",
            settings=harness.StorySettings(context_length=1024, max_tokens=500, memory_bank_enabled=True),
            script_state={"memory": {"frontMemory": "Pinned front memory. " * 120}},
            segments=[harness.Segment(id="s_last", kind="do", text="You open the iron gate.")],
            story_cards=[
                harness.StoryCard(id="c1", title="Gate", keys="gate", entry="An ancient iron gate.")
            ],
            memories=[harness.MemoryItem(id="m1", text="The iron gate leads to the vault.")],
        )
        overflow_plan = harness.build_context_plan(overflow_story, apply_context_scripts=False)
        osec = {s["key"]: s["text"] for s in overflow_plan["sections"]}
        self.assertIn("Custom GM rules.", osec["ai_instructions"])
        self.assertEqual(osec["plot_essentials"], "")
        self.assertEqual(osec["story_summary"], "")
        self.assertIn("Pinned front memory.", osec["front_memory"])
        self.assertLess(len(osec["front_memory"]), len("Pinned front memory. " * 120))
        self.assertIn("You open the iron gate.", osec["history"])
        total_overflow_toks = sum(harness.estimate_tokens(m["content"]) for m in overflow_plan["messages"])
        self.assertLessEqual(total_overflow_toks, 1024 - 500)
        self.assertIn("Plot Essentials truncated to fit Required context limit.", overflow_plan["warnings"])

        # 3. script_state["memory"]["authorsNote"] overrides story.authors_note
        override_story = harness.Story(
            id="an_override",
            title="AN Override",
            authors_note="Original note.",
            script_state={"memory": {"authorsNote": "Scripted note override."}},
        )
        override_plan = harness.build_context_plan(override_story, apply_context_scripts=False)
        ov_sec = {s["key"]: s["text"] for s in override_plan["sections"]}
        self.assertEqual(ov_sec["authors_note"], "Scripted note override.")

        mem_story = harness.Story(
            id="mem_stop",
            title="Mem Stop",
            settings=harness.StorySettings(memory_bank_enabled=True),
            memories=[harness.MemoryItem(id="m1", text="Found the silver key in the cellar.", uses=0)],
            segments=[harness.Segment(id="seg_m", kind="do", text="You inspect the cellar door.")],
            builtin_script={"enabled": True, "context": "stop = true; text;"},
        )
        harness.build_chat_messages(mem_story, apply_context_scripts=False)
        self.assertEqual(mem_story.memories[0].uses, 0)
        stop_plan = harness.build_context_plan(mem_story, apply_context_scripts=True, bump_memory_uses=True)
        self.assertTrue(stop_plan["script_stop"])
        self.assertEqual(mem_story.memories[0].uses, 0)
        mem_story.builtin_script["context"] = "stop = false; text;"
        go_plan = harness.build_context_plan(mem_story, apply_context_scripts=True, bump_memory_uses=True)
        self.assertFalse(go_plan["script_stop"])
        self.assertEqual(mem_story.memories[0].uses, 1)

        # (h) _serve_static blocks sibling prefix traversal and omits charset=utf-8 on binary MIME types
        fake_root = Path(self.tmp.name)
        fake_static = fake_root / "static"
        fake_static.mkdir(exist_ok=True)
        (fake_static / "pixel.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (fake_static / "ok.js").write_text("console.log(1);", encoding="utf-8")
        sibling_dir = fake_root / "static_secret"
        sibling_dir.mkdir(exist_ok=True)
        (sibling_dir / "leak.txt").write_text("SECRET", encoding="utf-8")

        orig_static_dir = server.STATIC_DIR
        server.STATIC_DIR = fake_static
        try:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            try:
                conn.request("GET", "/../static_secret/leak.txt")
                r_trav = conn.getresponse()
                r_trav.read()
                self.assertEqual(r_trav.status, 404)

                conn.request("GET", "/pixel.png")
                r_png = conn.getresponse()
                r_png.read()
                self.assertEqual(r_png.status, 200)
                self.assertEqual(r_png.getheader("Content-Type"), "image/png")

                conn.request("GET", "/ok.js")
                r_js = conn.getresponse()
                r_js.read()
                self.assertEqual(r_js.status, 200)
                self.assertIn("charset=utf-8", r_js.getheader("Content-Type") or "")
            finally:
                conn.close()
        finally:
            server.STATIC_DIR = orig_static_dir

    def test_llm_env_and_url_isolated_in_test_server_api(self):
        self.assertEqual(server.LLM_URL, self._TEST_LLM_SENTINEL)
        self.assertEqual(server._BOOT_LLM_URL, self._TEST_LLM_SENTINEL)
        self.assertEqual(os.environ.get("LLM_URL"), self._TEST_LLM_SENTINEL)
        self.assertIsNone(os.environ.get("LLM_API_KEY"))
        self.assertIsNone(os.environ.get("LLM_MODEL"))
        ep = server._active_endpoint()
        self.assertEqual(ep["llm_url"], self._TEST_LLM_SENTINEL)
        self.assertEqual(ep["api_key"], "")
        self.assertEqual(ep["model"], "")

        st, created = self._req("POST", "/api/stories", {"title": "Isolation Test", "opening": "A quiet room."})
        self.assertEqual(st, 201)
        story_id = created["story"]["id"]
        st, ctx = self._req("GET", f"/api/stories/{story_id}/context")
        self.assertEqual(st, 200)
        self.assertFalse(ctx["exact_tokens"])
        self.assertNotIn("max_context", ctx)

    def _post_generate_sse(self, story_id: str, text: str) -> str:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
            data=json.dumps({"mode": "do", "text": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.read().decode("utf-8")

    def _assert_generation_clean(self, story_id: str, expected_last_kind: str) -> dict:
        self.assertFalse(server._is_story_generating(story_id))
        job = server._generation_jobs.get(story_id)
        self.assertIsNotNone(job)
        self.assertTrue(job.done)
        st, state = self._req("GET", f"/api/stories/{story_id}")
        self.assertEqual(st, 200)
        self.assertFalse(state["generating"])
        self.assertEqual(state["story"]["segments"][-1]["kind"], expected_last_kind)
        return state

    def test_stream_llm_turn_failure_paths(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        release_timeout = threading.Event()
        mode = {"kind": "status_429"}

        class MockFailureLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                kind = mode["kind"]
                if kind == "status_429":
                    body = b'{"error": "rate limit exceeded"}'
                    self.send_response(429)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif kind == "status_500":
                    body = b"internal server error"
                    self.send_response(500)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif kind == "timeout":
                    release_timeout.wait(timeout=3)
                elif kind == "mid_stream_drop":
                    import struct

                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunk = {"choices": [{"delta": {"content": "Partial text "}}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    time.sleep(0.05)
                    self.connection.setsockopt(
                        socket.SOL_SOCKET,
                        socket.SO_LINGER,
                        struct.pack("ii", 1, 0),
                    )
                    self.connection.close()

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), MockFailureLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        orig_llm_url = server.LLM_URL
        try:
            server.LLM_URL = f"http://127.0.0.1:{mock_port}"

            for kind, expected_msg in (
                ("status_429", "LLM returned HTTP 429"),
                ("status_500", "LLM returned HTTP 500"),
            ):
                mode["kind"] = kind
                sse = self._post_generate_sse(story_id, f"try {kind}")
                self.assertIn("event: error", sse)
                self.assertNotIn("event: done", sse)
                self.assertIn(expected_msg, sse)
                self._assert_generation_clean(story_id, "do")

            mode["kind"] = "mid_stream_drop"
            sse_drop = self._post_generate_sse(story_id, "try mid_stream_drop")
            self.assertIn("event: error", sse_drop)
            self.assertIn("Could not reach LLM endpoint", sse_drop)
            self.assertIn("event: done", sse_drop)
            self.assertIn('"partial": true', sse_drop)
            self._assert_generation_clean(story_id, "ai")

            mode["kind"] = "timeout"
            orig_safe_urlopen = server._safe_urlopen

            def _short_timeout_urlopen(req, timeout=3.0):
                return orig_safe_urlopen(req, timeout=0.15)

            with mock.patch.object(server, "_safe_urlopen", side_effect=_short_timeout_urlopen):
                sse_timeout = self._post_generate_sse(story_id, "try timeout")
            release_timeout.set()
            self.assertIn("event: error", sse_timeout)
            self.assertNotIn("event: done", sse_timeout)
            self.assertIn("Could not reach LLM endpoint", sse_timeout)
            self._assert_generation_clean(story_id, "do")

            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as closed_sock:
                closed_sock.bind(("127.0.0.1", 0))
                closed_port = closed_sock.getsockname()[1]
            server.LLM_URL = f"http://127.0.0.1:{closed_port}"
            sse_refused = self._post_generate_sse(story_id, "try refused")
            self.assertIn("event: error", sse_refused)
            self.assertNotIn("event: done", sse_refused)
            self.assertIn("Could not reach LLM endpoint", sse_refused)
            self._assert_generation_clean(story_id, "do")
        finally:
            release_timeout.set()
            server.LLM_URL = orig_llm_url
            mock_llm.shutdown()
            mock_llm.server_close()

    def test_generation_atomic_reservation_and_concurrent_mutation_rejection(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        in_llm = threading.Event()
        release_llm = threading.Event()

        class BlockingLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                in_llm.set()
                release_llm.wait(timeout=5)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"Done."}}]}\n\ndata: [DONE]\n\n')
                self.wfile.flush()

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), BlockingLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, daemon=True).start()
        orig_llm_url = server.LLM_URL
        server.LLM_URL = f"http://127.0.0.1:{mock_port}"
        try:
            gen_out: list[str] = []
            t = threading.Thread(
                target=lambda: gen_out.append(self._post_generate_sse(story_id, "first action")),
                daemon=True,
            )
            t.start()
            self.assertTrue(in_llm.wait(timeout=3))

            # Second /generate must fail 409 without appending a duplicate user segment
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                data=json.dumps({"mode": "do", "text": "duplicate action"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 409)
            ctx.exception.close()

            # Concurrent mutations must also return 409
            for method, path, payload in (
                ("POST", f"/api/stories/{story_id}/undo", {}),
                ("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "sneak"}),
                ("DELETE", f"/api/stories/{story_id}", None),
            ):
                with self.assertRaises(urllib.error.HTTPError) as mctx:
                    self._req(method, path, payload)
                self.assertEqual(mctx.exception.code, 409)
                mctx.exception.close()

            release_llm.set()
            t.join(timeout=5)
            self.assertIn("event: done", gen_out[0])

            _, st_after = self._req("GET", f"/api/stories/{story_id}")
            user_texts = [s["text"] for s in st_after["story"]["segments"] if s["kind"] == "do"]
            self.assertEqual(len(user_texts), 1)
            self.assertIn("first action", user_texts[0])
        finally:
            release_llm.set()
            server.LLM_URL = orig_llm_url
            mock_llm.shutdown()
            mock_llm.server_close()

    def test_retry_rollback_single_undo_and_partial_stream_preservation(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        mode = {"kind": "ok1"}

        class RetryLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                k = mode["kind"]
                if k == "fail_500":
                    self.send_response(500)
                    self.end_headers()
                    self.wfile.write(b"boom")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if k == "ok1":
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"First AI reply."}}]}\n\ndata: [DONE]\n\n')
                elif k == "ok2":
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"Second AI reply."}}]}\n\ndata: [DONE]\n\n')
                elif k == "partial_drop":
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"Partial streamed text."}}]}\n\n')
                    self.wfile.flush()
                    self.wfile.write(b'data: {"error":{"message":"connection reset"}}\n\n')
                self.wfile.flush()

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), RetryLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, daemon=True).start()
        orig_llm_url = server.LLM_URL
        server.LLM_URL = f"http://127.0.0.1:{mock_port}"
        try:
            self._post_generate_sse(story_id, "look around")

            # Failed retry must restore original AI segment
            mode["kind"] = "fail_500"
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                data=json.dumps({"retry": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                sse_fail = resp.read().decode("utf-8")
            self.assertIn("event: error", sse_fail)
            _, st_after_fail = self._req("GET", f"/api/stories/{story_id}")
            self.assertEqual(st_after_fail["story"]["segments"][-1]["text"], "First AI reply.")

            # Successful retry must push only ONE undo snapshot
            mode["kind"] = "ok2"
            with urllib.request.urlopen(req, timeout=5) as resp:
                sse_ok2 = resp.read().decode("utf-8")
            self.assertIn("event: done", sse_ok2)
            _, st_after_retry = self._req("GET", f"/api/stories/{story_id}")
            self.assertEqual(st_after_retry["story"]["segments"][-1]["text"], "Second AI reply.")
            self.assertEqual(
                st_after_retry["story"]["segments"][-1]["variants"],
                ["First AI reply.", "Second AI reply."],
            )
            _, st_undo = self._req("POST", f"/api/stories/{story_id}/undo", {})
            self.assertEqual(st_undo["story"]["segments"][-1]["text"], "First AI reply.")

            # Mid-stream error after partial tokens preserves partial text
            mode["kind"] = "partial_drop"
            sse_partial = self._post_generate_sse(story_id, "walk north")
            self.assertIn("event: error", sse_partial)
            self.assertIn("event: done", sse_partial)
            _, st_partial = self._req("GET", f"/api/stories/{story_id}")
            self.assertEqual(st_partial["story"]["segments"][-1]["text"], "Partial streamed text.")
        finally:
            server.LLM_URL = orig_llm_url
            mock_llm.shutdown()
            mock_llm.server_close()

    def test_upstream_sse_midstream_errors_emit_error_event(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        mode = {"kind": "top_error"}

        class StreamErrorLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if mode["kind"] == "top_error":
                    self.wfile.write(b'data: {"error":{"message":"Provider overloaded"}}\n\n')
                else:
                    self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"error","error":{"message":"Moderation abort"}}]}\n\n')
                self.wfile.flush()

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), StreamErrorLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, daemon=True).start()
        orig_llm_url = server.LLM_URL
        server.LLM_URL = f"http://127.0.0.1:{mock_port}"
        try:
            for kind, expected in (("top_error", "Provider overloaded"), ("choice_error", "Moderation abort")):
                mode["kind"] = kind
                sse = self._post_generate_sse(story_id, f"trigger {kind}")
                self.assertIn("event: error", sse)
                self.assertNotIn("event: done", sse)
                self.assertIn(expected, sse)
        finally:
            server.LLM_URL = orig_llm_url
            mock_llm.shutdown()
            mock_llm.server_close()

    def test_stop_interrupts_blocking_prefill_socket_immediately(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        entered = threading.Event()
        release = threading.Event()

        class StalledLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                entered.set()
                release.wait(timeout=15)

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), StalledLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, daemon=True).start()
        orig_llm_url = server.LLM_URL
        server.LLM_URL = f"http://127.0.0.1:{mock_port}"
        try:
            gen_out: list[str] = []
            t = threading.Thread(
                target=lambda: gen_out.append(self._post_generate_sse(story_id, "stalled prompt")),
                daemon=True,
            )
            t.start()
            self.assertTrue(entered.wait(timeout=3))

            t0 = time.monotonic()
            st_stop, body_stop = self._req("POST", f"/api/stories/{story_id}/stop", {})
            self.assertEqual(st_stop, 200)
            self.assertTrue(body_stop["stopped"])
            t.join(timeout=3)
            elapsed = time.monotonic() - t0
            self.assertFalse(t.is_alive(), "Generation thread remained blocked after /stop")
            self.assertLess(elapsed, 2.5)
            self.assertFalse(server._is_story_generating(story_id))
        finally:
            release.set()
            server.LLM_URL = orig_llm_url
            mock_llm.shutdown()
            mock_llm.server_close()

    def test_stream_llm_turn_malformed_and_eof_without_done(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        mode = {"kind": "malformed"}

        class MockMalformedLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length:
                    self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if mode["kind"] == "malformed":
                    lines = [
                        b"data: {not-valid-json\n\n",
                        b'data: {"choices": []}\n\n',
                        b'data: {"choices": [{"delta": {"content": null}}]}\n\n',
                        b'data: {"choices": [{"delta": null}]}\n\n',
                        b'data: {"choices": [{"delta": {"content": "Recovered output."}}]}\n\n',
                        b"data: [DONE]\n\n",
                    ]
                else:
                    lines = [
                        b'data: {"choices": [{"delta": {"content": "EOF without done."}}]}\n\n',
                    ]
                for line in lines:
                    self.wfile.write(line)
                self.wfile.flush()

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), MockMalformedLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        orig_llm_url = server.LLM_URL
        server.LLM_URL = f"http://127.0.0.1:{mock_port}"
        try:
            for kind, expected_text in (
                ("malformed", "Recovered output."),
                ("eof_no_done", "EOF without done."),
            ):
                mode["kind"] = kind
                sse = self._post_generate_sse(story_id, f"send {kind}")
                self.assertIn("event: done", sse)
                self.assertNotIn("event: error", sse)
                state = self._assert_generation_clean(story_id, "ai")
                self.assertEqual(state["story"]["segments"][-1]["text"], expected_text)
        finally:
            server.LLM_URL = orig_llm_url

    def test_provider_sse_quirks_slots_and_strict_routing(self):
        orig_llm_url = server.LLM_URL
        with MockLLMServer(
            models=[{"id": "openrouter-quirks-model"}],
            props=None,
            slots=[{"n_ctx": 16384}],
            split_crlf=True,
            chat_responder=lambda body, headers, idx: [
                ": OPENROUTER PROCESSING\r\n\r\n",
                {"choices": [{"delta": {"content": "Lantern light "}}]},
                {"choices": [{"delta": {"content": "warms the hall."}}]},
                {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ],
        ) as llm:
            server.LLM_URL = llm.url
            try:
                # 1. /slots fallback when /props returns 404
                st, status = self._req("GET", "/api/llm/status")
                self.assertEqual(st, 200)
                self.assertEqual(status["max_context"], 16384)

                # 2. Strict routing returns 404 on unknown paths
                with self.assertRaises(urllib.error.HTTPError) as cm_404:
                    urllib.request.urlopen(f"{llm.url}/unknown-endpoint", timeout=5)
                self.assertEqual(cm_404.exception.code, 404)
                cm_404.exception.close()

                # 3. Split CRLF SSE + keepalive comments + usage-only trailing chunk
                _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                story_id = created["story"]["id"]
                sse = self._post_generate_sse(story_id, "step inside")
                self.assertIn("event: done", sse)
                self.assertNotIn("event: error", sse)
                state = self._assert_generation_clean(story_id, "ai")
                self.assertEqual(state["story"]["segments"][-1]["text"], "Lantern light warms the hall.")
            finally:
                server.LLM_URL = orig_llm_url

    def test_cloud_thinking_end_to_end_via_config_and_generate(self):
        captured_payloads = []

        def cloud_responder(body, headers, call_idx):
            captured_payloads.append(body)
            return [
                {"choices": [{"delta": {"reasoning": "Cloud reasoning."}}]},
                {"choices": [{"delta": {"content": "One "}}]},
                {"choices": [{"delta": {"content": "two "}}]},
                {"choices": [{"delta": {"content": "three."}}]},
                {"choices": [{"delta": {"content": " four"}}]},
                {"choices": [{"delta": {"content": " five."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]

        with MockLLMServer(
            models=[{"id": "gpt-4o-mini"}],
            props=None,
            slots=None,
            chat_responder=cloud_responder,
        ) as mock_cloud:
            st, _ = self._req(
                "POST",
                "/api/llm/config",
                {
                    "llm_url": f"{mock_cloud.url}/v1",
                    "api_key": "sk-cloud-test",
                    "model": "gpt-4o-mini",
                    "provider_type": "openai_compat",
                },
            )
            self.assertEqual(st, 200)

            _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
            story_id = created["story"]["id"]

            # 1. Bounded thinking_max_tokens=256 + max_tokens=3 -> upstream_max_tokens=259 & client cutoff at 3
            self._req(
                "PATCH",
                f"/api/stories/{story_id}",
                {"settings": {"thinking_max_tokens": 256, "max_tokens": 3, "reasoning_effort": "medium", "enable_thinking": True}},
            )
            sse1 = self._post_generate_sse(story_id, "test bounded cloud thinking")
            self.assertIn("event: reasoning", sse1)
            self.assertIn("event: done", sse1)
            self.assertEqual(captured_payloads[0]["max_tokens"], 259)
            self.assertEqual(captured_payloads[0]["reasoning_effort"], "medium")
            state1 = self._assert_generation_clean(story_id, "ai")
            self.assertEqual(state1["story"]["segments"][-1]["text"], "One two three.")

            # 2. Unlimited thinking_max_tokens=None -> bounded upstream max_tokens fallback (#29)
            self._req("PATCH", f"/api/stories/{story_id}", {"settings": {"thinking_max_tokens": None}})
            captured_payloads.clear()
            sse2 = self._post_generate_sse(story_id, "test unlimited cloud thinking")
            self.assertIn("event: done", sse2)
            self.assertGreater(captured_payloads[0]["max_tokens"], 3)

    def test_reasoning_separation_length_trim_raw_output_and_unclosed_think(self):
        mode = {"case": "reasoning_only"}

        def responder(body, headers, call_idx):
            c = mode["case"]
            if c == "reasoning_only":
                return [
                    {"choices": [{"delta": {"reasoning": "Silent contemplation."}}]},
                    {"choices": [{"delta": {"content": None}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            if c == "length_trim":
                return [
                    {"choices": [{"delta": {"reasoning": "Drafting."}}]},
                    {"choices": [{"delta": {"content": "The gate shuts. Shadows creep along the"}}]},
                    {"choices": [{"delta": {}, "finish_reason": "length"}]},
                ]
            # raw_output: repeats previous sentence AND ends mid-sentence with finish_reason=length
            return [
                {"choices": [{"delta": {"content": "The gate shuts. Unfinished trailing clause"}}]},
                {"choices": [{"delta": {}, "finish_reason": "length"}]},
            ]

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=responder) as llm:
            server.LLM_URL = llm.url
            try:
                _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                story_id = created["story"]["id"]
                init_len = len(created["story"]["segments"])

                # 1. delta.reasoning + reasoning-only/null content -> no ai segment appended
                sse1 = self._post_generate_sse(story_id, "wait silently")
                self.assertIn("event: reasoning", sse1)
                self.assertIn("Silent contemplation.", sse1)
                self.assertIn("event: done", sse1)
                _, st1 = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(len(st1["story"]["segments"]), init_len + 1)
                self.assertEqual(st1["story"]["segments"][-1]["kind"], "do")

                # 2. finish_reason="length" triggers trim_incomplete_sentence
                mode["case"] = "length_trim"
                sse2 = self._post_generate_sse(story_id, "watch the gate")
                self.assertIn("event: done", sse2)
                st2 = self._assert_generation_clean(story_id, "ai")
                self.assertEqual(st2["story"]["segments"][-1]["text"], "The gate shuts.")

                # 3. raw_model_output=True bypasses trim_incomplete_sentence and sentence dedup
                self._req("PATCH", f"/api/stories/{story_id}", {"settings": {"raw_model_output": True}})
                mode["case"] = "raw_output"
                sse3 = self._post_generate_sse(story_id, "listen again")
                self.assertIn("event: done", sse3)
                st3 = self._assert_generation_clean(story_id, "ai")
                self.assertEqual(
                    st3["story"]["segments"][-1]["text"],
                    "The gate shuts. Unfinished trailing clause",
                )
            finally:
                server.LLM_URL = orig_llm_url

        # 4. Unclosed <think> tag is stripped by _parse_llm_tags_response
        self.assertEqual(
            server._parse_llm_tags_response('["Fantasy"]\n<think>unclosed reasoning'),
            ["Fantasy"],
        )
        self.assertEqual(
            server._parse_llm_tags_response("<think>unclosed reasoning only"),
            [],
        )

    def test_non_streaming_llm_errors_and_job_lifecycle(self):
        mode = {"case": "500", "mem_calls": 0}
        stop_gate = threading.Event()

        def responder(body, headers, call_idx):
            c = mode["case"]
            if c == "500":
                return (500, {"error": "upstream boom"})
            if c == "null_content":
                return {"choices": [{"message": {"content": None}}]}
            if c == "partial_mem":
                mode["mem_calls"] += 1
                if mode["mem_calls"] == 1:
                    return {"choices": [{"message": {"content": "First memory saved."}}]}
                return (500, {"error": "second call failed"})
            if c == "short_stop":
                return [
                    {"choices": [{"delta": {"content": "Short."}}]},
                    lambda: stop_gate.wait(timeout=5),
                    {"choices": [{"delta": {"content": " Should not appear."}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            if c == "retry_ok":
                return [
                    {"choices": [{"delta": {"content": "Initial AI reply."}}]},
                    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                ]
            return {"choices": [{"message": {"content": "ok"}}]}

        orig_llm_url = server.LLM_URL
        with MockLLMServer(chat_responder=responder) as llm:
            server.LLM_URL = llm.url
            try:
                # 1. _call_llm_oneshot on 500 and content: null
                mode["case"] = "500"
                with self.assertRaises(urllib.error.HTTPError) as cm_500:
                    server._call_llm_oneshot("sys", "usr")
                self.assertEqual(cm_500.exception.code, 500)
                cm_500.exception.close()

                mode["case"] = "null_content"
                self.assertEqual(server._call_llm_oneshot("sys", "usr"), "")

                # 2. /summarize 400 (empty story) and 503 (upstream 500)
                _, empty_sc = self._req("POST", "/api/scenarios", {"name": "Empty", "opening": ""})
                _, empty_st = self._req("POST", "/api/stories", {"scenario_id": empty_sc["scenario"]["id"]})
                empty_id = empty_st["story"]["id"]
                with self.assertRaises(urllib.error.HTTPError) as cm_sum_400:
                    self._req("POST", f"/api/stories/{empty_id}/summarize", {})
                self.assertEqual(cm_sum_400.exception.code, 400)
                cm_sum_400.exception.close()

                _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
                story_id = created["story"]["id"]

                mode["case"] = "500"
                with self.assertRaises(urllib.error.HTTPError) as cm_sum_503:
                    self._req("POST", f"/api/stories/{story_id}/summarize", {})
                self.assertEqual(cm_sum_503.exception.code, 503)
                cm_sum_503.exception.close()

                # 3. /cards/generate 400 (missing title) and 502 (upstream 500)
                with self.assertRaises(urllib.error.HTTPError) as cm_card_400:
                    self._req("POST", f"/api/stories/{story_id}/cards/generate", {"title": ""})
                self.assertEqual(cm_card_400.exception.code, 400)
                cm_card_400.exception.close()

                with self.assertRaises(urllib.error.HTTPError) as cm_card_502:
                    self._req("POST", f"/api/stories/{story_id}/cards/generate", {"title": "Aria"})
                self.assertEqual(cm_card_502.exception.code, 502)
                cm_card_502.exception.close()

                # 4. _run_memory_maintenance partial-failure preserves succeeded memory
                self._req("PATCH", f"/api/stories/{story_id}", {"settings": {"memory_bank_enabled": True}})
                for i in range(17):
                    self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": f"step {i}"})
                mode["case"] = "partial_mem"
                server._run_memory_maintenance(story_id)
                _, after_mem = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(len(after_mem["story"]["memories"]), 1)
                self.assertEqual(after_mem["story"]["memories"][0]["text"], "First memory saved.")

                # 5. Idle GET /generate/stream (done fallback for existing story, 404 for missing) & idle POST /stop
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate/stream",
                    timeout=5,
                ) as idle_stream_resp:
                    idle_sse = idle_stream_resp.read().decode("utf-8")
                self.assertIn("event: done", idle_sse)
                self.assertIn('"segment": null', idle_sse)

                with self.assertRaises(urllib.error.HTTPError) as cm_stream_404:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{self.port}/api/stories/missing_story_id/generate/stream",
                        timeout=5,
                    )
                self.assertEqual(cm_stream_404.exception.code, 404)
                cm_stream_404.exception.close()

                st_idle_stop, idle_stop = self._req("POST", f"/api/stories/{story_id}/stop", {})
                self.assertEqual(st_idle_stop, 200)
                self.assertFalse(idle_stop["stopped"])

                # 6. <100-char continue-ai early /stop & GET /generate/stream?include_recent_finished=1
                mode["case"] = "short_stop"
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                conn.request(
                    "POST",
                    f"/api/stories/{story_id}/generate",
                    body=json.dumps({}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                resp = conn.getresponse()
                buf = b""
                while b"Short." not in buf:
                    part = resp.read1(256)
                    if not part:
                        break
                    buf += part
                st_s, s_res = self._req("POST", f"/api/stories/{story_id}/stop", {})
                self.assertEqual(st_s, 200)
                self.assertTrue(s_res["stopped"])
                stop_gate.set()
                combined = buf.decode("utf-8", errors="replace") + resp.read().decode("utf-8", errors="replace")
                conn.close()
                self.assertIn("event: done", combined)
                self.assertNotIn("Should not appear.", combined)

                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate/stream?include_recent_finished=1",
                    timeout=5,
                ) as fin_resp:
                    fin_sse = fin_resp.read().decode("utf-8")
                self.assertIn("event: done", fin_sse)

                # 7. retry=True + upstream 500 preserves original AI segment (and /undo works)
                mode["case"] = "retry_ok"
                sse_ok = self._post_generate_sse(story_id, "look around")
                self.assertIn("event: done", sse_ok)
                _, before_retry = self._req("GET", f"/api/stories/{story_id}")
                orig_seg_text = before_retry["story"]["segments"][-1]["text"]
                self.assertEqual(orig_seg_text, "Initial AI reply.")

                mode["case"] = "500"
                req_retry = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
                    data=json.dumps({"retry": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_retry, timeout=5) as retry_resp:
                    retry_sse = retry_resp.read().decode("utf-8")
                self.assertIn("event: error", retry_sse)
                _, after_failed_retry = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(after_failed_retry["story"]["segments"][-1]["text"], "Initial AI reply.")
            finally:
                server.LLM_URL = orig_llm_url

    def test_script_hooks_stop_chaining_and_runner_errors(self):
        # 1. stop=True in /append and guide mode
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        init_len = len(created["story"]["segments"])

        self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"builtin_script": {"enabled": True, "input": "stop = true; text;"}},
        )
        st_app, app_res = self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "halt"})
        self.assertEqual(st_app, 200)
        self.assertTrue(app_res["stopped"])
        self.assertIsNone(app_res["segment"])
        self.assertEqual(len(app_res["story"]["segments"]), init_len)

        req_g = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/stories/{story_id}/generate",
            data=json.dumps({"mode": "guide", "text": "steer"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_g, timeout=5) as g_resp:
            g_sse = g_resp.read().decode("utf-8")
        self.assertIn("event: done", g_sse)
        _, after_g = self._req("GET", f"/api/stories/{story_id}")
        self.assertEqual(len(after_g["story"]["segments"]), init_len)

        # 2. stop=True in output hook suppresses appending AI segment
        self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"builtin_script": {"enabled": True, "input": "text;", "output": "stop = true; text;"}},
        )
        orig_llm_url = server.LLM_URL
        with MockLLMServer(
            chat_responder=lambda b, h, i: [
                {"choices": [{"delta": {"content": "Suppressed AI text."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            ]
        ) as llm:
            server.LLM_URL = llm.url
            try:
                out_sse = self._post_generate_sse(story_id, "trigger output stop")
                self.assertIn("event: done", out_sse)
                _, after_out = self._req("GET", f"/api/stories/{story_id}")
                self.assertEqual(after_out["story"]["segments"][-1]["kind"], "do")
            finally:
                server.LLM_URL = orig_llm_url

        # 3. Multi-script chaining (order, disabled skip, stop=True short-circuit, storyCards handoff, 60-log cap)
        _, sc1 = self._req(
            "POST",
            "/api/scripts",
            {
                "name": "First",
                "input": (
                    "addStoryCard('chained', 'ChainCard', 'Item'); "
                    "for (let i = 0; i < 65; i++) console.log('L' + i); "
                    "text = text + ' [1]';"
                ),
            },
        )
        _, sc2 = self._req(
            "POST",
            "/api/scripts",
            {"name": "Disabled", "input": "text = text + ' [disabled]';"},
        )
        _, sc3 = self._req(
            "POST",
            "/api/scripts",
            {
                "name": "Second",
                "input": "state.sawCard = storyCards.some(c => c.keys === 'chained'); stop = true; text = text + ' [2]';",
            },
        )
        _, sc4 = self._req(
            "POST",
            "/api/scripts",
            {"name": "NeverRuns", "input": "state.ranFourth = true; text = text + ' [4]';"},
        )
        st_story = harness.load_story(story_id)
        st_story.builtin_script["enabled"] = False
        st_story.attached_scripts = [
            {"script_id": sc1["script"]["id"], "enabled": True},
            {"script_id": sc2["script"]["id"], "enabled": False},
            {"script_id": sc3["script"]["id"], "enabled": True},
            {"script_id": sc4["script"]["id"], "enabled": True},
        ]
        chain_res = harness.run_story_scripts(st_story, "input", "base")
        self.assertTrue(chain_res["stop"])
        self.assertEqual(chain_res["text"], "base [1] [2]")
        self.assertTrue(st_story.script_state.get("sawCard"))
        self.assertNotIn("ranFourth", st_story.script_state)
        self.assertEqual(len(st_story.script_logs), 60)

        # 4. script_runner.run_js_hook error paths & story card API bounds
        # Syntax/runtime error in library vs hook
        lib_err = script_runner.run_js_hook(hook="input", library="const x = (", code="text;")
        self.assertFalse(lib_err["ok"])
        self.assertTrue(lib_err["error"])

        hook_err = script_runner.run_js_hook(hook="input", code="throw new Error('boom');")
        self.assertFalse(hook_err["ok"])
        self.assertIn("boom", hook_err["error"])

        # Card API bounds (out-of-range index throws Story card index out of range)
        upd_err = script_runner.run_js_hook(hook="input", code="updateStoryCard(99, 'k', 'e'); text;")
        self.assertFalse(upd_err["ok"])
        self.assertIn("Story card index out of range", upd_err["error"])

        rem_err = script_runner.run_js_hook(hook="input", code="removeStoryCard(-1); text;")
        self.assertFalse(rem_err["ok"])
        self.assertIn("Story card index out of range", rem_err["error"])

        # TimeoutExpired & invalid stdout JSON & >8MB stdin rejection
        with mock.patch("script_runner.subprocess.run", side_effect=script_runner.subprocess.TimeoutExpired("node", 8.0)):
            to_res = script_runner.run_js_hook(hook="input", code="text;")
        self.assertFalse(to_res["ok"])
        self.assertIn("timed out", to_res["error"])

        fake_proc = mock.Mock(returncode=0, stdout="{not-json", stderr="")
        with mock.patch("script_runner.subprocess.run", return_value=fake_proc):
            bad_json_res = script_runner.run_js_hook(hook="input", code="text;")
        self.assertFalse(bad_json_res["ok"])
        self.assertIn("Invalid output", bad_json_res["error"])

        # >8MB stdin fails cleanly in Node runner
        huge_res = script_runner.run_js_hook(hook="input", code="text;", text="A" * (8 * 1024 * 1024 + 1024))
        self.assertFalse(huge_res["ok"])


class ScenarioTagsTest(_IsolatedStateMixin):
    def setUp(self) -> None:
        super().setUp()
        harness.ensure_scenarios_dir()
        harness.ensure_stories_dir()

    def test_normalize_and_parse_tags(self) -> None:
        tags = harness.normalize_scenario_tags([
            "#RPG",
            "College Setting",
            "University Setting",
            "Dark Fantasy",
            "dark fantasy",
            "Too Many Words In This Tag",
            "Sci-Fi",
            "Time Loop",
            "Mystery",
            "Isekai",
            "Magic Academy",
            "Extra Tag",
        ])
        self.assertEqual(
            tags,
            ["RPG", "College", "Dark Fantasy", "Sci-Fi", "Time Loop", "Mystery", "Isekai"],
        )

        lib = harness.load_tag_library()
        self.assertIn("Fantasy", lib)
        harness.register_tags_in_library(["Custom Tag"])
        self.assertIn("Custom Tag", harness.load_tag_library())

        parsed = server._parse_llm_tags_response(
            '<think>reasoning</think>\n```json\n["Cyberpunk", "AI", "Neo Noir", "Four Words Too Long"]\n```'
        )
        self.assertEqual(parsed, ["Cyberpunk", "AI", "Neo Noir"])

        parsed_bullets = server._parse_llm_tags_response("- Fantasy\n- Slice of Life\n- RPG")
        self.assertEqual(parsed_bullets, ["Fantasy", "Slice of Life", "RPG"])

    def test_scenario_tags_persistence_and_story_inheritance(self) -> None:
        sc = harness.create_scenario(
            name="Neon Heist",
            opening="You jack into the orbital mainframe.",
            description="A high-stakes cyberpunk infiltration.",
            tags=["Cyberpunk", "Heist", "Sci-Fi"],
            story_cards=[{"title": "ICE", "card_type": "Tech", "keys": "ice", "entry": "Intrusion Countermeasures"}],
        )
        loaded = harness.load_scenario(sc.id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.tags, ["Cyberpunk", "Heist", "Sci-Fi"])

        full_text = server._collect_scenario_text_for_tagging(loaded)
        self.assertIn("Neon Heist", full_text)
        self.assertIn("orbital mainframe", full_text)
        self.assertIn("Intrusion Countermeasures", full_text)

        story = harness.create_story_from_scenario(scenario_id=sc.id)
        self.assertEqual(story.tags, ["Cyberpunk", "Heist", "Sci-Fi"])

    def test_import_and_auto_tags_endpoints(self) -> None:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        t.start()
        orig_oneshot = server._call_llm_oneshot
        orig_ctx = server.get_effective_max_context
        try:
            server.get_effective_max_context = lambda: 32768
            server._call_llm_oneshot = lambda sys_p, user_p, max_tokens=200, timeout=60: (
                '["Dark Fantasy", "RPG", "Dungeon Crawl", "Too Many Words Should Skip"]'
            )

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                body = json.dumps({
                    "data": {
                        "title": "Crypt of Ash",
                        "description": "Explore a cursed underground necropolis.",
                        "prompt": "You descend the moss-covered steps.",
                    }
                })
                conn.request("POST", "/api/scenarios/import", body=body, headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 201)
                sc_id = data["scenario"]["id"]
                deadline = time.monotonic() + 2.0
                persisted_tags = []
                while time.monotonic() < deadline:
                    loaded = harness.load_scenario(sc_id)
                    if loaded and loaded.tags:
                        persisted_tags = loaded.tags
                        break
                    time.sleep(0.02)
                self.assertEqual(persisted_tags, ["Dark Fantasy", "RPG", "Dungeon Crawl"])

                # Regenerate tags via /auto-tags endpoint
                server._call_llm_oneshot = lambda sys_p, user_p, max_tokens=200, timeout=60: '["Necromancy", "Survival"]'
                conn.request("POST", f"/api/scenarios/{sc_id}/auto-tags", body="{}", headers={"Content-Type": "application/json"})
                resp2 = conn.getresponse()
                data2 = json.loads(resp2.read().decode("utf-8"))
                self.assertEqual(resp2.status, 200)
                self.assertEqual(data2["tags"], ["Necromancy", "Survival"])
                self.assertEqual(data2["scenario"]["tags"], ["Necromancy", "Survival"])
            finally:
                conn.close()
        finally:
            server._call_llm_oneshot = orig_oneshot
            server.get_effective_max_context = orig_ctx
            httpd.shutdown()
            httpd.server_close()


class QuickWinsTests(_IsolatedStateMixin):
    def setUp(self):
        super().setUp()
        harness.SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

    def test_context_script_recent_story_marker_and_wholesale_flag(self):
        story = harness.Story(
            id="qw_ctx_marker",
            title="Marker Test",
            plot_essentials="You are a ranger.",
            segments=[
                harness.Segment(id="s1", kind="opening", text="Old opening scene. " * 20),
                harness.Segment(id="s2", kind="ai", text="Middle narration. " * 20),
                harness.Segment(id="s3", kind="do", text="> You draw your silver blade."),
            ],
            builtin_script={
                "enabled": True,
                "library": "",
                "input": "",
                "context": (
                    "const modifier = (text) => {\n"
                    "  const idx = text.indexOf('Recent Story:\\n');\n"
                    "  if (idx === -1) return { text: 'MISSING_MARKER' };\n"
                    "  const head = text.slice(0, idx);\n"
                    "  const body = text.slice(idx + 'Recent Story:\\n'.length);\n"
                    "  return { text: head + '[BRAIN]\\n\\nRecent Story:\\n' + body.slice(200) };\n"
                    "};\n"
                    "modifier(text);\n"
                ),
                "output": "",
            },
        )
        plan = harness.build_context_plan(story, apply_context_scripts=True)
        self.assertFalse(plan["replaced_wholesale"])
        joined = "\n".join(m["content"] for m in plan["messages"])
        self.assertIn("[BRAIN]", joined)
        self.assertIn("You draw your silver blade.", joined)
        self.assertNotIn("MISSING_MARKER", joined)

        # Wholesale replacement sets replaced_wholesale=True and drops system prompt (including Response Budget)
        story.builtin_script["context"] = "const modifier = (text) => ({ text: 'META_CARD_PROMPT' }); modifier(text);"
        plan_w = harness.build_context_plan(story, apply_context_scripts=True)
        self.assertTrue(plan_w["replaced_wholesale"])
        self.assertEqual(plan_w["messages"], [{"role": "user", "content": "META_CARD_PROMPT"}])

    def test_validate_llm_url_rejects_private_ipv6_ranges(self):
        for url in (
            "http://[fc00::1]/v1",
            "http://[fd00:ec2::254]/v1",
            "http://[64:ff9b::169.254.169.254]/v1",
            "http://[64:ff9b:1::1]/v1",
            "http://[2002:a9fe:a9fe::1]/v1",
            "http://[2001:0::1]/v1",
            "http://[::169.254.169.254]/v1",
            "http://[::ffff:0.0.0.1]/v1",
            "http://0.0.0.1/v1",
            "http://metadata.google.internal./computeMetadata/v1/",
            "http://metadata.azure.internal./metadata/instance",
        ):
            with self.assertRaises(ValueError, msg=url):
                harness.validate_llm_url(url)

        # IPv6 loopback remains permitted for local LLM servers
        self.assertEqual(harness.validate_llm_url("http://[::1]:8080/v1"), "http://[::1]:8080/v1")

        # require_dns=True fails closed on unresolvable hostnames
        with mock.patch("socket.getaddrinfo", side_effect=OSError("NXDOMAIN")):
            with self.assertRaises(ValueError):
                harness.validate_llm_url("http://nonexistent.invalid/v1", require_dns=True)

        # _SAFE_URL_OPENER explicitly disables ambient HTTP(S)_PROXY bypass
        proxy_handlers = [
            h for h in server._SAFE_URL_OPENER.handlers if isinstance(h, urllib.request.ProxyHandler)
        ]
        self.assertEqual(proxy_handlers, [])
        self.assertNotIn("http", server._SAFE_URL_OPENER.handle_open.get("proxy", []))

        # _read_bounded_bytes rejects oversized upstream bodies
        class _BigResp:
            def read(self, n: int = -1) -> bytes:
                return b"x" * (n if n > 0 else 2048)

        with self.assertRaises(ValueError):
            server._read_bounded_bytes(_BigResp(), max_bytes=128)

    def test_oneshot_llm_call_uses_safe_urlopen(self):
        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def read(self, _n: int = -1):
                return b'{"choices": [{"message": {"content": "safe response"}}]}'

        with mock.patch.object(server, "_safe_urlopen", return_value=FakeResponse()) as safe_open:
            with mock.patch.object(
                urllib.request,
                "urlopen",
                side_effect=AssertionError("raw urlopen bypassed the safety wrapper"),
            ):
                self.assertEqual(server._call_llm_oneshot("system", "user"), "safe response")
        self.assertGreaterEqual(safe_open.call_count, 1)
        self.assertTrue(any(call.kwargs.get("timeout") == 60 for call in safe_open.call_args_list))

    def test_connect_pinned_host_pins_validated_ip_and_blocks_unsafe(self):
        seen_addrs: list[tuple[str, int]] = []

        def fake_create_conn(addr, timeout, source_address):
            seen_addrs.append(addr)
            return object()

        with mock.patch.object(
            harness.socket,
            "getaddrinfo",
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))],
        ) as gai:
            sock = server._connect_pinned_host("example.com", 443, 5.0, None, fake_create_conn)
        self.assertIsNotNone(sock)
        self.assertEqual(gai.call_count, 1)
        self.assertEqual(seen_addrs, [("93.184.216.34", 443)])

        for unsafe_ip in ("169.254.169.254", "fd00:ec2::254"):
            family = socket.AF_INET6 if ":" in unsafe_ip else socket.AF_INET
            with mock.patch.object(
                harness.socket,
                "getaddrinfo",
                return_value=[(family, socket.SOCK_STREAM, 6, "", (unsafe_ip, 0))],
            ):
                with self.assertRaises(urllib.error.URLError, msg=unsafe_ip):
                    server._connect_pinned_host("rebind.example", 80, 5.0, None, fake_create_conn)

    def test_context_script_memory_cards_and_no_recent_story_leak(self):
        # Issue #24: context hook mutations take effect on current turn; no Recent Story:\n leak
        story = harness.Story(
            id="ctx_timing",
            title="Context Timing",
            segments=[
                harness.Segment(id="s1", kind="opening", text="You enter the obsidian library."),
                harness.Segment(id="s2", kind="ai", text="An ancient owl watches you."),
                harness.Segment(id="s3", kind="do", text="You inspect the owl."),
            ],
            builtin_script={
                "enabled": True,
                "context": (
                    "state.memory.frontMemory = 'FRONT_INJECT'; "
                    "state.memory.authorsNote = 'AN_INJECT'; "
                    "state.memory.context = 'PLOT_INJECT'; "
                    "addStoryCard('owl', 'Owls guard secret doors.', 'Lore', 'Owl'); "
                    "text = 'LORE_PREFIX\\n' + text;"
                ),
            },
        )
        plan = harness.build_context_plan(story, apply_context_scripts=True)
        self.assertFalse(plan["replaced_wholesale"])
        self.assertEqual([m["role"] for m in plan["messages"]], ["system", "user", "assistant", "user"])
        self.assertIn("PLOT_INJECT", plan["messages"][0]["content"])
        self.assertIn("FRONT_INJECT", plan["messages"][-1]["content"])
        self.assertIn("AN_INJECT", plan["messages"][-1]["content"])
        self.assertIn("Owls guard secret doors.", plan["messages"][-1]["content"])
        self.assertNotIn("Recent Story:\n", plan["messages"][1]["content"])

    def test_token_budgeting_thinking_reserve_instructions_floor_and_script_trim(self):
        # Issue #25: thinking_max_tokens subtracted, AI Instructions preserved, huge script output trimmed
        story = harness.Story(
            id="tok_budget",
            title="Token Budget",
            ai_instructions="CRITICAL_GM_RULES: Always stay in character.",
            settings=harness.StorySettings(
                context_length=512,
                max_tokens=100,
                enable_thinking=True,
                reasoning_effort="medium",
                thinking_max_tokens=150,
            ),
            script_state={"memory": {"frontMemory": "F " * 400}},
            segments=[harness.Segment(id="s1", kind="opening", text="A short opening.")],
            builtin_script={
                "enabled": True,
                "context": "text = text + '\\n' + 'X '.repeat(1200);",
            },
        )
        plan = harness.build_context_plan(story, apply_context_scripts=True, thinking_active=True)
        self.assertIn("CRITICAL_GM_RULES", plan["messages"][0]["content"])
        total_toks = sum(harness.estimate_tokens(m["content"]) for m in plan["messages"])
        # Must fit within ctx_limit - max_tokens - thinking_max_tokens (overhead also subtracted)
        self.assertLessEqual(total_toks, plan["context_limit"] - 100 - 150)

    def test_js_script_runner_hardening_and_failed_hook_isolation(self):
        # Issue #26: trailing expressions don't clobber text; isPinned synced; sparse holes, null memory, circular refs safe
        res = script_runner.run_js_hook(
            hook="input",
            code=(
                "state.last = 'not_text'; "
                "state.memory = null; "
                "state.self = state; "
                "storyCards[0].isPinned = true; "
                "storyCards[0].useForCharacterCreation = true; "
                "delete storyCards[1]; "
                "history[0];"
            ),
            text="original player text",
            state={},
            history=[{"text": "old turn", "type": "do", "rawText": "old turn"}],
            story_cards=[
                {"id": "c1", "keys": "k1", "entry": "e1", "is_pinned": False, "use_for_character_creation": False},
                {"id": "c2", "keys": "k2", "entry": "e2"},
            ],
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["text"], "original player text")
        self.assertEqual(len(res["storyCards"]), 1)
        self.assertTrue(res["storyCards"][0]["is_pinned"])
        self.assertTrue(res["storyCards"][0]["use_for_character_creation"])
        self.assertEqual(res["state"]["self"], "[Circular]")

        # Failed hook must NOT persist half-mutated state/storyCards/quests onto Story
        story = harness.Story(
            id="js_fail_iso",
            title="Fail Iso",
            script_state={"good": 1},
            quests=["Find key"],
            builtin_script={
                "enabled": True,
                "input": "state.good = 999; quests.push('bad'); throw new Error('boom');",
            },
        )
        out = harness.run_story_scripts(story, "input", "hello")
        self.assertEqual(out["text"], "hello")
        self.assertEqual(story.script_state, {"good": 1})
        self.assertEqual(story.quests, ["Find key"])

    def test_undo_redo_and_segment_deletion_sync_memories_and_script_state(self):
        # Issue #27: undo/redo restores memories, counters, script_state; delete_segment_by_id remaps memory indices
        story = harness.Story(
            id="undo_mem",
            title="Undo Mem",
            segments=[
                harness.Segment(id="s0", kind="opening", text="Zero"),
                harness.Segment(id="s1", kind="do", text="One"),
                harness.Segment(id="s2", kind="ai", text="Two"),
                harness.Segment(id="s3", kind="do", text="Three"),
            ],
            memories=[
                harness.MemoryItem(id="m1", text="Early mem", start_idx=0, end_idx=2),
                harness.MemoryItem(id="m2", text="Late mem", start_idx=2, end_idx=4),
            ],
            last_summarized_count=4,
            last_memory_bank_count=4,
            script_state={"turn": 3},
        )
        harness.push_undo_snapshot(story)
        story.segments.pop()
        story.script_state["turn"] = 2
        harness._sync_memory_bounds(story)
        self.assertEqual(len(story.memories), 1)

        # Undo restores m2, counters, and script_state
        self.assertTrue(harness.undo_story(story))
        self.assertEqual(len(story.memories), 2)
        self.assertEqual(story.last_memory_bank_count, 4)
        self.assertEqual(story.script_state["turn"], 3)

        # Redo restores post-pop state, then Undo again restores m2 cleanly
        self.assertTrue(harness.redo_story(story))
        self.assertEqual(len(story.memories), 1)
        self.assertTrue(harness.undo_story(story))
        self.assertEqual(len(story.memories), 2)

        # Deleting s1 (idx=1) remaps m1 (0..1) and shifts m2 (1..3) and decrements counters
        self.assertTrue(harness.delete_segment_by_id(story, "s1"))
        self.assertEqual([s.id for s in story.segments], ["s0", "s2", "s3"])
        self.assertEqual((story.memories[0].start_idx, story.memories[0].end_idx), (0, 1))
        self.assertEqual((story.memories[1].start_idx, story.memories[1].end_idx), (1, 3))
        self.assertEqual(story.last_summarized_count, 3)
        self.assertEqual(story.last_memory_bank_count, 3)

    def test_response_budget_in_system_prompt(self):
        story = harness.Story(
            id="qw_budget",
            title="Budget Test",
            segments=[harness.Segment(id="s1", kind="opening", text="A quiet tavern.")],
            settings=harness.StorySettings(
                max_tokens=200,
                reasoning_effort="medium",
                thinking_max_tokens=512,
                raw_model_output=False,
            ),
        )
        plan = harness.build_context_plan(story, thinking_active=True)
        sys_msg = plan["messages"][0]["content"]
        self.assertIn("## Response Budget", sys_msg)
        self.assertIn("~200 tokens (~150 words)", sys_msg)
        self.assertIn("Thinking limit: ~512 tokens.", sys_msg)

        story.settings.thinking_max_tokens = None
        plan_unlim = harness.build_context_plan(story, thinking_active=True)
        self.assertIn("Thinking limit: ~1024 tokens.", plan_unlim["messages"][0]["content"])
        self.assertNotIn("unlimited", plan_unlim["messages"][0]["content"].lower())

        plan_off = harness.build_context_plan(story, thinking_active=False)
        self.assertNotIn("Thinking limit:", plan_off["messages"][0]["content"])

        story.settings.raw_model_output = True
        plan_raw = harness.build_context_plan(story, thinking_active=True)
        self.assertNotIn("## Response Budget", plan_raw["messages"][0]["content"])

    def test_tune_auto_cards_defaults_and_reconcile_community_scripts(self):
        sample_lib = (
            "DEFAULT_CARD_CREATION_COOLDOWN: 40\n"
            "DEFAULT_DETECT_TITLES_FROM_INPUTS: false\n"
            "DEFAULT_NEW_CARDS_DO_MEMORY_UPDATES: false\n"
            "IS_AC_ENABLED_BY_DEFAULT: false\n"
        )
        tuned = harness._tune_auto_cards_defaults(sample_lib)
        self.assertIn("DEFAULT_CARD_CREATION_COOLDOWN: 12", tuned)
        self.assertIn("DEFAULT_DETECT_TITLES_FROM_INPUTS: true", tuned)
        self.assertIn("DEFAULT_NEW_CARDS_DO_MEMORY_UPDATES: true", tuned)

        # Seed local base community-inner-self script so reconciliation builds combo offline
        harness.save_script(
            harness.Script(
                id="community-inner-self",
                name="Inner Self",
                library=sample_lib,
            )
        )
        reconciled = harness.reconcile_community_scripts([
            {"script_id": "custom-1", "enabled": True},
            {"script_id": "community-inner-self", "enabled": True},
            {"script_id": "community-auto-cards", "enabled": True},
        ])
        self.assertEqual(
            reconciled,
            [
                {"script_id": "custom-1", "enabled": True},
                {"script_id": "community-inner-self-ac", "enabled": True},
            ],
        )
        combo = harness.load_script("community-inner-self-ac")
        self.assertIsNotNone(combo)
        self.assertIn("IS_AC_ENABLED_BY_DEFAULT: true", combo.library)
        self.assertIn("DEFAULT_CARD_CREATION_COOLDOWN: 12", combo.library)

    def test_clear_llm_caches_clears_all_six_caches(self):
        url = "http://127.0.0.1:9999"
        with server._llm_cache_lock:
            server._detected_llama_urls.add(url)
            server._discovered_models_cache[url] = ["m1"]
            server._discovered_max_ctx_cache[url] = 8192
            server._discovered_model_max_ctx[url] = {"m1": 8192}
            server._discovered_thinking_levels_cache[url] = ["off", "high"]
            server._discovered_model_thinking_cache[url] = {"m1": "effort"}

        server._clear_llm_caches(url)
        with server._llm_cache_lock:
            self.assertNotIn(url, server._detected_llama_urls)
            self.assertNotIn(url, server._discovered_models_cache)
            self.assertNotIn(url, server._discovered_max_ctx_cache)
            self.assertNotIn(url, server._discovered_model_max_ctx)
            self.assertNotIn(url, server._discovered_thinking_levels_cache)
            self.assertNotIn(url, server._discovered_model_thinking_cache)

    def test_format_player_text_and_token_helpers(self):
        # \bme\b rewritten outside quotes, preserved inside quotes
        self.assertEqual(
            harness.format_player_text("do", 'tell him to follow me and say "Give me my sword"'),
            'You tell him to follow you and say "Give me my sword"',
        )
        # Third-person "I'm ready" converts contraction cleanly instead of leaving "'m ready"
        self.assertEqual(
            harness.format_player_text("do", "I'm ready to fight", third_person=True, character_name="Kael"),
            "Kael is ready to fight.",
        )
        # Multi-quote "say" preserves internal quotes
        self.assertEqual(
            harness.format_player_text("say", '"Wait," she whispers, "stop!"'),
            'You say, ""Wait," she whispers, "stop!""',
        )
        # Single outer quotes still stripped
        self.assertEqual(
            harness.format_player_text("say", '"Hello there"'),
            'You say, "Hello there"',
        )
        # Non-ASCII/CJK token estimation and word-boundary trimming
        cjk = "東京タワーの展望台"
        self.assertGreaterEqual(harness.estimate_tokens(cjk), len(cjk))
        trimmed = harness._trim_to_token_budget("alpha beta gamma delta epsilon zeta", 4)
        self.assertLessEqual(harness.estimate_tokens(trimmed), 4)
        self.assertFalse(trimmed.endswith("epsil"))

    def test_text_presets_and_pinned_card_import(self):
        # 1. remove_repeated_leading_sentences preserves paragraph breaks (\n\n)
        cleaned, removed = harness.remove_repeated_leading_sentences(
            "You step into the hall.\n\nA cold draft sweeps past.\n\nShadows stir.",
            ["You step into the hall."],
        )
        self.assertEqual(removed, ["You step into the hall."])
        self.assertEqual(cleaned, "A cold draft sweeps past.\n\nShadows stir.")

        # 2. format_player_text with unbalanced quotes
        self.assertEqual(
            harness.format_player_text("say", '"Hold on'),
            'You say, ""Hold on"',
        )

        # 3. save_endpoint_config presets: save_preset_name, activate_preset_id, delete_preset_id, clear_api_key
        saved1 = harness.save_endpoint_config({
            "llm_url": "https://api.example.com/v1",
            "model": "model-1",
            "provider_type": "openai_compat",
            "api_key": "sk-secret-1",
            "save_preset_name": "Cloud Preset",
        })
        self.assertEqual(len(saved1["presets"]), 1)
        preset_id = saved1["presets"][0]["id"]
        self.assertEqual(saved1["presets"][0]["name"], "Cloud Preset")

        saved2 = harness.save_endpoint_config({
            "llm_url": "http://127.0.0.1:8080",
            "model": "local-model",
            "provider_type": "llama_cpp",
            "clear_api_key": True,
        })
        self.assertEqual(saved2["api_key"], "")

        activated = harness.save_endpoint_config({"activate_preset_id": preset_id})
        self.assertEqual(activated["llm_url"], "https://api.example.com/v1")
        self.assertEqual(activated["model"], "model-1")
        self.assertEqual(activated["api_key"], "sk-secret-1")

        deleted = harness.save_endpoint_config({"delete_preset_id": preset_id})
        self.assertEqual(deleted["presets"], [])

        # 4. Pinned-card import without keys preserves card
        imported_sc = harness.import_aidungeon_json({
            "details": {"title": "Pinned Test", "type": "simple"},
            "scenario": {
                "storyCards": [
                    {"id": "p1", "title": "World Rule", "type": "World", "keys": "", "value": "Gravity is halved.", "isPinned": True}
                ]
            },
        })
        self.assertEqual(len(imported_sc.story_cards), 1)
        self.assertTrue(imported_sc.story_cards[0].is_pinned)
        self.assertEqual(imported_sc.story_cards[0].keys, "")

    def test_persistence_corrupt_json_null_fields_and_safe_id(self):
        # 1. _safe_id rejects empty/punctuation/path-traversal inputs (#1)
        for bad in ("", "   ", "!!!", "..//..", "@#$%", "../etc"):
            with self.assertRaises(ValueError):
                harness._safe_id(bad)

        # 2. Corrupt JSON handling in load_*, list_*, and _read_settings_doc
        harness.ensure_stories_dir()
        harness.ensure_scenarios_dir()
        harness.ensure_scripts_dir()
        conn = harness.db._connect(harness.DB_PATH)
        try:
            conn.execute(
                "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, ?, ?, ?, ?)",
                ("corrupt_story", "Bad", 0, "", 0.0, "{bad json"),
            )
            conn.execute(
                "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, ?, ?, ?, ?)",
                ("array_story", "BadArr", 0, "", 0.0, "[]"),
            )
            conn.execute(
                "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, ?, ?, ?, ?)",
                ("null_story", "BadNull", 0, "", 0.0, "null"),
            )
            conn.execute(
                "INSERT INTO scenarios (id, name, scenario_type, created_at, updated_at, data) VALUES (?, ?, ?, ?, ?, ?)",
                ("corrupt_sc", "Bad", "story", 0.0, 0.0, "{bad json"),
            )
            conn.execute(
                "INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)",
                ("settings", "{bad json"),
            )
            conn.commit()
        finally:
            conn.close()
        (harness.SCRIPTS_DIR / "corrupt_script.json").write_text("{bad json", encoding="utf-8")

        self.assertIsNone(harness.load_story("corrupt_story"))
        self.assertIsNone(harness.load_story("array_story"))
        self.assertIsNone(harness.load_story("null_story"))
        self.assertIsNone(harness.load_scenario("corrupt_sc"))
        self.assertIsNone(harness.load_script("corrupt_script"))
        bad_story_ids = {"corrupt_story", "array_story", "null_story"}
        self.assertEqual([s["id"] for s in harness.list_stories() if s["id"] in bad_story_ids], [])
        self.assertEqual([s["id"] for s in harness.list_scenarios() if s["id"] == "corrupt_sc"], [])
        self.assertEqual([s["id"] for s in harness.list_scripts() if s["id"] == "corrupt_script"], [])
        self.assertEqual(harness._read_settings_doc(), {})

        # 3. Explicit null fields in from_dict
        seg = harness.Segment.from_dict({"id": None, "kind": None, "text": None, "variants": None, "variant_idx": None})
        self.assertEqual(seg.kind, "story")
        self.assertEqual(seg.text, "")
        card = harness.StoryCard.from_dict({"id": None, "title": None, "keys": None, "entry": None, "is_pinned": None})
        self.assertEqual(card.title, "Untitled Card")
        self.assertFalse(card.is_pinned)
        cfg = harness.StorySettings.from_dict({"temperature": None, "max_tokens": None, "context_length": None, "reasoning_effort": None})
        self.assertGreater(cfg.max_tokens, 0)
        self.assertGreater(cfg.context_length, 0)
        st = harness.Story.from_dict({"id": "null_st", "title": None, "segments": None, "story_cards": None, "memories": None, "settings": None})
        self.assertEqual(st.segments, [])
        self.assertEqual(st.story_cards, [])
        sc = harness.Scenario.from_dict({"id": "null_sc", "name": None, "tags": None, "choices": None, "story_cards": None})
        self.assertEqual(sc.tags, [])
        self.assertEqual(sc.choices, [])

        # 4. Concurrent file writes across threads produce valid JSON without corruption
        errors = []
        sc_obj = harness.Scenario(id="conc_sc", name="Concurrent", opening="Start.")
        st_obj = harness.Story(id="conc_st", title="Concurrent")

        def write_worker(idx: int):
            try:
                sc_obj.description = f"desc-{idx}"
                harness.save_scenario(sc_obj)
                st_obj.story_summary = f"sum-{idx}"
                harness.save_story(st_obj)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=write_worker, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)
        self.assertEqual(errors, [])
        self.assertIsNotNone(harness.load_scenario("conc_sc"))
        self.assertIsNotNone(harness.load_story("conc_st"))

    def test_character_creator_quickstart_and_mc_script_reconcile(self):
        cc_sc = harness.create_scenario(
            name="Quickstart Hero",
            scenario_type="character_creator",
            opening="Welcome ${character.name} (${character.gender}) to the Realm.",
            story_cards=[
                {"id": "c1", "title": "Knight", "card_type": "Class", "keys": "knight", "entry": "Armored warrior.", "use_for_character_creation": True},
            ],
        )
        cc_story = harness.create_story_from_scenario(cc_sc.id, quickstart=True)
        self.assertNotIn("${character.name}", cc_story.world_description)
        self.assertNotIn("${character.gender}", cc_story.world_description)
        self.assertTrue(cc_story.character_name)

        orig_fetch = harness._fetch_community_source

        def fake_fetch(raw_base, filename, timeout=20, expected_sha256=None):
            if "Inner-Self" in raw_base:
                return "const MainSettings = { InnerSelf: { IS_AC_ENABLED_BY_DEFAULT: false } };" if filename == "library.js" else "text;"
            return "text;"

        harness._fetch_community_source = fake_fetch
        try:
            extra_scripts = [harness.create_script(name=f"Extra {i}", input_code="text;") for i in range(11)]
            mc_sc = harness.create_scenario(
                name="MC Merge",
                scenario_type="multiple_choice",
                story_cards=[
                    {"id": "parent_card", "title": "Parent", "keys": "parent", "entry": "Inherited parent lore."},
                ],
                choices=[
                    {
                        "id": "branch1",
                        "label": "Branch One",
                        "opening": "Opening branch.",
                        "story_cards": [
                            {"id": "child_card", "title": "Child", "keys": "child", "entry": "Child lore."},
                        ],
                        "attached_scripts": [
                            {"script_id": "community-inner-self", "enabled": True},
                            *[{"script_id": s.id, "enabled": True} for s in extra_scripts],
                        ],
                    }
                ],
            )
            mc_story = harness.create_story_from_scenario(
                mc_sc.id, choice_id="branch1", enable_auto_cards=True
            )
            card_ids = [c.id for c in mc_story.story_cards]
            self.assertIn("parent_card", card_ids)
            self.assertIn("child_card", card_ids)
            self.assertLessEqual(len(mc_story.attached_scripts), 10)
            comm_ids = [s["script_id"] for s in mc_story.attached_scripts if s["script_id"].startswith("community-")]
            self.assertEqual(comm_ids, ["community-inner-self-ac"])
        finally:
            harness._fetch_community_source = orig_fetch

    def test_settings_presets_cap_and_scenario_seeding(self):
        harness._write_settings_doc({"custom_flag": "keep-me", "endpoint": {"llm_url": "http://127.0.0.1:8080"}})
        harness.save_default_settings(harness.StorySettings(temperature=0.77))
        raw_doc = harness._read_settings_doc()
        self.assertEqual(raw_doc.get("custom_flag"), "keep-me")
        self.assertEqual(raw_doc.get("temperature"), 0.77)

        for i in range(22):
            harness.save_endpoint_config({
                "llm_url": "http://127.0.0.1:8080",
                "save_preset_name": f"Preset {i}",
            })
        loaded_ep = harness.load_endpoint_config()
        self.assertEqual(len(loaded_ep["presets"]), 20)
        self.assertEqual(loaded_ep["presets"][-1]["name"], "Preset 21")

        for sc in harness.list_scenarios():
            harness.delete_scenario(sc["id"])
        conn = harness.db._connect(harness.DB_PATH)
        try:
            conn.execute("DELETE FROM kv WHERE key = ?", ("scenarios_seeded",))
            conn.commit()
        finally:
            conn.close()
        harness.save_scenario(harness.Scenario(id="imported_first", name="Imported", opening="Hello"))
        harness.ensure_scenarios_dir()
        self.assertEqual(harness.db.get_kv(harness.DB_PATH, "scenarios_seeded"), "1")
        self.assertIsNotNone(harness.load_scenario("tavern"))
        harness.delete_scenario("tavern")
        harness.ensure_scenarios_dir()
        self.assertIsNone(harness.load_scenario("tavern"))


class TestMediumBatch1(_IsolatedStateMixin):
    def test_28_thinking_on_and_partial_settings_merge(self):
        self.assertEqual(harness.normalize_reasoning_effort("on"), "on")
        s = harness.StorySettings(reasoning_effort="off", enable_thinking=False)
        s2 = harness.merge_story_settings(s, {"enable_thinking": True})
        self.assertEqual(s2.reasoning_effort, "medium")
        self.assertTrue(s2.enable_thinking)

        s3 = harness.merge_story_settings(
            harness.StorySettings(reasoning_effort="high", enable_thinking=True),
            {"enable_thinking": False},
        )
        self.assertEqual(s3.reasoning_effort, "off")
        self.assertFalse(s3.enable_thinking)

        s4 = harness.merge_story_settings(s, {"reasoning_effort": "on"})
        self.assertEqual(s4.reasoning_effort, "on")
        self.assertTrue(s4.enable_thinking)

        llama_cfg = {"llm_url": "http://127.0.0.1:8080", "model": "qwen3"}
        p_llama = server._build_chat_payload(
            llama_cfg, [{"role": "user", "content": "hi"}], stream=False,
            enable_thinking=True, reasoning_effort="on",
        )
        self.assertEqual(p_llama["chat_template_kwargs"], {"enable_thinking": True})
        self.assertNotIn("reasoning_effort", p_llama)

        or_cfg = {"llm_url": "https://openrouter.ai/api/v1", "api_key": "k", "model": "qwen/qwen3"}
        p_or = server._build_chat_payload(
            or_cfg, [{"role": "user", "content": "hi"}], stream=False,
            enable_thinking=True, reasoning_effort="on",
        )
        self.assertEqual(p_or["reasoning"], {"enabled": True})

        gen_cfg = {"llm_url": "https://example.com/v1", "api_key": "k", "model": "custom-toggle"}
        p_gen = server._build_chat_payload(
            gen_cfg, [{"role": "user", "content": "hi"}], stream=False,
            enable_thinking=True, reasoning_effort="on",
        )
        self.assertTrue(p_gen.get("enable_thinking"))
        self.assertNotIn("reasoning_effort", p_gen)

    def test_29_openai_reasoning_params_and_bounded_thinking(self):
        oai_cfg = {"llm_url": "https://api.openai.com/v1", "api_key": "sk-test", "model": "o3-mini"}
        p = server._build_chat_payload(
            oai_cfg, [{"role": "user", "content": "hi"}], stream=False,
            temperature=0.8, top_p=0.9, presence_penalty=0.5, frequency_penalty=0.5,
            max_tokens=300, enable_thinking=True, reasoning_effort="medium",
        )
        self.assertNotIn("temperature", p)
        self.assertNotIn("top_p", p)
        self.assertNotIn("presence_penalty", p)
        self.assertNotIn("frequency_penalty", p)
        self.assertIn("max_completion_tokens", p)
        self.assertGreater(p["max_completion_tokens"], 300)

        # Bounded max_tokens and cumulative-char client cutoff during thinking_on
        captured_payloads = []
        st = harness.Story(
            id="m29",
            title="M29",
            segments=[harness.Segment(id="s1", kind="ai", text="Start.")],
            settings=harness.StorySettings(
                reasoning_effort="medium",
                enable_thinking=True,
                thinking_max_tokens=None,
                max_tokens=10,
            ),
        )
        harness.save_story(st)

        # 10 chunks of 12 chars each = 120 chars (~30 tokens); max_tokens=10 (~40 chars) should stop at 4th chunk
        chunks = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "abcdefghijkl"}}]})}\n\n'.encode()
            for _ in range(10)
        ] + [b"data: [DONE]\n\n"]

        def _fake_urlopen(req, timeout=180):
            captured_payloads.append(json.loads(req.data.decode()))
            return _FakeStreamResp(chunks)

        job = server._GenerationJob("m29")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", side_effect=_fake_urlopen):
            server._run_generation_job(
                job=job, story=st, messages=[{"role": "user", "content": "Go"}],
                settings=st.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        self.assertEqual(len(captured_payloads), 1)
        self.assertIsInstance(captured_payloads[0].get("max_tokens"), int)
        self.assertGreater(captured_payloads[0]["max_tokens"], 10)
        updated = harness.load_story("m29")
        self.assertEqual(len(updated.segments), 2)
        # Stopped at ~40 chars (4 chunks = 48 chars), not 10 chunks (120 chars)
        self.assertLessEqual(len(updated.segments[-1].text), 52)

    def test_30_memory_maintenance_race_pending_and_trim(self):
        segs = [harness.Segment(id=f"s{i}", kind="ai", text=f"Event number {i} happened in the valley.") for i in range(15)]
        st = harness.Story(
            id="m30",
            title="M30",
            segments=segs,
            settings=harness.StorySettings(auto_summarize=True, context_length=1024),
        )
        harness.save_story(st)

        def _fake_oneshot(sys_p, user_p, max_tokens=220):
            # Simulate a new segment arriving during the LLM summarization call
            cur = harness.load_story("m30")
            cur.segments.append(harness.Segment(id="s15", kind="ai", text="New segment added mid-call."))
            harness.save_story(cur)
            return "Concise summary of 0..14."

        with mock.patch.object(server, "_call_llm_oneshot", side_effect=_fake_oneshot):
            server._run_memory_maintenance_once("m30")

        after = harness.load_story("m30")
        self.assertEqual(after.story_summary, "Concise summary of 0..14.")
        self.assertEqual(after.last_summarized_count, 15)
        self.assertEqual(len(after.segments), 16)

        # Transcript trimmer enforces ctx_limit
        huge = ["word " * 500 for _ in range(10)]
        trimmed = server._trim_transcript_for_summary(huge, "existing", 1024, response_tokens=220)
        self.assertLess(harness.estimate_tokens(trimmed), 1024)

        # Pending flag re-runs when scheduled while inflight
        calls = []
        def _fake_once(sid):
            calls.append(sid)
            if len(calls) == 1:
                server._schedule_memory_maintenance(sid)

        with mock.patch.object(server, "_run_memory_maintenance_once", side_effect=_fake_once):
            with server._maintenance_lock:
                server._maintenance_inflight.add("m30-pend")
            server._run_memory_maintenance("m30-pend")
        self.assertEqual(len(calls), 2)
        with server._maintenance_lock:
            self.assertNotIn("m30-pend", server._maintenance_inflight)
            self.assertNotIn("m30-pend", server._maintenance_pending)

    def test_31_overlap_trim_and_reconciled_stream(self):
        # 1. No mid-word slicing in _strip_suffix_prefix_overlap
        rem, ov = harness._strip_suffix_prefix_overlap("in their eyes", "She looked in the")
        self.assertEqual(rem, "in their eyes")
        self.assertEqual(ov, "")

        # 2. Curly quotes & brackets preserved in trim_incomplete_sentence
        self.assertEqual(harness.trim_incomplete_sentence('She shouted, "Wait!\u201d'), 'She shouted, "Wait!\u201d')
        self.assertEqual(
            harness.trim_incomplete_sentence('She shouted, "Wait!\u201d Then he ran toward the'),
            'She shouted, "Wait!\u201d',
        )
        self.assertEqual(harness.trim_incomplete_sentence("Done (finally.)"), "Done (finally.)")

        # 3. Single-sentence duplicate stripped in remove_repeated_leading_sentences
        cleaned, removed = harness.remove_repeated_leading_sentences(
            "The dragon roared loudly.", ["The dragon roared loudly."]
        )
        self.assertEqual(cleaned, "")
        self.assertEqual(len(removed), 1)

        # 4. text_replace event emitted when post-processing trims streamed output
        st = harness.Story(
            id="m31",
            title="M31",
            segments=[harness.Segment(id="s1", kind="user", text="Look around.")],
            settings=harness.StorySettings(max_tokens=100),
        )
        harness.save_story(st)

        chunks = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "A complete sentence. Trailing frag"}, "finish_reason": "length"}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]

        job = server._GenerationJob("m31")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks)):
            server._run_generation_job(
                job=job, story=st, messages=[{"role": "user", "content": "Go"}],
                settings=st.settings, user_seg=st.segments[0], retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        ev_names = [ev[0] for ev in job.events]
        self.assertIn("text_replace", ev_names)
        rep_ev = next(ev for ev in job.events if ev[0] == "text_replace")
        self.assertEqual(rep_ev[1]["text"], "A complete sentence.")


class TestMediumBatch2(_IsolatedStateMixin):
    def setUp(self):
        super().setUp()
        self.orig_auto_tag = server._auto_tag_imported_scenario
        server._auto_tag_imported_scenario = lambda sc: sc
        harness.ensure_scenarios_dir()
        self.httpd, self.port, self.thread = _start_http_server(server.RPGRequestHandler)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)
        server._auto_tag_imported_scenario = self.orig_auto_tag
        super().tearDown()

    def _raw_req(self, method, path, raw_body=None, headers=None):
        hdrs = dict(headers or {})
        if raw_body is not None and "Content-Type" not in hdrs:
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=raw_body,
            headers=hdrs,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode("utf-8")

    def test_1_malformed_ids_nondict_json_and_bad_ints(self):
        with self.assertRaises(ValueError):
            harness._safe_id("../etc/passwd")
        with self.assertRaises(ValueError):
            harness._safe_id("bad!id")
        self.assertEqual(harness._safe_id("good_id-123"), "good_id-123")

        for method in ("GET", "PATCH", "DELETE"):
            code, _ = self._raw_req(method, "/api/stories/bad!id", b"{}" if method == "PATCH" else None)
            self.assertEqual(code, 400, f"{method} malformed id should return 400")

        code, body = self._raw_req("POST", "/api/stories", b'["not", "a", "dict"]')
        self.assertEqual(code, 400)
        self.assertIn("object", body.lower())

        code, created_raw = self._raw_req("POST", "/api/stories", json.dumps({"scenario_id": "tavern"}).encode())
        self.assertEqual(code, 201)
        story_id = json.loads(created_raw)["story"]["id"]

        code, _ = self._raw_req(
            "POST", f"/api/stories/{story_id}/retry-cycle", json.dumps({"direction": "nope"}).encode()
        )
        self.assertEqual(code, 400)
        code, _ = self._raw_req(
            "POST", f"/api/stories/{story_id}/retry-cycle", json.dumps({"variant_idx": "xyz"}).encode()
        )
        self.assertEqual(code, 400)

    def test_32_script_hook_edge_cases(self):
        code, created_raw = self._raw_req("POST", "/api/stories", json.dumps({"scenario_id": "tavern"}).encode())
        self.assertEqual(code, 201)
        story_id = json.loads(created_raw)["story"]["id"]

        # 1. Invalid mode with whitespace-only text -> 400
        code, _ = self._raw_req(
            "POST",
            f"/api/stories/{story_id}/generate",
            json.dumps({"mode": "invalid_mode", "text": "   "}).encode(),
        )
        self.assertEqual(code, 400)

        # 2. Non-guide input script returning "" with stop=False aborts generation
        with mock.patch.object(server, "run_story_scripts", return_value={"text": "", "stop": False}), \
             mock.patch.object(server, "_safe_urlopen") as mock_open:
            code, sse = self._raw_req(
                "POST",
                f"/api/stories/{story_id}/generate",
                json.dumps({"mode": "do", "text": "open door"}).encode(),
            )
            self.assertEqual(code, 200)
            self.assertIn("event: done", sse)
            mock_open.assert_not_called()

        # 3. Guide mode input script returning "" clears guide_text (does not fall back to raw_text)
        captured_guide = []
        orig_plan = server.build_context_plan
        def _spy_plan(*args, **kwargs):
            captured_guide.append(kwargs.get("guide_text"))
            return orig_plan(*args, **kwargs)

        chunks = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "Silent room."}}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]

        with mock.patch.object(server, "run_story_scripts", side_effect=[{"text": "", "stop": False}, {"text": "Silent room.", "stop": False}]), \
             mock.patch.object(server, "build_context_plan", side_effect=_spy_plan), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks)):
            code, _ = self._raw_req(
                "POST",
                f"/api/stories/{story_id}/generate",
                json.dumps({"mode": "guide", "text": "secret guide"}).encode(),
            )
            self.assertEqual(code, 200)
        self.assertEqual(captured_guide, [""])

        # 4. Output script setting stop=True prevents appending ai_seg
        before_count = len(harness.load_story(story_id).segments)
        with mock.patch.object(server, "run_story_scripts", return_value={"text": "Blocked.", "stop": True}), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks)):
            code, _ = self._raw_req(
                "POST",
                f"/api/stories/{story_id}/generate",
                json.dumps({}).encode(),
            )
            self.assertEqual(code, 200)
        self.assertEqual(len(harness.load_story(story_id).segments), before_count)

    def test_2_sse_reasoning_and_active_url_error(self):
        st = harness.Story(
            id="m2",
            title="M2",
            segments=[harness.Segment(id="s1", kind="ai", text="Prev.")],
        )
        harness.save_story(st)
        # 1. SSE reasoning_content chunks emit reasoning events and persist on the AI segment
        chunks = [
            f'data: {json.dumps({"choices": [{"delta": {"reasoning_content": "Step 1. "}}]})}\n\n'.encode(),
            f'data: {json.dumps({"choices": [{"delta": {"reasoning": "Step 2."}}]})}\n\n'.encode(),
            f'data: {json.dumps({"choices": [{"delta": {"content": "The door opens."}, "finish_reason": "stop"}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]
        job_ok = server._GenerationJob("m2")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:9999", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks)):
            server._run_generation_job(
                job=job_ok, story=st, messages=[{"role": "user", "content": "Go"}],
                settings=st.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        r_tokens = [ev[1]["token"] for ev in job_ok.events if ev[0] == "reasoning"]
        self.assertEqual("".join(r_tokens), "Step 1. Step 2.")
        saved = harness.load_story("m2")
        self.assertEqual(saved.segments[-1].reasoning, "Step 1. Step 2.")

        # 2. Unreachable endpoint reports active_url in error event
        job = server._GenerationJob("m2")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:9999", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", side_effect=OSError("connection refused")):
            server._run_generation_job(
                job=job, story=saved, messages=[{"role": "user", "content": "Go"}],
                settings=saved.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        err_ev = next(ev for ev in job.events if ev[0] == "error")
        self.assertIn("127.0.0.1:9999", err_ev[1]["message"])

    def test_3_url_import_concurrency_limit_and_pgkill(self):
        # 1. Semaphore returns 429 when all slots are busy
        acquired = 0
        while server._url_import_semaphore.acquire(blocking=False):
            acquired += 1
        try:
            code, _ = self._raw_req(
                "POST", "/api/scenarios/import-url", json.dumps({"url": "https://play.aidungeon.com/scenario/abc/test"}).encode()
            )
            self.assertEqual(code, 429)
        finally:
            for _ in range(acquired):
                server._url_import_semaphore.release()

        # 2. Timeout kills process group via os.killpg
        fake_proc = mock.MagicMock()
        fake_proc.pid = 424242
        fake_proc.communicate.side_effect = subprocess.TimeoutExpired(cmd=["node"], timeout=1)
        fake_proc.wait.return_value = 0
        with mock.patch.object(harness.subprocess, "Popen", return_value=fake_proc) as mock_popen, \
             mock.patch.object(harness.os, "killpg") as mock_killpg:
            with self.assertRaises(RuntimeError):
                harness.fetch_aidungeon_url_payload("abc123", timeout=1)
            self.assertTrue(mock_popen.call_args.kwargs.get("start_new_session"))
            mock_killpg.assert_called_with(424242, harness.signal.SIGTERM)


class TestMediumBatch3(_IsolatedStateMixin):
    def test_4_import_aidungeon_json_and_placeholders_fidelity(self):
        self.assertEqual(
            harness.apply_placeholders("Hi ${a} ${b} ${c}", {"a": None, "b": "", "c": "Aria"}),
            "Hi ${a} ${b} Aria",
        )
        # Nested inside-out template resolution (AI Dungeon live-card pattern)
        surname_q = "Card|Surname:_|Name:_"
        name_q = f"Card|Surname:${{{surname_q}}}|Name:_"
        name_q_resolved = "Card|Surname:Narukami|Name:_"
        self.assertEqual(
            harness.apply_placeholders(
                f"You are ${{{surname_q}}} ${{{name_q}}}.",
                {surname_q: "Narukami", name_q_resolved: "Yu"},
            ),
            "You are Narukami Yu.",
        )
        # Cycle guard terminates cleanly
        self.assertIn(
            harness.apply_placeholders("${x}", {"x": "${y}", "y": "${x}"}),
            ("${x}", "${y}"),
        )
        raw = {
            "adventure": {
                "title": "Echoes",
                "description": "A tale of ${hero}.",
                "characterName": "Kael",
                "storyCards": [
                    {
                        "title": "Companion",
                        "keys": "ally",
                        "entry": "Loyal to ${hero}.",
                        "description": "Notes for ${hero}.",
                        "type": "character",
                    }
                ],
            },
            "scenario": {
                "choices": [{"id": "c1", "label": "North", "opening": "You walk north, ${hero}."}],
                "builtin_script": {"enabled": True, "input": "text = text;", "context": "", "output": ""},
                "attached_scripts": [{"script_id": "sc1", "enabled": True}],
            },
        }
        sc = harness.import_aidungeon_json(raw)
        self.assertEqual(sc.character_name, "Kael")
        self.assertEqual(sc.builtin_script["input"], "text = text;")
        self.assertEqual(len(sc.attached_scripts), 1)
        self.assertEqual(len(sc.story_cards), 1)
        self.assertEqual(len(sc.choices), 1)

        st = harness.create_story_from_scenario(
            scenario_id=sc.id, choice_id="c1", placeholder_answers={"hero": "Lyra"}
        )
        self.assertEqual(st.description, "A tale of Lyra.")
        self.assertEqual(st.story_cards[0].description, "Notes for Lyra.")

    def test_11_script_separate_output_token_budget(self):
        # 1. Wholesale script turn: max_tokens omitted upstream, no length trim
        st = harness.Story(
            id="m11a",
            title="M11A",
            segments=[harness.Segment(id="s1", kind="ai", text="Start.")],
            settings=harness.StorySettings(max_tokens=5),
        )
        harness.save_story(st)
        captured = []
        chunks = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "Long card JSON payload without period"}, "finish_reason": "length"}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]

        def _fake_open(req, timeout=180):
            captured.append(json.loads(req.data.decode()))
            return _FakeStreamResp(chunks)

        job = server._GenerationJob("m11a")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", side_effect=_fake_open):
            server._run_generation_job(
                job=job, story=st, messages=[{"role": "user", "content": "Generate card"}],
                settings=st.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(), replaced_wholesale=True,
            )
        self.assertNotIn("max_tokens", captured[0])
        self.assertEqual(harness.load_story("m11a").segments[-1].text, "Long card JSON payload without period")

        # 2. Inline script prefix turn: leading (...) prefix does not consume max_tokens prose budget
        st2 = harness.Story(
            id="m11b",
            title="M11B",
            segments=[harness.Segment(id="s1", kind="ai", text="Start.")],
            settings=harness.StorySettings(max_tokens=6),
        )
        harness.save_story(st2)
        chunks2 = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "(key = `thought`, note = `This is a very long internal monologue that exceeds six tokens easily`) "}}]})}\n\n'.encode(),
            f'data: {json.dumps({"choices": [{"delta": {"content": "The door opens."}}]})}\n\n'.encode(),
            f'data: {json.dumps({"choices": [{"delta": {"content": " Extra trailing text beyond limit."}}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]
        job2 = server._GenerationJob("m11b")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks2)):
            server._run_generation_job(
                job=job2, story=st2, messages=[{"role": "user", "content": "Continue"}],
                settings=st2.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(), has_inline_script_prefix=True,
            )
        saved_text = harness.load_story("m11b").segments[-1].text
        self.assertIn("The door opens.", saved_text)

    def test_12_auto_seed_configure_inner_self(self):
        cfg_card = harness.StoryCard(
            id="cfg1",
            title="Configure \nInner Self",
            card_type="class",
            entry='First name of player character: "Example"\nAdventure in 1st, 2nd, or 3rd person: 2nd',
            description="Write the first name of every intelligent story character on separate lines below, listed from highest to lowest trigger priority:\n\n",
        )
        npc1 = harness.StoryCard(id="c1", title="Elara Vance", card_type="character", entry="Archivist.")
        npc2 = harness.StoryCard(id="c2", title="Garrick", card_type="character", entry="Blacksmith.")
        brain = harness.StoryCard(id="c3", title="🎭 Elara", card_type="character", entry="Brain.")
        loc = harness.StoryCard(id="c4", title="Tavern", card_type="location", entry="Inn.")
        st = harness.Story(
            id="m12",
            title="M12",
            character_name="Marcus Thorne",
            third_person=True,
            story_cards=[cfg_card, npc1, npc2, brain, loc],
        )
        changed = harness._seed_inner_self_config_card(st)
        self.assertTrue(changed)
        self.assertIn('First name of player character: "Marcus"', cfg_card.entry)
        self.assertIn("Adventure in 1st, 2nd, or 3rd person: 3rd", cfg_card.entry)
        self.assertIn("Elara\nGarrick", cfg_card.description)
        self.assertNotIn("Tavern", cfg_card.description)
        self.assertNotIn("🎭", cfg_card.description)
        # Idempotent: second run makes no changes
        self.assertFalse(harness._seed_inner_self_config_card(st))

    def test_6_frontend_accessibility_markup_and_styles(self):
        html = Path("static/index.html").read_text(encoding="utf-8")
        css = Path("static/style.css").read_text(encoding="utf-8")
        js = Path("static/app.js").read_text(encoding="utf-8")
        self.assertIn('<button type="button" id="llm-pill"', html)
        self.assertIn('id="mode-switcher" class="mode-switcher" role="group"', html)
        self.assertIn('class="home-tab active" role="tab" aria-selected="true"', html)
        self.assertIn('<div class="effort-stops" aria-hidden="true">', html)
        self.assertIn(":focus-visible", css)
        self.assertIn(".toggle-switch input:focus-visible + .toggle-slider", css)
        self.assertIn("function setupModalFocusManagement()", js)

    def test_78_untrimmed_last_segment_and_chronicle_budget_enforcement(self):
        # 1. Oversized single last segment is trimmed (tail preserved) and never overflows prompt_budget
        big_prefix = "Old preamble words " * 600
        active_tail = "LATEST_PLAYER_ACTION_MARKER: You pull the bronze lever."
        st = harness.Story(
            id="t78_last",
            title="Oversized Last",
            settings=harness.StorySettings(context_length=1024, max_tokens=200),
            segments=[harness.Segment(id="s1", kind="do", text=big_prefix + active_tail)],
        )
        plan = harness.build_context_plan(st, apply_context_scripts=False)
        total = sum(harness.estimate_tokens(m["content"]) + harness._MESSAGE_FRAMING_TOKENS for m in plan["messages"])
        self.assertLessEqual(total, plan["prompt_budget"])
        self.assertIn("LATEST_PLAYER_ACTION_MARKER", plan["messages"][-1]["content"])
        self.assertTrue(any("Latest story segment truncated" in w for w in plan["warnings"]))

        # 2. Active Chronicle on tight 2048-token context fits strictly within prompt_budget
        st_c = harness.Story(
            id="t78_chron",
            title="Tight Chronicle",
            settings=harness.StorySettings(context_length=2048, max_tokens=256),
            attached_scripts=[{"script_id": harness.chronicle.NATIVE_CHRONICLE_ID, "enabled": True}],
            segments=[
                harness.Segment(id="c1", kind="opening", text="Rain falls on the alley."),
                harness.Segment(id="c2", kind="ai", text="Shadows gather near the door. " * 80),
                harness.Segment(id="c3", kind="do", text="You open the iron gate."),
            ],
        )
        ch = harness.chronicle.ensure_chronicle_state(st_c)
        ch["initialized"] = True
        ch["facts"] = [f"Important world fact number {i} with extra details about the realm." for i in range(40)]
        ch["timeline"] = [
            {"day": 1, "minutes": i * 10, "stamp": f"D1 {i // 6:02d}:{(i % 6) * 10:02d}", "summary": f"Major event {i} unfolded across the harbor."}
            for i in range(30)
        ]
        for idx_n in range(6):
            ch["characters"][f"npc_{idx_n}"] = {
                "name": f"NPC_{idx_n}",
                "role": "Guard",
                "present": idx_n < 4,
                "location": "Gate",
                "knows": [f"Secret {k} about the vault" for k in range(8)],
                "does_not_know": [f"Hidden plot {k}" for k in range(8)],
                "memories": [f"Memory {k} of a past fight" for k in range(6)],
            }
        # Verify _compute_prompt_limits scales below 0.75 on tight prompt_budget
        tight_limits = harness.chronicle._compute_prompt_limits(1500)
        self.assertLess(tight_limits["facts"], 20)
        self.assertLess(tight_limits["timeline"], 10)
        plan_c = harness.build_context_plan(st_c, apply_context_scripts=False)
        total_c = sum(harness.estimate_tokens(m["content"]) + harness._MESSAGE_FRAMING_TOKENS for m in plan_c["messages"])
        self.assertLessEqual(total_c, plan_c["prompt_budget"])
        self.assertIn("You open the iron gate.", plan_c["messages"][-1]["content"])

    def test_79_thinking_budget_alignment_across_efforts(self):
        for ctx_limit in (2048, 4096, 8192):
            for effort in ("low", "medium", "high", "xhigh"):
                with self.subTest(ctx_limit=ctx_limit, effort=effort):
                    st = harness.Story(
                        id=f"t79_{ctx_limit}_{effort}",
                        title="Thinking Align",
                        settings=harness.StorySettings(
                            context_length=ctx_limit,
                            max_tokens=320,
                            enable_thinking=True,
                            reasoning_effort=effort,
                            thinking_max_tokens=None,
                        ),
                        segments=[harness.Segment(id="s1", kind="opening", text="A quiet hall.")],
                    )
                    plan = harness.build_context_plan(
                        st,
                        thinking_active=True,
                        reasoning_effort_override=effort,
                    )
                    upstream = server._effective_upstream_max_tokens(
                        320,
                        effort,
                        thinking_max_tokens=None,
                        ctx_limit=ctx_limit,
                    )
                    self.assertLessEqual(plan["prompt_budget"] + upstream, ctx_limit)

    def test_80_context_script_structured_slots_and_clean_body(self):
        # 1. Script modifies truncated plot_essentials, clears plot_essentials, sets short front_memory matching World Lore,
        #    and inspects clean body without harness wrappers
        seen_texts: list[str] = []
        st = harness.Story(
            id="t80_slots",
            title="Slots",
            plot_essentials="Rune " * 400,
            settings=harness.StorySettings(context_length=1024, max_tokens=128),
            story_cards=[
                harness.StoryCard(id="c1", title="Rune Stone", keys="rune", entry="Rune glows softly in the dark."),
            ],
            script_state={"memory": {"frontMemory": "Rune"}},
            segments=[
                harness.Segment(id="s1", kind="opening", text="You inspect the ancient rune."),
                harness.Segment(id="s2", kind="do", text="You touch the rune."),
            ],
            builtin_script={
                "enabled": True,
                "context": (
                    "state.memory.context = 'UPDATED_SHORT_PLOT'; "
                    "state.memory.frontMemory = 'CHANGED_FRONT'; "
                    "text;"
                ),
            },
        )
        orig_run = harness.run_story_scripts
        def _spy_run(story, hook, text, *args, **kwargs):
            if hook == "context":
                seen_texts.append(text)
            return orig_run(story, hook, text, *args, **kwargs)

        with mock.patch("harness.run_story_scripts", side_effect=_spy_run):
            plan = harness.build_context_plan(st, apply_context_scripts=True)
        # Clean story body passed to context script must NOT contain World Lore or harness wrappers
        self.assertEqual(len(seen_texts), 1)
        self.assertNotIn("World Lore:", seen_texts[0])
        self.assertNotIn("Continue immediately after", seen_texts[0])
        # Truncated plot_essentials updated cleanly in system message
        self.assertIn("## Plot Essentials\nUPDATED_SHORT_PLOT", plan["messages"][0]["content"])
        self.assertNotIn("Rune Rune Rune", plan["messages"][0]["content"])
        # Short front_memory ("Rune") changed to CHANGED_FRONT without clobbering World Lore ("Rune Stone: Rune glows...")
        self.assertIn("Rune Stone: Rune glows softly in the dark.", plan["messages"][-1]["content"])
        self.assertIn("CHANGED_FRONT", plan["messages"][-1]["content"])

        # 2. Clearing plot_essentials via context hook removes section cleanly without blank-line gaps
        st.plot_essentials = ""
        st.builtin_script["context"] = "state.memory.context = ''; text;"
        plan_cleared = harness.build_context_plan(st, apply_context_scripts=True)
        self.assertNotIn("## Plot Essentials", plan_cleared["messages"][0]["content"])
        self.assertNotIn("\n\n\n", plan_cleared["messages"][0]["content"])

        # 3. Stripping mem_prefix from text also removes Plot Essentials cleanly without blank-line gaps
        st.plot_essentials = "Temporary plot note."
        st.builtin_script["context"] = "const idx = text.indexOf('Recent Story:\\n'); text = idx >= 0 ? text.slice(idx) : text;"
        plan_stripped = harness.build_context_plan(st, apply_context_scripts=True)
        self.assertNotIn("## Plot Essentials", plan_stripped["messages"][0]["content"])
        self.assertNotIn("\n\n\n", plan_stripped["messages"][0]["content"])

    def test_81_partial_and_cancelled_stream_finalize_and_prefix_guards(self):
        # 1. Partial-error and cancelled saves run output scripts, dedup, memory tracking, and include chronicle_updating
        for mode_name in ("partial", "cancelled"):
            with self.subTest(mode=mode_name):
                st = harness.Story(
                    id=f"t81_{mode_name}",
                    title=f"T81 {mode_name}",
                    segments=[harness.Segment(id="s1", kind="ai", text="The lantern flickers in the cold wind.")],
                    memories=[harness.MemoryItem(id="m1", text="Brass key in pocket.", uses=0)],
                    builtin_script={
                        "enabled": True,
                        "output": "text = text.replace('(key = `thought`) ', '');",
                    },
                )
                harness.save_story(st)
                job = server._GenerationJob(st.id)

                class _ErrOrCancelResp:
                    status = 200
                    def __init__(self, kind):
                        self.kind = kind
                        self.step = 0
                    def __enter__(self): return self
                    def __exit__(self, *a): pass
                    def readline(self, _limit=-1):
                        self.step += 1
                        if self.step == 1:
                            return f'data: {json.dumps({"choices": [{"delta": {"content": "(key = `thought`) The lantern flickers in the cold wind. A shadow steps forward."}}]})}\n\n'.encode()
                        if self.kind == "cancelled":
                            job.cancel_event.set()
                            return b""
                        raise ConnectionResetError("stream dropped")

                with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
                     mock.patch.object(server, "_safe_urlopen", return_value=_ErrOrCancelResp(mode_name)):
                    server._run_generation_job(
                        job=job,
                        story=st,
                        messages=[{"role": "user", "content": "Continue"}],
                        settings=st.settings,
                        user_seg=None,
                        retry=False,
                        guide_text="",
                        prior_variants=[],
                        used_memory_ids={"m1"},
                    )
                loaded = harness.load_story(st.id)
                # Output script stripped prefix AND dedup removed repeated leading sentence
                self.assertEqual(loaded.segments[-1].text, "A shadow steps forward.")
                # Memory usage incremented on both partial and cancelled saves
                self.assertEqual(loaded.memories[0].uses, 1)
                done_ev = [e for e in job.events if e[0] == "done"][-1][1]
                self.assertIn("chronicle_updating", done_ev)
                self.assertFalse(done_ev["chronicle_updating"])

        # 2. Normal parenthetical "(Silence.)" is NOT deferred as a script prefix, and llama.cpp gets a safety max_tokens cap
        st_p = harness.Story(
            id="t81_paren",
            title="Paren Cap",
            segments=[harness.Segment(id="s1", kind="ai", text="Start.")],
            settings=harness.StorySettings(max_tokens=5),
        )
        harness.save_story(st_p)
        captured_payloads = []
        chunks_p = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "(Silence.) "}}]})}\n\n'.encode(),
            f'data: {json.dumps({"choices": [{"delta": {"content": "One two three four five six seven eight."}}]})}\n\n'.encode(),
            f'data: {json.dumps({"choices": [{"delta": {"content": " SHOULD_NOT_BE_REACHED."}}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]

        def _cap_open(req, timeout=180):
            captured_payloads.append(json.loads(req.data.decode()))
            return _FakeStreamResp(chunks_p)

        job_p = server._GenerationJob("t81_paren")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_is_llama_cpp", return_value=True), \
             mock.patch.object(server, "_safe_urlopen", side_effect=_cap_open):
            server._run_generation_job(
                job=job_p,
                story=st_p,
                messages=[{"role": "user", "content": "Continue"}],
                settings=st_p.settings,
                user_seg=None,
                retry=False,
                guide_text="",
                prior_variants=[],
                used_memory_ids=set(),
                has_inline_script_prefix=True,
            )
        self.assertIsInstance(captured_payloads[0].get("max_tokens"), int)
        self.assertGreater(captured_payloads[0]["max_tokens"], 0)
        self.assertNotIn("SHOULD_NOT_BE_REACHED", harness.load_story("t81_paren").segments[-1].text)

    def test_82_83_84_106_prompts_cards_report_and_starters(self):
        # #82: Third-person Perspective system prompt, single-quoted dialogue preservation, third-person _format_do_ending & pronouns, delimiter sanitization
        self.assertEqual(
            harness.format_player_text("do", "I whisper 'I am here' and check my coat"),
            "You whisper 'I am here' and check your coat.",
        )
        self.assertEqual(
            harness.format_player_text("do", "I'm saying 'don't touch my blade'"),
            "You're saying 'don't touch my blade'",
        )
        self.assertEqual(
            harness.format_player_text("do", "grab my sword,", third_person=True, character_name="Elena"),
            "Elena grab their sword.",
        )
        st = harness.Story(
            id="t82_tp",
            title="TP",
            third_person=True,
            character_name="Elena",
            plot_essentials="## Fake Header\nElena carries a compass.",
            segments=[harness.Segment(id="s1", kind="opening", text="霧の東京で魔法剣を見つけた。")],
            story_cards=[
                # #83: CJK unspaced matching, 1-char ASCII ignored, title prefixing, deduplication
                harness.StoryCard(id="cjk", title="Magic Blade", keys="魔法剣", entry="An ancient blade forged in Kyoto."),
                harness.StoryCard(id="dup", title="Duplicate Blade", keys="魔法剣", entry="An ancient blade   forged in Kyoto."),
                harness.StoryCard(id="onechar", title="Noisy", keys="a", entry="Should not trigger on single char."),
                harness.StoryCard(id="named", title="Tokyo", keys="東京", entry="Tokyo is shrouded in mist."),
            ],
        )
        plan = harness.build_context_plan(st, apply_context_scripts=False)
        sys_prompt = plan["messages"][0]["content"]
        self.assertIn("## Perspective", sys_prompt)
        self.assertIn("Elena", sys_prompt)
        self.assertNotIn("\n## Fake Header\n", sys_prompt)
        self.assertIn("### Fake Header", sys_prompt)
        # #83 assertions
        trig_ids = [c["id"] for c in plan["triggered_cards"]]
        self.assertEqual(trig_ids, ["cjk", "named"])
        last_user = plan["messages"][-1]["content"]
        self.assertIn("Magic Blade: An ancient blade forged in Kyoto.", last_user)
        # Entry already starting with title ("Tokyo ...") is not double-prefixed
        self.assertIn("Tokyo is shrouded in mist.", last_user)
        self.assertNotIn("Tokyo: Tokyo is shrouded", last_user)

        # #84: Accented Latin uses 2 quarters (0.5 tok/char) not 4; _build_context_report short-circuits /tokenize and matches messages
        self.assertEqual(harness._token_quarters("éé"), 4)
        self.assertEqual(harness.estimate_tokens("éé"), 1)
        call_count = 0
        def _fail_tokenize(req, timeout=1.5):
            nonlocal call_count
            call_count += 1
            raise urllib.error.URLError("offline")
        dummy_handler = object.__new__(server.RPGRequestHandler)
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_is_llama_cpp", return_value=True), \
             mock.patch.object(server, "get_effective_max_context", return_value=4096), \
             mock.patch.object(server, "_safe_urlopen", side_effect=_fail_tokenize):
            report = dummy_handler._build_context_report(st)
        self.assertEqual(call_count, 1)
        expected_msg_toks = sum(
            harness.estimate_tokens(m["content"]) + harness._MESSAGE_FRAMING_TOKENS
            for m in report["messages"]
        )
        self.assertGreaterEqual(report["total_tokens"], expected_msg_toks)
        self.assertIn("response_budget", {s["key"] for s in report["sections"]})
        self.assertEqual(sum(s["tokens"] for s in report["sections"]), report["total_tokens"])

        # #106: ensure_scenarios_dir seeds from tracked scenarios/*.json with tags & no "Multiple Choice" on tavern
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        orig_data_dir, orig_db_path = harness.DATA_DIR, harness.DB_PATH
        try:
            harness.DATA_DIR = Path(tmp.name)
            harness.DB_PATH = harness.DATA_DIR / "test106.db"
            harness.db.reset_init_cache(harness.DB_PATH)
            harness.ensure_scenarios_dir()
            tavern = harness.load_scenario("tavern")
            station = harness.load_scenario("station")
            self.assertIsNotNone(tavern)
            self.assertIsNotNone(station)
            self.assertIn("Fantasy", tavern.tags)
            self.assertNotIn("Multiple Choice", tavern.tags)
            self.assertIn("Sci-Fi", station.tags)
        finally:
            harness.db.reset_init_cache(harness.DB_PATH)
            harness.DATA_DIR, harness.DB_PATH = orig_data_dir, orig_db_path
            tmp.cleanup()


class TestBackendIssues93To98(_IsolatedStateMixin):
    def setUp(self):
        super().setUp()
        self.orig_auto_tag = server._auto_tag_imported_scenario
        server._auto_tag_imported_scenario = lambda sc: sc
        self.httpd, self.port, self.thread = _start_http_server(server.RPGRequestHandler)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)
        server._auto_tag_imported_scenario = self.orig_auto_tag
        super().tearDown()

    def _req(self, method: str, path: str, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_93_memory_maintenance_discards_stale_writes_on_epoch_or_toggle(self):
        # 1. Epoch bump (undo/erase) during in-flight Memory Bank compression discards write
        segs = [
            harness.Segment(id=f"s{i}", kind="ai" if i % 2 else "do", text=f"Event number {i}.")
            for i in range(15)
        ]
        st = harness.Story(
            id="mem_race_1",
            title="Race 1",
            segments=segs,
            story_summary="Original summary",
            settings=harness.StorySettings(memory_bank_enabled=True, auto_summarize=True),
        )
        harness.save_story(st)

        def _fake_oneshot_epoch(sys_p, user_p, max_tokens=200, timeout=60):
            # Simulate user erasing/undoing segments mid-flight
            with server.get_story_lock(st.id):
                cur = harness.load_story(st.id)
                cur.segments = cur.segments[:4]
                harness.save_story(cur)
                server._bump_chronicle_epoch(st.id)
            return "Stale memory from erased branch"

        with mock.patch.object(server, "_call_llm_oneshot", side_effect=_fake_oneshot_epoch):
            server._run_memory_maintenance_once(st.id)

        after = harness.load_story(st.id)
        self.assertEqual(len(after.memories), 0)
        self.assertEqual(after.last_memory_bank_count, 0)
        self.assertEqual(after.story_summary, "Original summary")

        # 2. Disabling auto_summarize or editing story_summary mid-flight discards summary overwrite
        st2 = harness.Story(
            id="mem_race_2",
            title="Race 2",
            segments=[
                harness.Segment(id=f"t{i}", kind="ai", text=f"Turn {i} happened.")
                for i in range(15)
            ],
            story_summary="User initial summary",
            settings=harness.StorySettings(memory_bank_enabled=False, auto_summarize=True),
        )
        harness.save_story(st2)

        def _fake_oneshot_disable(sys_p, user_p, max_tokens=200, timeout=60):
            with server.get_story_lock(st2.id):
                cur = harness.load_story(st2.id)
                cur.settings.auto_summarize = False
                harness.save_story(cur)
            return "Stale auto summary"

        with mock.patch.object(server, "_call_llm_oneshot", side_effect=_fake_oneshot_disable):
            server._run_memory_maintenance_once(st2.id)

        after2 = harness.load_story(st2.id)
        self.assertEqual(after2.story_summary, "User initial summary")
        self.assertEqual(after2.last_summarized_count, 0)

        # 3. Manual edit to story_summary mid-flight is preserved
        st2.settings.auto_summarize = True
        harness.save_story(st2)

        def _fake_oneshot_manual_edit(sys_p, user_p, max_tokens=200, timeout=60):
            with server.get_story_lock(st2.id):
                cur = harness.load_story(st2.id)
                cur.story_summary = "User hand-edited summary"
                harness.save_story(cur)
            return "Stale overwrite summary"

        with mock.patch.object(server, "_call_llm_oneshot", side_effect=_fake_oneshot_manual_edit):
            server._run_memory_maintenance_once(st2.id)

        after3 = harness.load_story(st2.id)
        self.assertEqual(after3.story_summary, "User hand-edited summary")
        self.assertEqual(after3.last_summarized_count, 0)

    def test_94_aidungeon_importer_validation_and_cleanup(self):
        script_path = Path(__file__).resolve().parent / "aidungeon_importer.mjs"
        src = script_path.read_text(encoding="utf-8")
        # Ensure process.exit(1) is not called inside the try block after browser launch
        try_body = src.split("try {", 1)[1].split("} finally {", 1)[0]
        self.assertNotIn("process.exit(", try_body)

        node_code = (
            f"import {{ extractShortId, isAidungeonGraphqlUrl, isBlockedRequestUrl }} from {json.dumps(script_path.as_uri())};\n"
            "const out = {\n"
            "  goodId: extractShortId('AbCd1234'),\n"
            "  goodUrl: extractShortId('https://play.aidungeon.com/scenario/AbCd1234/test-title'),\n"
            "  badSubdomain: extractShortId('https://evil.aidungeon.com/scenario/AbCd1234/test'),\n"
            "  badShortId: extractShortId('https://play.aidungeon.com/scenario/abc/test'),\n"
            "  gqlHttps: isAidungeonGraphqlUrl('https://api.aidungeon.com/graphql'),\n"
            "  gqlHttp: isAidungeonGraphqlUrl('http://api.aidungeon.com/graphql'),\n"
            "  blkLoop: isBlockedRequestUrl('http://127.0.0.1:7860/api/stories'),\n"
            "  blkMeta: isBlockedRequestUrl('http://169.254.169.254/latest/meta-data'),\n"
            "  blkRfc1918: isBlockedRequestUrl('http://10.0.0.5/internal'),\n"
            "  blkIpv6: isBlockedRequestUrl('http://[::1]:8080/'),\n"
            "  blkFile: isBlockedRequestUrl('file:///etc/passwd'),\n"
            "  allowPub: isBlockedRequestUrl('https://play.aidungeon.com/scenario/AbCd1234/play'),\n"
            "  allowData: isBlockedRequestUrl('data:text/plain,ok'),\n"
            "};\n"
            "console.log(JSON.stringify(out));\n"
        )
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", node_code],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        res = json.loads(proc.stdout)
        self.assertEqual(res["goodId"], "AbCd1234")
        self.assertEqual(res["goodUrl"], "AbCd1234")
        self.assertEqual(res["badSubdomain"], "")
        self.assertEqual(res["badShortId"], "")
        self.assertTrue(res["gqlHttps"])
        self.assertFalse(res["gqlHttp"])
        self.assertTrue(res["blkLoop"])
        self.assertTrue(res["blkMeta"])
        self.assertTrue(res["blkRfc1918"])
        self.assertTrue(res["blkIpv6"])
        self.assertTrue(res["blkFile"])
        self.assertFalse(res["allowPub"])
        self.assertFalse(res["allowData"])

    def test_95_raw_json_array_story_card_import(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        raw_cards = [
            {"title": "Lyra", "keys": "Lyra, bard", "entry": "Lyra plays a silver lute.", "type": "character"}
        ]
        status, data = self._req("POST", f"/api/stories/{story_id}/cards/import", raw_cards)
        self.assertEqual(status, 200)
        self.assertEqual(data["stats"]["imported"], 1)
        titles = [c["title"] for c in data["story"]["story_cards"]]
        self.assertIn("Lyra", titles)

        # Other POST endpoints still reject raw JSON arrays with 400
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._req("POST", "/api/scenarios", [{"name": "NotAnObject"}])
        self.assertEqual(cm.exception.code, 400)
        cm.exception.close()

    def test_96_db_corrupt_json_resilience_migration_wal_and_errors(self):
        import sqlite3
        import db as db_mod

        db_path = Path(self.tmp.name) / "test96" / "legacy.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)

        # 1. Create a legacy DB without stories.scenario_id, containing 1 valid story + 1 corrupt story
        raw_conn = sqlite3.connect(str(db_path))
        raw_conn.executescript(
            """
            CREATE TABLE scenarios (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                scenario_type TEXT NOT NULL DEFAULT 'story',
                created_at REAL NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0,
                summary TEXT NOT NULL DEFAULT '',
                data TEXT NOT NULL
            );
            CREATE TABLE stories (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'Untitled Adventure',
                segment_count INTEGER NOT NULL DEFAULT 0,
                preview TEXT NOT NULL DEFAULT '',
                updated_at REAL NOT NULL DEFAULT 0,
                data TEXT NOT NULL
            );
            CREATE TABLE story_history (
                story_id TEXT PRIMARY KEY,
                undo_stack TEXT NOT NULL DEFAULT '[]',
                redo_stack TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """
        )
        sc_data = {"id": "sc1", "name": "Legacy Quest", "opening": "Start", "created_at": 1.0, "updated_at": 10.0}
        raw_conn.execute(
            "INSERT INTO scenarios (id, name, scenario_type, created_at, updated_at, summary, data) VALUES (?, ?, 'story', 1, 10, '', ?)",
            ("sc1", "Legacy Quest", json.dumps(sc_data)),
        )
        raw_conn.execute(
            "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, 1, 'hi', 55.0, ?)",
            ("st_ok", "Valid", json.dumps({"id": "st_ok", "scenario_id": "sc1", "title": "Valid", "updated_at": 55.0})),
        )
        raw_conn.execute(
            "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, 1, 'bad', 99.0, ?)",
            ("st_bad", "Corrupt", "{not valid json"),
        )
        raw_conn.commit()
        raw_conn.close()

        db_mod.reset_init_cache(db_path)
        summaries = db_mod.list_scenario_summaries(db_path)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["id"], "sc1")
        self.assertEqual(summaries[0]["last_played_at"], 55.0)

        # 2. Verify busy_timeout == 10000 and WAL mode + single init cache
        conn = db_mod._connect(db_path)
        try:
            self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 10000)
            self.assertEqual(str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower(), "wal")
            cols = {r[1] for r in conn.execute("PRAGMA table_info(stories)").fetchall()}
            self.assertIn("scenario_id", cols)
        finally:
            conn.close()

        # Corrupt JSON returns None, while sqlite3.OperationalError propagates (does not fake 404)
        self.assertIsNone(db_mod.load_story_row(db_path, "st_bad"))

        class _BrokenConn:
            def execute(self, *a, **kw):
                raise sqlite3.OperationalError("database is locked")
            def close(self):
                pass

        with mock.patch.object(db_mod, "_connect", return_value=_BrokenConn()):
            with self.assertRaises(sqlite3.OperationalError):
                db_mod.load_story_row(db_path, "st_ok")
            with self.assertRaises(sqlite3.OperationalError):
                db_mod.load_scenario_row(db_path, "sc1")

        # 3. Concurrent read/write stress under busy_timeout
        errors: list[Exception] = []

        def _writer(idx: int):
            try:
                for j in range(10):
                    db_mod.save_story_row(
                        db_path,
                        {"id": f"w_{idx}_{j}", "scenario_id": "sc1", "title": f"T{idx}-{j}", "updated_at": float(100 + idx * 10 + j), "segments": []},
                    )
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=_writer, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertEqual(errors, [])
        db_mod.reset_init_cache(db_path)

    def test_97_server_reliability_fixes(self):
        # 1. Non-ASCII title export produces valid ASCII Content-Disposition without UnicodeEncodeError
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern"})
        story_id = created["story"]["id"]
        self._req("PATCH", f"/api/stories/{story_id}", {"title": "東京の冒険 — Café"})
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/stories/{story_id}/export", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            cd = resp.headers.get("Content-Disposition", "")
            cd.encode("latin-1")
            self.assertIn("filename=", cd)
            self.assertIn("filename*=UTF-8''", cd)
            self.assertTrue(resp.read().startswith(b"PK"))

        # 2. Blank /summarize response returns 502 and does NOT clobber existing story_summary
        self._req("PATCH", f"/api/stories/{story_id}", {"story_summary": "Keep this summary."})
        with MockLLMServer(chat_responder=lambda body, headers, idx: (200, {"choices": [{"message": {"content": "   "}}]})) as llm:
            orig_url = server.LLM_URL
            server.LLM_URL = llm.url
            try:
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    self._req("POST", f"/api/stories/{story_id}/summarize", {})
                self.assertEqual(cm.exception.code, 502)
                cm.exception.close()
            finally:
                server.LLM_URL = orig_url
        _, st_after = self._req("GET", f"/api/stories/{story_id}")
        self.assertEqual(st_after["story"]["story_summary"], "Keep this summary.")

        # 3. _extract_chat_content handles malformed upstream JSON shapes safely
        self.assertEqual(server._extract_chat_content(["not", "a", "dict"]), "")
        self.assertEqual(server._extract_chat_content({"choices": [None]}), "")
        self.assertEqual(server._extract_chat_content({"choices": [{"message": None}]}), "")
        self.assertEqual(server._extract_chat_content({"choices": [{"message": {"content": 123}}]}), "")
        self.assertEqual(server._extract_chat_content({"choices": [{"message": {"content": " ok "}}]}), "ok")

        # 4. Static path with %00 returns 404 (not 500)
        with self.assertRaises(urllib.error.HTTPError) as cm_null:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/index.html%00.txt", timeout=5)
        self.assertEqual(cm_null.exception.code, 404)
        cm_null.exception.close()

        # 5. Scenario import catching ValueError returns 400 (not 500)
        with mock.patch.object(server, "import_aidungeon_json", side_effect=ValueError("bad scenario payload")):
            with self.assertRaises(urllib.error.HTTPError) as cm_imp:
                self._req("POST", "/api/scenarios/import", {"title": "Broken"})
            self.assertEqual(cm_imp.exception.code, 400)
            cm_imp.exception.close()

        # 6. Thinking levels cache cleared when switching from effort to toggle/none
        with server._llm_cache_lock:
            server._discovered_thinking_levels_cache["http://127.0.0.1:8080"] = ["low", "high"]
        with MockLLMServer(models=["plain-model"]) as llm:
            orig_url = server.LLM_URL
            server.LLM_URL = llm.url
            with server._llm_cache_lock:
                server._discovered_thinking_levels_cache[llm.url.rstrip("/")] = ["low", "high"]
            try:
                info = server.check_llm_status()
                self.assertEqual(info["thinking_mode"], "none")
                with server._llm_cache_lock:
                    self.assertNotIn(llm.url.rstrip("/"), server._discovered_thinking_levels_cache)
            finally:
                server.LLM_URL = orig_url

        # 7. DELETE /api/stories/<id> cleans up _chronicle_epochs[story_id]
        server._bump_chronicle_epoch(story_id)
        with server._chronicle_lock:
            self.assertIn(story_id, server._chronicle_epochs)
        self._req("DELETE", f"/api/stories/{story_id}")
        with server._chronicle_lock:
            self.assertNotIn(story_id, server._chronicle_epochs)

    def test_98_start_sh_syntax_and_pid_guard(self):
        script_path = Path(__file__).resolve().parent / "start.sh"
        subprocess.run(["bash", "-n", str(script_path)], check=True, timeout=10)
        # Verify _is_our_server_pid rejects a non-server process (sleep)
        sleeper = subprocess.Popen(["sleep", "30"])
        try:
            check_cmd = (
                f"ROOT={json.dumps(str(script_path.parent))}; "
                "source <(sed -n '/^_is_our_server_pid()/,/^}/p' " + json.dumps(str(script_path)) + "); "
                f"_is_our_server_pid {sleeper.pid}"
            )
            res = subprocess.run(["bash", "-c", check_cmd], capture_output=True, timeout=10)
            self.assertNotEqual(res.returncode, 0)
        finally:
            sleeper.terminate()
            sleeper.wait(timeout=5)

    def test_75_security_headers_framing_limits_and_error_sanitization(self):
        # 1. Security headers on JSON, static, static 404, and /export
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern", "title": "SecHeader"})
        story_id = created["story"]["id"]
        for path, need_no_store in (
            ("/api/settings", True),
            ("/", True),
            ("/does-not-exist-sec-check.txt", True),
            (f"/api/stories/{story_id}/export", True),
        ):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                conn.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
                resp = conn.getresponse()
                _ = resp.read()
                self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff", path)
                self.assertEqual(resp.getheader("X-Frame-Options"), "DENY", path)
                self.assertEqual(resp.getheader("Referrer-Policy"), "no-referrer", path)
                csp = resp.getheader("Content-Security-Policy") or ""
                self.assertIn("default-src 'self'", csp, path)
                self.assertIn("frame-ancestors 'none'", csp, path)
                if need_no_store:
                    self.assertEqual(resp.getheader("Cache-Control"), "no-store", path)
            finally:
                conn.close()

        # 2. Reject Transfer-Encoding (501), non-strict Content-Length (400), duplicate Content-Length (400)
        def _send_raw_http(raw_bytes: bytes) -> bytes:
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
                s.sendall(raw_bytes)
                chunks = []
                while True:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    chunks.append(chunk)
                return b"".join(chunks)

        host_hdr = f"127.0.0.1:{self.port}"
        resp_te = _send_raw_http(
            f"POST /api/settings HTTP/1.1\r\nHost: {host_hdr}\r\nContent-Type: application/json\r\n"
            f"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n2\r\n{{}}\r\n0\r\n\r\n".encode("ascii")
        )
        self.assertTrue(resp_te.startswith(b"HTTP/1.1 501"), resp_te[:120])

        for bad_cl in ("+2", "1_0", "-1", "abc"):
            resp_cl = _send_raw_http(
                f"POST /api/settings HTTP/1.1\r\nHost: {host_hdr}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {bad_cl}\r\nConnection: close\r\n\r\n{{}}".encode("ascii")
            )
            self.assertTrue(resp_cl.startswith(b"HTTP/1.1 400"), (bad_cl, resp_cl[:120]))

        resp_dup = _send_raw_http(
            f"POST /api/settings HTTP/1.1\r\nHost: {host_hdr}\r\nContent-Type: application/json\r\n"
            f"Content-Length: 2\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}".encode("ascii")
        )
        self.assertTrue(resp_dup.startswith(b"HTTP/1.1 400"), resp_dup[:120])

        # 3. Slowloris / trickle body read deadline -> 408
        with mock.patch.object(server, "REQUEST_BODY_TIMEOUT_SECONDS", 0.2):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
                s.sendall(
                    f"POST /api/settings HTTP/1.1\r\nHost: {host_hdr}\r\nContent-Type: application/json\r\n"
                    f"Content-Length: 100\r\nConnection: close\r\n\r\n{{".encode("ascii")
                )
                s.settimeout(3.0)
                data = s.recv(4096)
                self.assertTrue(data.startswith(b"HTTP/1.1 408"), data[:120])

        # 4. Concurrent request semaphore cap returns 503 without spawning thread (on RPGHTTPServer)
        rpg_srv = server.RPGHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        rpg_port = rpg_srv.server_address[1]
        rpg_thread = threading.Thread(target=rpg_srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        rpg_thread.start()
        try:
            held = 0
            while rpg_srv._request_sem.acquire(blocking=False):
                held += 1
            try:
                with socket.create_connection(("127.0.0.1", rpg_port), timeout=5) as s:
                    s.sendall(
                        f"GET /api/settings HTTP/1.1\r\nHost: 127.0.0.1:{rpg_port}\r\nConnection: close\r\n\r\n".encode("ascii")
                    )
                    resp_busy = s.recv(4096)
                self.assertTrue(resp_busy.startswith(b"HTTP/1.1 503"), resp_busy[:120])
                self.assertIn(b"X-Content-Type-Options: nosniff", resp_busy)
            finally:
                for _ in range(held):
                    rpg_srv._request_sem.release()

            # Verify SSE semaphore cap returns 503
            job = server._GenerationJob(story_id)
            with server._generation_jobs_lock:
                server._generation_jobs[story_id] = job
            sse_held = 0
            while rpg_srv._sse_sem.acquire(blocking=False):
                sse_held += 1
            try:
                with socket.create_connection(("127.0.0.1", rpg_port), timeout=5) as s:
                    s.sendall(
                        f"GET /api/stories/{story_id}/generate/stream HTTP/1.1\r\nHost: 127.0.0.1:{rpg_port}\r\nConnection: close\r\n\r\n".encode("ascii")
                    )
                    resp_sse_busy = s.recv(4096)
                self.assertTrue(resp_sse_busy.startswith(b"HTTP/1.1 503"), resp_sse_busy[:120])
            finally:
                for _ in range(sse_held):
                    rpg_srv._sse_sem.release()
                with server._generation_jobs_lock:
                    server._generation_jobs.pop(story_id, None)
        finally:
            rpg_srv.shutdown()
            rpg_srv.server_close()
            rpg_thread.join(timeout=2.0)

        # 5. Sanitized error responses (no raw exception strings or upstream bodies)
        resp_bad_json = _send_raw_http(
            f"POST /api/settings HTTP/1.1\r\nHost: {host_hdr}\r\nContent-Type: application/json\r\n"
            f"Content-Length: 5\r\nConnection: close\r\n\r\n{{bad!".encode("ascii")
        )
        self.assertTrue(resp_bad_json.startswith(b"HTTP/1.1 400"), resp_bad_json[:120])
        self.assertNotIn(b"Expecting property name", resp_bad_json)

        with mock.patch.object(server, "fetch_aidungeon_url_payload", side_effect=RuntimeError("INTERNAL_SECRET_PATH_XYZ")):
            with self.assertRaises(urllib.error.HTTPError) as cm_imp:
                self._req("POST", "/api/scenarios/import-url", {"url": "https://play.aidungeon.com/scenario/abc/test"})
            self.assertEqual(cm_imp.exception.code, 502)
            body_imp = cm_imp.exception.read().decode("utf-8")
            cm_imp.exception.close()
            self.assertNotIn("INTERNAL_SECRET_PATH_XYZ", body_imp)

        with mock.patch.object(server, "_safe_urlopen", side_effect=OSError("INTERNAL_SOCK_ERR_SECRET")):
            st_info = server.check_llm_status()
            self.assertNotIn("INTERNAL_SOCK_ERR_SECRET", st_info["detail"])

    def test_76_community_sha_pinning(self):
        import hashlib

        # COMMUNITY_SCRIPTS pinned to immutable 40-hex commit SHA + 64-hex SHA-256 digests
        for kind, meta in harness.COMMUNITY_SCRIPTS.items():
            commit = meta.get("commit", "")
            self.assertRegex(commit, r"^[0-9a-f]{40}$", kind)
            self.assertIn(f"/{commit}/src", meta["raw_base"], kind)
            self.assertNotIn("/main/", meta["raw_base"], kind)
            for fn in ("library.js", "input.js", "context.js", "output.js"):
                self.assertRegex(meta["sha256"][fn], r"^[0-9a-f]{64}$", (kind, fn))

        # 5. _fetch_community_source enforces SHA-256 and HTTPS raw.githubusercontent.com
        payload = b"const ok = 1;\n"
        good_sha = hashlib.sha256(payload).hexdigest()

        class FakeResp:
            def __init__(self, data: bytes):
                self._data = data
            def read(self, _n=-1):
                return self._data
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        raw_base = harness.COMMUNITY_SCRIPTS["inner_self"]["raw_base"]
        with mock.patch("urllib.request.urlopen", return_value=FakeResp(payload)):
            self.assertEqual(
                harness._fetch_community_source(raw_base, "input.js", expected_sha256=good_sha),
                payload.decode("utf-8"),
            )
            with self.assertRaises(harness.CommunityScriptIntegrityError):
                harness._fetch_community_source(raw_base, "input.js", expected_sha256="0" * 64)

        with self.assertRaises(harness.CommunityScriptIntegrityError):
            harness._fetch_community_source("https://evil.example.com/src", "input.js", expected_sha256=good_sha)

    def test_53_cancelled_retry_restores_previous_segment_and_stop_returns_story(self):
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern", "title": "RetryCancel"})
        story_id = created["story"]["id"]
        st = harness.load_story(story_id)
        orig_ai = harness.Segment(
            id="orig_ai_1",
            kind="ai",
            text="Original complete AI response.",
            variants=["V0 response.", "Original complete AI response."],
            variant_idx=1,
        )
        st.segments.append(orig_ai)
        harness.save_story(st)

        token_sent = threading.Event()
        release_stream = threading.Event()

        class SlowRetryLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                body = json.dumps({"data": [{"id": "mock-model"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunk = {"choices": [{"delta": {"content": "Half-baked retry fragment "}}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
                self.wfile.flush()
                token_sent.set()
                release_stream.wait(timeout=5.0)

        mock_llm = ThreadingHTTPServer(("127.0.0.1", 0), SlowRetryLLMHandler)
        mock_port = mock_llm.server_address[1]
        threading.Thread(target=mock_llm.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        orig_llm_url = server.LLM_URL
        server.LLM_URL = f"http://127.0.0.1:{mock_port}"
        try:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            body_bytes = json.dumps({"retry": True}).encode("utf-8")
            conn.request(
                "POST",
                f"/api/stories/{story_id}/generate",
                body=body_bytes,
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body_bytes)),
                    "Host": f"127.0.0.1:{self.port}",
                },
            )
            self.assertTrue(token_sent.wait(timeout=3.0))
            time.sleep(0.05)

            st_stop, stop_payload = self._req("POST", f"/api/stories/{story_id}/stop", {})
            self.assertEqual(st_stop, 200)
            self.assertTrue(stop_payload["stopped"])
            self.assertIn("story", stop_payload)
            last_seg = stop_payload["story"]["segments"][-1]
            self.assertEqual(last_seg["id"], "orig_ai_1")
            self.assertEqual(last_seg["text"], "Original complete AI response.")
            self.assertEqual(last_seg["variants"], ["V0 response.", "Original complete AI response."])
            conn.close()
        finally:
            release_stream.set()
            server.LLM_URL = orig_llm_url
            mock_llm.shutdown()
            mock_llm.server_close()

    def test_35_format_player_text_patch_segment_fsync_and_corrupt_500(self):
        # 1. format_player_text edge cases
        self.assertEqual(harness.format_player_text("do", "Mine is broken"), "Yours is broken.")
        self.assertEqual(harness.format_player_text("do", "Myself, I draw my blade"), "Yourself, you draw your blade.")
        self.assertEqual(harness.format_player_text("do", "greet Henry I"), "You greet Henry I.")
        self.assertEqual(
            harness.format_player_text("do", "I'm grabbing my sword", third_person=True, character_name="Alice"),
            "Alice is grabbing their sword.",
        )
        self.assertEqual(
            harness.format_player_text("do", "I'm grabbing my sword", third_person=True, character_name=""),
            "They are grabbing their sword.",
        )

        # 2. PATCH /segments/<id>: empty text -> 400; kind-only edit pushes undo
        _, created = self._req("POST", "/api/stories", {"scenario_id": "tavern", "title": "SegEdit35"})
        story_id = created["story"]["id"]
        _, appended = self._req("POST", f"/api/stories/{story_id}/append", {"mode": "do", "text": "look around"})
        seg_id = appended["segment"]["id"]

        with self.assertRaises(urllib.error.HTTPError) as cm_empty:
            self._req("PATCH", f"/api/stories/{story_id}/segments/{seg_id}", {"text": "   "})
        self.assertEqual(cm_empty.exception.code, 400)
        cm_empty.exception.close()

        st_kind, res_kind = self._req("PATCH", f"/api/stories/{story_id}/segments/{seg_id}", {"kind": "story"})
        self.assertEqual(st_kind, 200)
        self.assertEqual(res_kind["story"]["segments"][-1]["kind"], "story")
        _, res_undo = self._req("POST", f"/api/stories/{story_id}/undo", {})
        self.assertTrue(res_undo["undone"])
        self.assertEqual(res_undo["story"]["segments"][-1]["kind"], "do")

        # 3. _atomic_write_text invokes os.fsync before os.replace
        target_file = Path(self.tmp.name) / "durable.txt"
        with mock.patch("os.fsync", wraps=os.fsync) as fsync_mock:
            harness._atomic_write_text(target_file, "durable payload")
        self.assertGreaterEqual(fsync_mock.call_count, 1)
        self.assertEqual(target_file.read_text(encoding="utf-8"), "durable payload")

        # 4. Corrupt story JSON surfaces as HTTP 500 (distinct from 404)
        conn = harness.db._connect(harness.DB_PATH)
        try:
            conn.execute(
                "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, ?, ?, ?, ?)",
                ("corrupt_500_story", "Bad", 0, "", 0.0, "{broken"),
            )
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(urllib.error.HTTPError) as cm_500:
            self._req("GET", "/api/stories/corrupt_500_story")
        self.assertEqual(cm_500.exception.code, 500)
        cm_500.exception.close()

        # 5. #59 DB schema drops unused idx_scenarios_name_lower & script_runner removes sandboxConsole/_origEntry
        conn2 = harness.db._connect(harness.DB_PATH)
        try:
            idx_names = {r[1] for r in conn2.execute("PRAGMA index_list(scenarios)").fetchall()}
        finally:
            conn2.close()
        self.assertNotIn("idx_scenarios_name_lower", idx_names)

        sr_res = script_runner.run_js_hook(
            hook="output",
            code=(
                "storyCards[0].value = 'updated'; "
                "text = String(typeof globalThis.sandboxConsole) + ':' + String('_origEntry' in storyCards[0]);"
            ),
            text="hi",
            story_cards=[{"id": "c1", "title": "T", "keys": "k", "entry": "orig"}],
        )
        self.assertTrue(sr_res["ok"])
        self.assertEqual(sr_res["text"], "undefined:false")
        self.assertEqual(sr_res["storyCards"][0]["entry"], "updated")

    def test_68_trim_incomplete_sentence_dangling_quotes(self):
        self.assertEqual(
            harness.trim_incomplete_sentence('She nods softly.\n\n"Wait, I didn\'t mean'),
            "She nods softly.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence('She nods softly.\n\n"'),
            "She nods softly.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence("She nods softly.\n\n'"),
            "She nods softly.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence("She nods softly.\n\n\u201c"),
            "She nods softly.",
        )
        self.assertEqual(
            harness.trim_incomplete_sentence('"Hi," she said.\n\n"Wait'),
            '"Hi," she said.',
        )
        # Valid trailing closing quote and possessive apostrophe remain intact
        self.assertEqual(harness.trim_incomplete_sentence('She smiled. "Hello."'), 'She smiled. "Hello."')
        self.assertEqual(harness.trim_incomplete_sentence("The dogs'"), "The dogs'")

    def test_67_streaming_think_tag_splitter_and_unclosed_think(self):
        # 1. Split <think>...</think> across tiny chunks routes to reasoning, not visible text
        st = harness.Story(
            id="think67a",
            title="Think67A",
            segments=[harness.Segment(id="s1", kind="ai", text="Prev.")],
        )
        harness.save_story(st)
        raw_parts = ["<thi", "nk>Check ", "history.</th", "ink>\n\n", "The lantern flickers."]
        chunks = [
            f'data: {json.dumps({"choices": [{"delta": {"content": p}}]})}\n\n'.encode()
            for p in raw_parts
        ] + [b"data: [DONE]\n\n"]
        job = server._GenerationJob("think67a")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks)):
            server._run_generation_job(
                job=job, story=st, messages=[{"role": "user", "content": "Continue"}],
                settings=st.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        r_text = "".join(ev[1]["token"] for ev in job.events if ev[0] == "reasoning")
        v_text = "".join(ev[1]["token"] for ev in job.events if ev[0] == "token")
        self.assertEqual(r_text, "Check history.")
        self.assertEqual(v_text, "The lantern flickers.")
        saved = harness.load_story("think67a")
        self.assertEqual(saved.segments[-1].text, "The lantern flickers.")
        self.assertEqual(saved.segments[-1].reasoning, "Check history.")

        # 2. Unclosed <think> tail cut off at EOF stays in reasoning and never leaks into story text
        st2 = harness.Story(
            id="think67b",
            title="Think67B",
            segments=[harness.Segment(id="s1", kind="ai", text="Prev.")],
        )
        harness.save_story(st2)
        chunks2 = [
            f'data: {json.dumps({"choices": [{"delta": {"content": "She pauses.<think>Actually looking at the prompt..."}}]})}\n\n'.encode(),
            b"data: [DONE]\n\n",
        ]
        job2 = server._GenerationJob("think67b")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_safe_urlopen", return_value=_FakeStreamResp(chunks2)):
            server._run_generation_job(
                job=job2, story=st2, messages=[{"role": "user", "content": "Continue"}],
                settings=st2.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        saved2 = harness.load_story("think67b")
        self.assertEqual(saved2.segments[-1].text, "She pauses.")
        self.assertIn("Actually looking at the prompt", saved2.segments[-1].reasoning)

    def test_33_oneshot_retries_stream_deadline_probes_and_refcounted_locks(self):
        # 1. Transient 503 retries and succeeds; non-retryable 400 fails immediately
        calls = {"n": 0}

        class _OkResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n=-1):
                return json.dumps({"choices": [{"message": {"content": "ok-after-retry"}}]}).encode()

        def _flaky_open(req, timeout=90):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.HTTPError(req.full_url, 503, "Busy", {"Retry-After": "0"}, io.BytesIO(b"busy"))
            return _OkResp()

        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_ONESHOT_RETRY_BASE_DELAY", 0.0), \
             mock.patch.object(server, "_safe_urlopen", side_effect=_flaky_open):
            out = server._call_llm_messages_oneshot([{"role": "user", "content": "hi"}])
        self.assertEqual(out, "ok-after-retry")
        self.assertEqual(calls["n"], 3)

        calls400 = {"n": 0}

        def _bad_open(req, timeout=90):
            calls400["n"] += 1
            raise urllib.error.HTTPError(req.full_url, 400, "Bad", {}, io.BytesIO(b"bad"))

        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "_ONESHOT_RETRY_BASE_DELAY", 0.0), \
             mock.patch.object(server, "_safe_urlopen", side_effect=_bad_open):
            with self.assertRaises(urllib.error.HTTPError):
                server._call_llm_messages_oneshot([{"role": "user", "content": "hi"}])
        self.assertEqual(calls400["n"], 1)

        # 2. Stream wall-clock deadline terminates continuous keepalive stream
        st = harness.Story(
            id="dl33",
            title="DL33",
            segments=[harness.Segment(id="s1", kind="ai", text="Prev.")],
        )
        harness.save_story(st)

        class _KeepaliveResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def readline(self, limit=-1):
                time.sleep(0.02)
                return b": keepalive\n"

        job = server._GenerationJob("dl33")
        with mock.patch.object(server, "_active_endpoint", return_value={"llm_url": "http://127.0.0.1:8080", "model": "m"}), \
             mock.patch.object(server, "STREAM_TOTAL_DEADLINE_SECONDS", 0.05), \
             mock.patch.object(server, "_safe_urlopen", return_value=_KeepaliveResp()):
            server._run_generation_job(
                job=job, story=st, messages=[{"role": "user", "content": "Go"}],
                settings=st.settings, user_seg=None, retry=False, guide_text="",
                prior_variants=[], used_memory_ids=set(),
            )
        err_ev = next(ev for ev in job.events if ev[0] == "error")
        self.assertIn("duration", err_ev[1]["message"].lower())

        # 3. Discovery probes run outside get_story_lock in _handle_generate_stream
        probe_locked_states: list[bool] = []

        def _probe_ctx():
            with server._story_locks_guard:
                entry = server._story_locks.get("dl33")
                probe_locked_states.append(bool(entry and entry[0].locked()))
            return 4096

        with mock.patch.object(server, "get_effective_max_context", side_effect=_probe_ctx), \
             mock.patch.object(server, "_resolve_model_name", return_value="m"), \
             mock.patch.object(server, "_run_generation_job", side_effect=lambda **kw: kw["job"].finish()):
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/stories/dl33/generate",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                st_code = resp.status
                resp.read()
        self.assertEqual(st_code, 200)
        self.assertEqual(probe_locked_states, [False])

        # 4. Ref-counted lock maps evict idle keys (including 404 lookups) without leaks
        with server.get_story_lock("bogus_404_id"):
            self.assertIn("bogus_404_id", server._story_locks)
        self.assertNotIn("bogus_404_id", server._story_locks)
        with harness.get_script_lock("bogus_script"):
            with harness.get_script_lock("bogus_script"):
                self.assertIn("bogus_script", harness._SCRIPT_LOCKS)
            self.assertIn("bogus_script", harness._SCRIPT_LOCKS)
        self.assertNotIn("bogus_script", harness._SCRIPT_LOCKS)
        with harness.get_scenario_lock("bogus_scenario"):
            self.assertIn("bogus_scenario", harness._SCENARIO_LOCKS)
        self.assertNotIn("bogus_scenario", harness._SCENARIO_LOCKS)

        # 5. retry-cycle rejects bool and non-int values with HTTP 400
        for bad_body in ({"direction": True}, {"direction": "nope"}, {"variant_idx": False}):
            with self.assertRaises(urllib.error.HTTPError) as cm_rc:
                self._req("POST", "/api/stories/dl33/retry-cycle", bad_body)
            self.assertEqual(cm_rc.exception.code, 400)
            cm_rc.exception.close()

    def test_batch1_prefill_sse_toctou_and_autotag_resurrection(self):
        # 1. (#211) _build_chat_payload does not append bare '\n' assistant prefill
        cfg = {"llm_url": "http://127.0.0.1:8080", "model": "gemma-4", "backend": "llama.cpp"}
        msgs = [{"role": "user", "content": "Hello"}]
        payload = server._build_chat_payload(
            cfg, msgs, stream=True, temperature=0.7, max_tokens=64,
            enable_thinking=False, reasoning_effort="off",
        )
        self.assertEqual(payload["messages"], msgs)
        self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": False})

        # 2. (#215) HTTP/1.1 GET /generate/stream closes cleanly (<1s) and respects _sse_sem
        st = harness.Story(id="b1_sse", title="SSE Close Test", scenario_id="tavern")
        harness.save_story(st)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2.0)
        try:
            t0 = time.monotonic()
            conn.request("GET", "/api/stories/b1_sse/generate/stream")
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
            elapsed = time.monotonic() - t0
            self.assertEqual(resp.status, 200)
            self.assertIn("event: done", body)
            self.assertLess(elapsed, 1.0)
        finally:
            conn.close()

        orig_sem = getattr(self.httpd, "_sse_sem", None)
        self.httpd._sse_sem = threading.BoundedSemaphore(1)
        self.httpd._sse_sem.acquire()
        try:
            with self.assertRaises(urllib.error.HTTPError) as cm_sse:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/api/stories/b1_sse/generate/stream",
                    timeout=2,
                )
            self.assertEqual(cm_sse.exception.code, 503)
            cm_sse.exception.close()
        finally:
            self.httpd._sse_sem.release()
            self.httpd._sse_sem = orig_sem

        # 3. (#125) TOCTOU race in _reserve_generation_job_for_stream
        orig_time = server.time.time

        def _inject_inflight():
            with server._chronicle_lock:
                server._chronicle_inflight["b1_toctou"] = True
            return orig_time()

        try:
            with mock.patch.object(server.time, "time", side_effect=_inject_inflight), \
                 mock.patch.object(server, "_can_run_chronicle_concurrently", return_value=True):
                job, conflict = server._reserve_generation_job_for_stream("b1_toctou")
            self.assertIsNotNone(job)
            self.assertEqual(conflict, "")
            server._release_generation_job("b1_toctou", job)

            with server._chronicle_lock:
                server._chronicle_inflight.pop("b1_toctou", None)
            with mock.patch.object(server.time, "time", side_effect=_inject_inflight), \
                 mock.patch.object(server, "_can_run_chronicle_concurrently", return_value=False):
                job2, conflict2 = server._reserve_generation_job_for_stream("b1_toctou")
            self.assertIsNone(job2)
            self.assertEqual(conflict2, "chronicle")
        finally:
            with server._chronicle_lock:
                server._chronicle_inflight.pop("b1_toctou", None)

        # 4. (#214) _auto_tag_imported_scenario does not resurrect a deleted scenario
        sc = harness.create_scenario(name="Ephemeral", opening="Gone soon.")
        harness.delete_scenario(sc.id)
        with mock.patch.object(server, "generate_scenario_tags", return_value=["Fantasy"]), \
             mock.patch.object(server, "save_scenario") as mock_save:
            res = self.orig_auto_tag(sc)
        self.assertIsNone(res)
        mock_save.assert_not_called()
        self.assertIsNone(harness.load_scenario(sc.id))

    def test_batch2_security_ssrf_keys_idor_xss_and_auth_cookie(self):
        import base64
        # 1. (#150) PATCH /api/settings rejects unsafe embedding_url
        for bad_url in (
            "file:///etc/passwd",
            "http://169.254.169.254/latest/meta-data/",
            "http://user:pass@127.0.0.1:8080/v1",
        ):
            with self.assertRaises(urllib.error.HTTPError) as cm_u:
                self._req("PATCH", "/api/settings", {"rpg_rag": {"embedding_url": bad_url}})
            self.assertEqual(cm_u.exception.code, 400)
            cm_u.exception.close()

        # 2. (#192) Changing embedding_url origin clears embedding_api_key; same origin preserves it
        st1, _ = self._req("PATCH", "/api/settings", {
            "rpg_rag": {
                "embedding_url": "http://127.0.0.1:8080/v1",
                "embedding_api_key": "secret-embed-key",
            }
        })
        self.assertEqual(st1, 200)
        self.assertEqual(server._load_rpg_rag_settings()["embedding_api_key"], "secret-embed-key")
        # Same-origin path change preserves key
        self._req("PATCH", "/api/settings", {
            "rpg_rag": {"embedding_url": "http://127.0.0.1:8080/v1/embeddings"}
        })
        self.assertEqual(server._load_rpg_rag_settings()["embedding_api_key"], "secret-embed-key")
        # Different origin clears key
        self._req("PATCH", "/api/settings", {
            "rpg_rag": {"embedding_url": "http://127.0.0.1:9999/v1/embeddings"}
        })
        self.assertEqual(server._load_rpg_rag_settings()["embedding_api_key"], "")

        # 3. (#152) Cross-story IDOR in POST /api/stories/<id>/rag-mute returns 404
        rag_idx = server._get_rag_index()
        rag_idx.upsert_segment("story_b_idor", "seg_b", "user", "Secret fact for story B.", time.time())
        hits_b = rag_idx.search("story_b_idor", "Secret fact story B")
        self.assertTrue(hits_b)
        cid_b = hits_b[0]["id"]
        with self.assertRaises(urllib.error.HTTPError) as cm_idor:
            self._req("POST", "/api/stories/story_a_idor/rag-mute", {"chunk_id": cid_b, "muted": True})
        self.assertEqual(cm_idor.exception.code, 404)
        cm_idor.exception.close()
        # story_b_idor chunk remains unmuted
        self.assertTrue(rag_idx.search("story_b_idor", "Secret fact story B"))

        # 4. (#149) Uploaded HTML/JS served with attachment + sandbox CSP; valid PNG served inline
        st_up = harness.Story(id="b2_up", title="Upload XSS", scenario_id="tavern")
        harness.save_story(st_up)
        html_b64 = base64.b64encode(b"<script src='/api/uploads/x.js'></script>").decode("ascii")
        st_code, up_res = self._req("POST", "/api/stories/b2_up/uploads", {
            "name": "evil.html", "data_b64": html_b64,
        })
        self.assertEqual(st_code, 200)
        up_url = up_res["attachment"]["url"]
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{up_url}", timeout=3) as resp:
            self.assertIn("attachment", resp.headers.get("Content-Disposition", "").lower())
            self.assertIn("sandbox", resp.headers.get("Content-Security-Policy", "").lower())
            self.assertEqual(resp.headers.get("Content-Type"), "application/octet-stream")
            resp.read()

        # 5. (#108) POST /api/auth/login sets HttpOnly cookie accepted by _check_auth
        with mock.patch.dict(os.environ, {"APP_AUTH_TOKEN": "batch2-secret"}):
            with self.assertRaises(urllib.error.HTTPError) as cm_unauth:
                self._req("GET", "/api/scenarios")
            self.assertEqual(cm_unauth.exception.code, 401)
            cm_unauth.exception.close()

            login_req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/auth/login",
                data=json.dumps({"token": "batch2-secret"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(login_req, timeout=3) as lresp:
                self.assertEqual(lresp.status, 200)
                set_cookie = lresp.headers.get("Set-Cookie", "")
                self.assertIn("app_auth=", set_cookie)
                self.assertIn("HttpOnly", set_cookie)
                self.assertIn("SameSite=Strict", set_cookie)
                cookie_pair = set_cookie.split(";", 1)[0]
                lresp.read()

            authed_req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/scenarios",
                headers={"Cookie": cookie_pair},
                method="GET",
            )
            with urllib.request.urlopen(authed_req, timeout=3) as aresp:
                self.assertEqual(aresp.status, 200)
                aresp.read()

        # 6. (#158) aidungeon_importer.mjs blocks trailing-dot localhost & IPv6 transition ranges
        js_check = (
            'import("./aidungeon_importer.mjs").then(m => {'
            'const urls = ["http://localhost./", "http://[64:ff9b::127.0.0.1]/", '
            '"http://[2002:7f00:0001::]/", "http://[2001:0000:4136:e378:8000:63bf:3fff:fdd2]/"];'
            'const ok = urls.every(u => m.isBlockedRequestUrl(u) === true);'
            'process.exit(ok ? 0 : 1);'
            '})'
        )
        proc = subprocess.run(["node", "-e", js_check], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_batch3_rag_isolation_context_and_delete_cascade(self):
        # 1. (#250) GET /api/stories/missing/rag returns 404 (no fallthrough to chat RAG)
        with self.assertRaises(urllib.error.HTTPError) as cm_404:
            self._req("GET", "/api/stories/nonexistent_story_b3/rag")
        self.assertEqual(cm_404.exception.code, 404)
        cm_404.exception.close()

        # 2. (#250) Chat-mode stories rejected with 400 on rag-debug, rag-migrate, rag-action
        chat_st = harness.Story(id="b3_chat", title="Chat Story", scenario_id="tavern", mode="chat")
        chat_st.segments.append(harness.Segment(id="cseg1", kind="do", text="My sapphire amulet is hidden."))
        harness.save_story(chat_st)
        server._get_rag_index().upsert_segment("b3_chat", "cseg1", "user", "My sapphire amulet is hidden.", time.time())
        for method, path, payload in (
            ("GET", "/api/stories/b3_chat/rag-debug", None),
            ("POST", "/api/stories/b3_chat/rag-migrate", {}),
            ("POST", "/api/stories/b3_chat/rag-action", {"action": "reindex"}),
        ):
            with self.assertRaises(urllib.error.HTTPError) as cm_chat:
                self._req(method, path, payload)
            self.assertEqual(cm_chat.exception.code, 400)
            cm_chat.exception.close()

        # 3. (#213) GET /api/stories/<id>/context reports RAG backend & non-zero RAG tokens
        rpg_st = harness.Story(
            id="b3_rpg",
            title="RPG RAG Context",
            scenario_id="tavern",
            lore_backend="legacy",
            story_cards=[
                harness.StoryCard(id="sc1", title="Eldoria", card_type="Location", keys="Eldoria", entry="Eldoria is a floating crystal citadel."),
            ],
            segments=[harness.Segment(id="rseg1", kind="do", text="I look up toward Eldoria.")],
        )
        harness.save_story(rpg_st)
        st_m, _ = self._req("POST", "/api/stories/b3_rpg/rag-migrate", {})
        self.assertEqual(st_m, 200)
        st_c, ctx = self._req("GET", "/api/stories/b3_rpg/context")
        self.assertEqual(st_c, 200)
        self.assertNotEqual(ctx.get("rag_mode"), "legacy")
        self.assertGreater(ctx.get("rag_used_tokens", 0), 0)

        # 4. (#157) DELETE segment & DELETE story cascade to chat_rag.db and rpg_rag.db
        st_ds, _ = self._req("DELETE", "/api/stories/b3_chat/segments/cseg1")
        self.assertEqual(st_ds, 200)
        self.assertEqual(server._get_rag_index().list_stats("b3_chat")["total_chunks"], 0)
        st_del, _ = self._req("DELETE", "/api/stories/b3_rpg")
        self.assertEqual(st_del, 200)
        self.assertEqual(server._get_rpg_rag_index().list_stats("b3_rpg")["total"], 0)

    def test_batch7_budgets_script_sync_thinking_override_and_placeholders(self):
        # #222: Response Budget uses effective_effort when reasoning_effort_override overrides "off"
        st_think = harness.Story(
            id="b7_think",
            title="Thinking Override",
            segments=[harness.Segment(id="s1", kind="opening", text="A storm brews.")],
            settings=harness.StorySettings(reasoning_effort="off", enable_thinking=False, max_tokens=200),
        )
        plan_t = harness.build_context_plan(
            st_think,
            apply_context_scripts=False,
            thinking_active=True,
            reasoning_effort_override="medium",
        )
        self.assertIn("Thinking limit: ~", plan_t["messages"][0]["content"])

        # #224: Long final segment must not drop guide/retry/frontMemory
        st_res = harness.Story(
            id="b7_reserved",
            title="Reserved Priority",
            segments=[harness.Segment(id="s1", kind="do", text="> " + ("long action words " * 300))],
            settings=harness.StorySettings(context_length=600, max_tokens=100),
            script_state={"memory": {"frontMemory": "FRONT_MARKER_KEEP"}},
        )
        plan_r = harness.build_context_plan(
            st_res,
            apply_context_scripts=False,
            guide_text="GUIDE_MARKER_KEEP",
            retry_instructions="RETRY_MARKER_KEEP",
        )
        joined_r = "\n".join(m["content"] for m in plan_r["messages"])
        self.assertIn("GUIDE_MARKER_KEEP", joined_r)
        self.assertIn("RETRY_MARKER_KEEP", joined_r)
        self.assertIn("FRONT_MARKER_KEEP", joined_r)

        # #224: pinned_lore is trimmed in Step 3 before Step 6 destroys AI Instructions
        st_pin = harness.Story(
            id="b7_pin",
            title="Pinned Overflow",
            ai_instructions="CRITICAL_AI_RULE_KEEP",
            lore_backend="rag",
            segments=[harness.Segment(id="s1", kind="do", text="> Look around.")],
            settings=harness.StorySettings(context_length=512, max_tokens=100),
        )
        rpg_rag = server._get_rpg_rag_index()
        rpg_rag.upsert_entry(
            st_pin.id,
            "card:huge_pin",
            title="Huge Pin",
            keys_text="pin",
            entry_text="Giant pinned lore filler text. " * 200,
            is_pinned=True,
            is_manual=True,
        )
        plan_p = harness.build_context_plan(
            st_pin, apply_context_scripts=False, rag_index=rpg_rag, rag_mode="hybrid"
        )
        self.assertIn("CRITICAL_AI_RULE_KEEP", plan_p["messages"][0]["content"])

        # #223: Title-only script card edit & literal "Recent Story:\n" in prose
        st_c = harness.Story(
            id="b7_card_title",
            title="Title Sync",
            story_cards=[
                harness.StoryCard(id="ct1", title="Old Title", keys="lantern", entry="A brass lantern glows.")
            ],
            segments=[
                harness.Segment(id="s1", kind="story", text="She opened the journal to Recent Story:\nChapter 1 and lit the lantern.")
            ],
            builtin_script={
                "enabled": True,
                "library": "",
                "input": "",
                "context": (
                    "const modifier = (text) => {\n"
                    "  storyCards[0].title = 'Renamed Brass Lantern';\n"
                    "  const body = text.startsWith('Recent Story:\\n') ? text.slice('Recent Story:\\n'.length) : text;\n"
                    "  return { text: body };\n"
                    "};\n"
                    "modifier(text);\n"
                ),
                "output": "",
            },
        )
        plan_c = harness.build_context_plan(st_c, apply_context_scripts=True)
        joined_c = "\n".join(m["content"] for m in plan_c["messages"])
        self.assertIn("Renamed Brass Lantern", joined_c)
        self.assertIn("Recent Story:\nChapter 1", joined_c)

        # #155: Exponential placeholder expansion is bounded & O(N) while nested templates still resolve
        t0 = time.perf_counter()
        self_ref = harness.apply_placeholders("${a}", {"a": "${a}${a}"})
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(self_ref, "${a}${a}")
        self.assertLess(elapsed_ms, 50.0)
        nested = harness.apply_placeholders("${Title of ${Name}}", {"Name": "Alice", "Title of Alice": "Doctor"})
        self.assertEqual(nested, "Doctor")

    def test_batch1_medium_server_llm_proxy_streaming_and_errors(self):
        # #217: _is_openai_reasoning_model boundary matching & _build_chat_payload reasoning_effort
        oai_cfg = {"llm_url": "https://api.openai.com/v1", "api_key": "sk-test", "provider_type": "openai_compat"}
        for bad in ("studio1-chat", "audio1", "pro3", "gpt-4o1", "gpt-4o", "gpt-4.1"):
            self.assertFalse(server._is_openai_reasoning_model(oai_cfg, bad), bad)
        for good in ("o1", "o3-mini", "o4-mini", "gpt-5", "gpt-5.1", "openai/o3-mini"):
            self.assertTrue(server._is_openai_reasoning_model(oai_cfg, good), good)

        p_gpt4o = server._build_chat_payload(
            {**oai_cfg, "model": "gpt-4o"},
            [{"role": "user", "content": "hi"}],
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
        )
        self.assertNotIn("reasoning_effort", p_gpt4o)
        p_o3 = server._build_chat_payload(
            {**oai_cfg, "model": "o3-mini"},
            [{"role": "user", "content": "hi"}],
            stream=False,
            enable_thinking=False,
            reasoning_effort="off",
        )
        self.assertEqual(p_o3.get("reasoning_effort"), "none")

        # #217: /v1 stripping for llama.cpp native endpoints (/slots, /props, /tokenize)
        self.assertEqual(server._llama_root_url("http://127.0.0.1:8080/v1/"), "http://127.0.0.1:8080")
        seen_urls: list[str] = []

        class _JsonResp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n: int = -1) -> bytes:
                return self._payload if n < 0 else self._payload[:n]

        def _fake_open(req, timeout=3.0):
            seen_urls.append(req.full_url)
            if req.full_url.endswith("/slots"):
                return _JsonResp(b'[{"id": 0, "n_ctx": 8192}, {"id": 1, "n_ctx": 8192}]')
            if req.full_url.endswith("/props"):
                return _JsonResp(b'{"default_generation_settings": {"n_ctx": 8192}}')
            if req.full_url.endswith("/tokenize"):
                return _JsonResp(b'{"tokens": [1, 2, 3]}')
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        server._clear_llm_caches()
        with mock.patch.object(server, "_safe_urlopen", side_effect=_fake_open):
            slots = server._probe_llama_slot_count({"llm_url": "http://127.0.0.1:8080/v1", "provider_type": "llama_cpp"})
            self.assertEqual(slots, 2)
            ctx, _, _ = server._probe_llama_props("http://127.0.0.1:8080/v1", "")
            self.assertEqual(ctx, 8192)
        self.assertIn("http://127.0.0.1:8080/slots", seen_urls)
        self.assertIn("http://127.0.0.1:8080/props", seen_urls)
        self.assertFalse(any("/v1/slots" in u or "/v1/props" in u for u in seen_urls))

        # #218: _ThinkTagStreamSplitter handles length-changing Unicode .lower() ('İ' -> 'i\u0307')
        splitter = server._ThinkTagStreamSplitter()
        vis1, th1 = splitter.feed("İ" * 10 + "<think>sec")
        vis2, th2 = splitter.feed("ret</think>hello")
        vis3, th3 = splitter.flush()
        self.assertEqual(vis1 + vis2 + vis3, "İ" * 10 + "hello")
        self.assertEqual(th1 + th2 + th3, "secret")

        # #218: _read_bounded_bytes does NOT fall back to unbounded read() on TypeError
        class _NoArgRead:
            def read(self):
                return b"should not be called unbounded"

        with self.assertRaises(TypeError):
            server._read_bounded_bytes(_NoArgRead(), max_bytes=16)

        # #218: _extract_upstream_error_detail extracts sanitized 4xx message
        detail = server._extract_upstream_error_detail(
            b'{"error": {"message": "invalid max_tokens\\n\\tvalue"}}',
            max_chars=200,
        )
        self.assertEqual(detail, "invalid max_tokens value")
        self.assertEqual(server._extract_upstream_error_detail(b"<html><body>Bad Request</body></html>"), "")

        # #218: _call_llm_messages_oneshot fails fast on SSRF URLError and TimeoutError
        oneshot_cfg = {"llm_url": "http://127.0.0.1:8080", "model": "test-model", "provider_type": "llama_cpp"}
        ssrf_err = urllib.error.URLError("Blocked private IP")
        ssrf_err.__cause__ = ValueError("Blocked private IP")
        with mock.patch.object(server, "_safe_urlopen", side_effect=ssrf_err) as m_open:
            with self.assertRaises(urllib.error.URLError):
                server._call_llm_messages_oneshot(
                    [{"role": "user", "content": "hi"}],
                    max_retries=2,
                    endpoint_cfg=oneshot_cfg,
                )
            self.assertEqual(m_open.call_count, 1)

        with mock.patch.object(server, "_safe_urlopen", side_effect=TimeoutError("timed out")) as m_open:
            with self.assertRaises(TimeoutError):
                server._call_llm_messages_oneshot(
                    [{"role": "user", "content": "hi"}],
                    max_retries=2,
                    endpoint_cfg=oneshot_cfg,
                )
            self.assertEqual(m_open.call_count, 1)

        # #137: JSON schema disable requires consecutive failures and expires after TTL
        server._clear_llm_caches()
        ch_cfg = {"llm_url": "https://api.openai.com/v1", "api_key": "k", "provider_type": "openai_compat"}
        self.assertTrue(server._should_use_json_schema(ch_cfg, "gpt-4o"))
        server._record_chronicle_schema_failure(ch_cfg["llm_url"], "gpt-4o")
        self.assertTrue(server._should_use_json_schema(ch_cfg, "gpt-4o"))
        server._record_chronicle_schema_failure(ch_cfg["llm_url"], "gpt-4o")
        self.assertFalse(server._should_use_json_schema(ch_cfg, "gpt-4o"))
        key = (ch_cfg["llm_url"], "gpt-4o")
        server._chronicle_schema_support[key] = (2, time.monotonic() - server._CHRONICLE_SCHEMA_DISABLE_TTL - 1.0)
        self.assertTrue(server._should_use_json_schema(ch_cfg, "gpt-4o"))

        # #181: Upload body cap covers 15MB base64, invalid base64 rejected, chat /rag 404, auto-tags sanitized
        self.assertGreaterEqual(server.MAX_UPLOAD_JSON_BODY_BYTES, 20 * 1024 * 1024)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/api/stories/nonexistent_story_xyz/rag")
            resp = conn.getresponse()
            _ = resp.read()
            self.assertEqual(resp.status, 404)

            sc = harness.create_scenario(name="AutoTag Leak Test", opening="Opening")
            with mock.patch.object(server, "generate_scenario_tags", side_effect=RuntimeError("SECRET_INTERNAL_TRACE")):
                conn.request("POST", f"/api/scenarios/{sc.id}/auto-tags", body="{}", headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                body_txt = resp.read().decode("utf-8")
                self.assertEqual(resp.status, 502)
                self.assertNotIn("SECRET_INTERNAL_TRACE", body_txt)

            st = harness.create_story_from_scenario(sc.id)
            conn.request(
                "POST",
                f"/api/stories/{st.id}/uploads",
                body=json.dumps({"name": "note.txt", "data_b64": "not!!valid@@base64"}),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            _ = resp.read()
            self.assertEqual(resp.status, 400)
        finally:
            try:
                conn.close()
            except Exception:
                pass
            httpd.shutdown()
            httpd.server_close()

    def test_batch2_medium_security_rate_limits_and_cache_busting(self):
        # #205: _validate_bind_security rejects short APP_AUTH_TOKEN on non-loopback binds
        with self.assertRaises(RuntimeError):
            server._validate_bind_security(["0.0.0.0"], env={"APP_AUTH_TOKEN": "short"}, argv=[])
        self.assertEqual(
            server._validate_bind_security(["0.0.0.0"], env={"APP_AUTH_TOKEN": "a" * 24}, argv=[]),
            ["0.0.0.0"],
        )

        # #201: _check_llm_ip blocks Alibaba metadata 100.100.100.200 and CGNAT 100.64.0.0/10
        with self.assertRaises(ValueError):
            harness.validate_llm_url("http://100.100.100.200/latest/meta-data/")
        with self.assertRaises(ValueError):
            harness.validate_llm_url("http://100.64.0.5:8080/v1")
        with mock.patch.dict(os.environ, {"ALLOW_CGNAT_LLM_HOSTS": "1"}):
            self.assertEqual(harness.validate_llm_url("http://100.64.0.5:8080/v1"), "http://100.64.0.5:8080/v1")
            # Metadata IP remains blocked even when ALLOW_CGNAT_LLM_HOSTS=1
            with self.assertRaises(ValueError):
                harness.validate_llm_url("http://100.100.100.200/v1")
        self.assertEqual(harness.validate_llm_url("http://127.0.0.1:8080/v1"), "http://127.0.0.1:8080/v1")
        with mock.patch.dict(os.environ, {"ALLOW_PRIVATE_LLM_HOSTS": "0"}):
            with self.assertRaises(ValueError):
                harness.validate_llm_url("http://127.0.0.1:8080/v1")

        # #140: index.html cache-busts /app.js and /style.css
        idx_html = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('/app.js?v=', idx_html)
        self.assertIn('/style.css?v=', idx_html)

        # #202: _GenerationJob.events is bounded and slice_events preserves cursor
        with mock.patch.object(server, "_MAX_GENERATION_JOB_EVENTS", 5):
            job = server._GenerationJob("job_cap_story")
            for i in range(12):
                job.emit("token", {"token": str(i)})
            self.assertEqual(len(job.events), 5)
            batch, next_idx = job.slice_events(0)
            self.assertEqual(len(batch), 5)
            self.assertEqual(next_idx, 12)
            self.assertEqual([b[1]["token"] for b in batch], ["7", "8", "9", "10", "11"])

        # #202: Sliding-window rate limiter & upload quota + cleanup on story delete
        limiter = server._SlidingWindowRateLimiter(max_events=2, window_seconds=60.0)
        self.assertTrue(limiter.allow("1.2.3.4"))
        self.assertTrue(limiter.allow("1.2.3.4"))
        self.assertFalse(limiter.allow("1.2.3.4"))

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            sc = harness.create_scenario(name="Upload Cleanup Scenario", opening="Opening")
            st = harness.create_story_from_scenario(sc.id)
            b64_ok = server.base64.b64encode(b"hello upload content").decode("ascii")

            # Enforce total upload disk quota (507)
            with mock.patch.object(server, "MAX_UPLOADS_TOTAL_BYTES", 5):
                conn.request(
                    "POST",
                    f"/api/stories/{st.id}/uploads",
                    body=json.dumps({"name": "note.txt", "data_b64": b64_ok}),
                    headers={"Content-Type": "application/json"},
                )
                resp = conn.getresponse()
                _ = resp.read()
                self.assertEqual(resp.status, 507)

            # Successful upload creates file on disk, and deleting story cleans it up
            conn.request(
                "POST",
                f"/api/stories/{st.id}/uploads",
                body=json.dumps({"name": "note.txt", "data_b64": b64_ok}),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            up_data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(resp.status, 200)
            stored_name = up_data["attachment"]["stored_name"]
            stored_path = server.UPLOADS_DIR / stored_name
            self.assertTrue(stored_path.is_file())

            conn.request("DELETE", f"/api/stories/{st.id}")
            resp = conn.getresponse()
            _ = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertFalse(stored_path.exists())
        finally:
            try:
                conn.close()
            except Exception:
                pass
            httpd.shutdown()
            httpd.server_close()

    def test_batch3_medium_concurrency_chronicle_lifecycle_and_atomicity(self):
        # #135: _chronicle_patch_needs_epoch_bump bumps on all mutating PATCHes except pure UI toggles
        self.assertFalse(server._chronicle_patch_needs_epoch_bump({}))
        self.assertFalse(server._chronicle_patch_needs_epoch_bump({"show_spoilers": True}))
        self.assertFalse(server._chronicle_patch_needs_epoch_bump({"config": {"show_spoilers": False}}))
        for mut_patch in (
            {"paused": True},
            {"toggle_card_lock": "c1"},
            {"config": {"offscreen_tick": False}},
            {"config": {"detect_from_inputs": False}},
            {"clock": {"day": 2, "minutes": 600}},
        ):
            self.assertTrue(server._chronicle_patch_needs_epoch_bump(mut_patch), mut_patch)

        # #136: GET /chronicle?wait=1 cap is <= 5s
        self.assertLessEqual(server._CHRONICLE_WAIT_MAX_SECONDS, 5.0)

        # #138: _ChronicleCancelHandle cancels active socket immediately on DELETE
        class _FakeSock:
            def __init__(self):
                self.closed = False
                self.shutdown_called = False

            def shutdown(self, _how):
                self.shutdown_called = True

            def close(self):
                self.closed = True

        handle = server._ChronicleCancelHandle()
        fsock = _FakeSock()
        handle.register_socket(fsock)
        handle.cancel()
        self.assertTrue(handle.cancel_event.is_set())
        self.assertTrue(fsock.shutdown_called)
        self.assertTrue(fsock.closed)
        with self.assertRaises(OSError):
            handle.register_socket(_FakeSock())

        # #179: Global generation concurrency semaphore returns "capacity" -> HTTP 429 when saturated
        with mock.patch.object(server, "_generation_jobs_sem", threading.BoundedSemaphore(1)):
            j1, c1 = server._reserve_generation_job_for_stream("cap_story_1")
            self.assertIsNotNone(j1)
            self.assertEqual(c1, "")
            j2, c2 = server._reserve_generation_job_for_stream("cap_story_2")
            self.assertIsNone(j2)
            self.assertEqual(c2, "capacity")
            server._release_generation_job("cap_story_1", j1)
            j3, c3 = server._reserve_generation_job_for_stream("cap_story_2")
            self.assertIsNotNone(j3)
            self.assertEqual(c3, "")
            server._release_generation_job("cap_story_2", j3)

        # #219: HTTP endpoint checks (PATCH /chronicle 400 on non-Chronicle, rag-action card_id, PATCH /stories generating 409)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.RPGRequestHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            sc = harness.create_scenario(name="Batch3 Non-Chronicle", opening="Opening scene.")
            st = harness.create_story_from_scenario(sc.id)
            st.attached_scripts = []
            harness.save_story(st)

            # PATCH /chronicle on non-Chronicle story returns 400
            conn.request(
                "PATCH",
                f"/api/stories/{st.id}/chronicle",
                body=json.dumps({"clock": {"day": 5, "minutes": 600}}),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            _ = resp.read()
            self.assertEqual(resp.status, 400)

            # POST /rag-action create preserves custom card_id from entry_key
            conn.request(
                "POST",
                f"/api/stories/{st.id}/rag-action",
                body=json.dumps({
                    "action": "create",
                    "entry_key": "card:custom_id_42",
                    "title": "Custom Lore",
                    "entry_text": "Ancient vault.",
                }),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(resp.status, 200)
            self.assertEqual(data["entry"]["card_id"], "custom_id_42")

            # PATCH /api/stories/<id> returns 409 while generating
            j_gen, _ = server._reserve_generation_job_for_stream(st.id)
            try:
                conn.request(
                    "PATCH",
                    f"/api/stories/{st.id}",
                    body=json.dumps({"title": "Mid-Gen Edit"}),
                    headers={"Content-Type": "application/json"},
                )
                resp = conn.getresponse()
                _ = resp.read()
                self.assertEqual(resp.status, 409)
            finally:
                if j_gen is not None:
                    server._release_generation_job(st.id, j_gen)
        finally:
            try:
                conn.close()
            except Exception:
                pass
            httpd.shutdown()
            httpd.server_close()

    def test_batch8_harness_validation_and_bounds(self):
        import chronicle
        # #226: nonexistent explicit scenario_id raises; scan_segments<=0 returns []; snapshot handles None
        with self.assertRaises(ValueError):
            harness.create_story_from_scenario(scenario_id="does-not-exist-xyz")
        st = harness.Story(
            id="b8_test",
            title="B8",
            segments=[harness.Segment(id="s1", kind="ai", text="Alpha tower stands tall.")],
            story_cards=[harness.StoryCard(id="c1", title="Tower", keys="alpha", entry="Tall stone tower.")],
        )
        self.assertEqual(harness._score_triggered_story_cards(st, scan_segments=0), [])
        harness._restore_story_snapshot(st, {"segments": [], "last_summarized_count": None, "last_memory_bank_count": "bad"})
        self.assertEqual(st.last_summarized_count, 0)
        self.assertEqual(st.last_memory_bank_count, 0)

        # #226: import_story_cards_aidungeon lowercases keys for dedup
        stats = harness.import_story_cards_aidungeon(
            st,
            [
                {"keys": "Alice", "value": "A mage."},
                {"keys": "alice", "value": "A mage."},
            ],
        )
        self.assertEqual(stats["imported"], 1)
        self.assertEqual(stats["duplicates"], 1)

        # #175: create_scenario rejects non-dict story_cards; import_aidungeon_json handles non-dict details.state
        with self.assertRaises(ValueError):
            harness.create_scenario(name="Bad", story_cards=["not-a-dict"])
        sc = harness.import_aidungeon_json({"details": {"title": "T", "state": "not-a-dict"}}, save=False)
        self.assertEqual(sc.name, "T")
        with self.assertRaises(ValueError):
            harness.create_story_from_scenario(scenario_id="", title=123)  # type: ignore[arg-type]

        # #203: _safe_int rejects inf; JSON repair handles deep nesting & NaN; day clamped; choice tree bounded
        self.assertEqual(harness._safe_int(float("inf"), 7), 7)
        self.assertEqual(chronicle._safe_int(float("inf"), 7), 7)
        obj, info = chronicle.parse_json_object_with_info('{"a":' * 2000 + "1" + "}" * 2000)
        self.assertIsNone(obj)
        self.assertEqual(info["error"], "nesting too deep")
        obj_nan, _ = chronicle.parse_json_object_with_info('{"a": NaN}')
        self.assertIsNone(obj_nan)
        ch = chronicle.ensure_chronicle_state(st)
        chronicle.apply_manual_override(st, {"clock": {"day": 10**20}})
        self.assertEqual(ch["clock"]["day"], chronicle._MAX_DAY)
        wide = [{"label": f"c{i}", "choices": [{"label": f"sub{j}"} for j in range(30)]} for i in range(60)]
        norm = harness._normalize_choices_tree(wide)
        self.assertLessEqual(len(norm), 50)

        # #204: _SCRIPT_RE_AC_TEXT does not stall on long unclosed bracket; contractions preserved
        self.assertIsNone(harness._SCRIPT_RE_AC_TEXT.search("[" + " " * 20000))
        self.assertEqual(
            harness.format_player_text("do", "I'm saying 'don't touch my blade'"),
            "You're saying 'don't touch my blade'",
        )

        # #134: _push_bounded_snapshot excludes chronicle_checkpoints
        st.script_state = {"chronicle": {"initialized": True}, "chronicle_checkpoints": [{"seg_id": "s1"}]}
        stack = harness._push_bounded_snapshot([], st)
        self.assertNotIn("chronicle_checkpoints", stack[0]["script_state"])

    def test_batch9_db_hardening_and_perf(self):
        import os
        import stat
        import tempfile
        import db as db_mod

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data_dir = base / "data"
            db_path = data_dir / "app.db"

            # #200: symlink DB rejected
            real_db = base / "real.db"
            real_db.write_bytes(b"")
            sym_db = base / "sym.db"
            os.symlink(real_db, sym_db)
            with self.assertRaises(RuntimeError):
                db_mod._connect(sym_db)

            # #200: fresh DB created 0o600 inside 0o700 dir
            conn = db_mod._connect(db_path)
            conn.close()
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(os.lstat(data_dir).st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(os.lstat(db_path).st_mode), 0o600)

            # #174: corrupt non-empty summary JSON recovers from scenarios.data
            sc_data = {"id": "sc_corrupt", "name": "Recovered", "opening": "Hi", "created_at": 1.0, "updated_at": 2.0}
            conn = db_mod._connect(db_path)
            conn.execute(
                "INSERT INTO scenarios (id, name, scenario_type, created_at, updated_at, summary, data) VALUES (?, ?, 'story', 1, 2, ?, ?)",
                ("sc_corrupt", "Recovered", "{bad", json.dumps(sc_data)),
            )
            # #221: list_story_rows filters non-object rows via prefix check
            conn.execute(
                "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, 1, 'ok', 10.0, ?)",
                ("st_obj", "Obj", json.dumps({"id": "st_obj", "title": "Obj"})),
            )
            conn.execute(
                "INSERT INTO stories (id, title, segment_count, preview, updated_at, data) VALUES (?, ?, 1, 'arr', 20.0, ?)",
                ("st_arr", "Arr", "[1,2,3]"),
            )
            conn.commit()
            conn.close()

            summaries = db_mod.list_scenario_summaries(db_path)
            self.assertEqual([s["id"] for s in summaries], ["sc_corrupt"])
            stories = db_mod.list_story_rows(db_path)
            self.assertEqual([s["id"] for s in stories], ["st_obj"])

        # #200: preset string length caps
        presets = harness._normalize_presets([{
            "name": "n" * 500,
            "llm_url": "http://127.0.0.1:8080",
            "model": "m" * 500,
            "api_key": "k" * 1000,
        }])
        self.assertEqual(len(presets), 1)
        self.assertEqual(len(presets[0]["name"]), harness._MAX_PRESET_NAME_LEN)
        self.assertEqual(len(presets[0]["model"]), harness._MAX_MODEL_LEN)
        self.assertEqual(len(presets[0]["api_key"]), harness._MAX_API_KEY_LEN)

    def test_batch10_importers_and_deps(self):
        import rag as rag_mod
        import subprocess
        import tempfile

        # #178: import_aidungeon_json caps story cards at 500
        many_cards = [{"keys": f"k{i}", "value": f"v{i}", "title": f"C{i}"} for i in range(600)]
        sc = harness.import_aidungeon_json({"details": {"title": "Big"}, "storyCards": many_cards}, save=False)
        self.assertLessEqual(len(sc.story_cards), 500)

        # #177: missing node raises FileNotFoundError
        with mock.patch.object(subprocess, "Popen", side_effect=FileNotFoundError("node")):
            with self.assertRaises(FileNotFoundError):
                harness.fetch_aidungeon_url_payload("abc123")

        # #182: missing pdftotext logs warning and returns ""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as tf:
            with mock.patch.object(subprocess, "Popen", side_effect=FileNotFoundError("pdftotext")):
                txt = rag_mod._extract_pdf_text(Path(tf.name))
                self.assertEqual(txt, "")


if __name__ == "__main__":
    unittest.main()
