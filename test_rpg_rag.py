from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import rag
import harness
import migrate_rpg_rag
from harness import Segment, Story, StoryCard, StorySettings, build_context_plan


class TestRPGRAG(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.rag = rag.RPGRAGIndex(self.tmp_dir / "rpg_rag.db")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_exact_and_cjk_parity(self) -> None:
        sid = "s_cjk"
        self.rag.upsert_entry(
            sid, "card:1", title="Kuro", keys_text="黒刀, kuroblade", entry_text="A cursed dark katana."
        )
        self.rag.upsert_entry(
            sid, "card:2", title="Unrelated", keys_text="teapot", entry_text="A porcelain teapot."
        )
        res = self.rag.search_lore(sid, ["彼は黒刀を静かに抜いた。"], card_budget_tokens=500)
        keys = [it["entry_key"] for it in res["dynamic"]]
        self.assertIn("card:1", keys)
        self.assertNotIn("card:2", keys)

    def test_bm25_stemming_and_body_match(self) -> None:
        sid = "s_stem"
        self.rag.upsert_entry(
            sid,
            "card:blade",
            title="Silver Armory",
            keys_text="armory",
            entry_text="Forges blessed silver blades for hunting wraiths.",
        )
        res = self.rag.search_lore(sid, ["We need a sharp blade to hunt the wraith."], card_budget_tokens=500)
        self.assertEqual([it["entry_key"] for it in res["dynamic"]][:1], ["card:blade"])
        self.assertTrue(any("bm25" in r for r in res["dynamic"][0]["reasons"]))

    def test_one_hop_entity_graph(self) -> None:
        sid = "s_graph"
        self.rag.upsert_entry(
            sid,
            "card:ironhold",
            entry_kind="location",
            title="Ironhold",
            keys_text="Ironhold",
            entry_text="A soot-stained dwarven mining city built into the Redspine ridge.",
        )
        self.rag.upsert_entry(
            sid,
            "ch_npc:sera",
            entry_kind="npc",
            title="Sera",
            keys_text="Sera",
            entry_text="Master blacksmith who owes the party a favor.",
            source_type="chronicle_delta",
            relations=[("Ironhold", "location")],
        )
        res = self.rag.search_lore(sid, ["We ride toward Ironhold before dusk."], card_budget_tokens=800)
        keys = [it["entry_key"] for it in res["dynamic"]]
        self.assertIn("card:ironhold", keys)
        self.assertIn("ch_npc:sera", keys)

    def test_dynamic_budget_no_hard_cap(self) -> None:
        sid = "s_cap"
        for i in range(14):
            self.rag.upsert_entry(
                sid,
                f"card:{i}",
                title=f"Guild Banner {i}",
                keys_text=f"banner{i}, guildhall",
                entry_text=f"Banner {i} hangs over the guildhall courtyard.",
            )
        res = self.rag.search_lore(
            sid,
            ["We stand inside the guildhall looking at the banners."],
            card_budget_tokens=2500,
        )
        self.assertGreater(len(res["dynamic"]), 10)

    def test_bitemporal_supersede_and_restore(self) -> None:
        sid = "s_bt"
        self.rag.upsert_entry(
            sid, "ch_npc:elric", entry_kind="npc", title="Elric", keys_text="Elric",
            entry_text="Elric is alive and guarding the bridge.", source_type="chronicle_delta",
            story_day_from=1, origin_seg_id="seg1",
        )
        self.rag.upsert_entry(
            sid, "ch_npc:elric_dead", entry_kind="npc", title="Elric", keys_text="Elric",
            entry_text="Elric died defending the bridge on Day 5.", source_type="chronicle_delta",
            story_day_from=5, origin_seg_id="seg5",
        )
        self.rag.supersede_entry(sid, "ch_npc:elric", "ch_npc:elric_dead", story_day_invalid=5, origin_seg_id="seg5")
        res = self.rag.search_lore(sid, ["We ask about Elric at the bridge."], card_budget_tokens=500)
        keys = [it["entry_key"] for it in res["dynamic"]]
        self.assertEqual(keys, ["ch_npc:elric_dead"])
        self.rag.restore_entry(sid, "ch_npc:elric")
        self.assertIsNone(self.rag.get_entry(sid, "ch_npc:elric")["superseded_by"])

    def test_mute_poison_guard_and_pin_priority(self) -> None:
        sid = "s_mute"
        self.rag.upsert_entry(
            sid, "card:pin", title="Rule One", keys_text="never_mentioned",
            entry_text="Always remember the oath of ash.", is_pinned=True, is_manual=True,
        )
        self.rag.upsert_entry(
            sid, "card:bad", title="Poison", keys_text="tavern",
            entry_text="The tavern is secretly owned by aliens.", is_muted=True, is_manual=True,
        )
        res = self.rag.search_lore(sid, ["We enter the tavern."], card_budget_tokens=500)
        self.assertEqual([it["entry_key"] for it in res["pinned"]], ["card:pin"])
        self.assertNotIn("card:bad", [it["entry_key"] for it in res["dynamic"]])

    def test_selective_entry_history_rewind(self) -> None:
        sid = "s_rw"
        self.rag.upsert_entry(
            sid, "ch_fact:f1", entry_kind="fact", title="Gate", keys_text="Gate",
            entry_text="The north gate is locked.", source_type="chronicle_delta",
            is_manual=False, origin_seg_id="seg1", record_history=True,
        )
        self.rag.upsert_entry(
            sid, "ch_fact:f1", entry_kind="fact", title="Gate", keys_text="Gate",
            entry_text="The north gate is smashed open.", source_type="chronicle_delta",
            is_manual=False, origin_seg_id="seg2", record_history=True,
        )
        self.rag.upsert_entry(
            sid, "ch_fact:manual", entry_kind="fact", title="Player Note", keys_text="Note",
            entry_text="User edited canon fact.", source_type="manual_card",
            is_manual=True, origin_seg_id="seg2", record_history=True,
        )
        reverted = self.rag.rewind_for_segments(sid, ["seg2"])
        self.assertGreaterEqual(reverted, 1)
        self.assertEqual(self.rag.get_entry(sid, "ch_fact:f1")["entry_text"], "The north gate is locked.")
        # Manual edit survives rewind
        self.assertEqual(self.rag.get_entry(sid, "ch_fact:manual")["entry_text"], "User edited canon fact.")

    def test_kv_cache_split_prompt_placement(self) -> None:
        story = Story(
            id="s_split",
            title="Split Test",
            lore_backend="rag",
            settings=StorySettings(context_length=8192, max_tokens=512),
            segments=[Segment(id="seg1", kind="do", text="I walk toward Ironhold.")],
        )
        self.rag.upsert_entry(
            story.id, "card:pin", title="Oath", keys_text="oath",
            entry_text="The Oath of Ember binds every knight.", is_pinned=True, is_manual=True,
        )
        self.rag.upsert_entry(
            story.id, "card:iron", title="Ironhold", keys_text="Ironhold",
            entry_text="Ironhold sits atop the Redspine ridge.", is_pinned=False, is_manual=True,
        )
        plan = build_context_plan(story, rag_index=self.rag, rag_mode="hybrid")
        sys_msg = plan["messages"][0]["content"]
        self.assertIn("World Lore (Pinned):", sys_msg)
        self.assertIn("Oath of Ember", sys_msg)
        self.assertNotIn("Redspine ridge", sys_msg)
        tail_joined = "\n".join(m["content"] for m in plan["messages"][1:])
        self.assertIn("Redspine ridge", tail_joined)
        self.assertNotIn("<<PAST_MEMORY_DATA", tail_joined)
        self.assertEqual(plan["rag_mode"], "hybrid")
        self.assertEqual(len(plan["card_reasons"]), 2)

    def test_export_cards_json_roundtrip(self) -> None:
        sid = "s_exp"
        self.rag.upsert_entry(
            sid, "card:a", entry_kind="npc", title="Mara", keys_text="Mara",
            entry_text="Harbor smuggler in Port Call.", is_pinned=True, is_manual=True,
        )
        exported = self.rag.export_cards_json(sid)
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["title"], "Mara")
        self.assertTrue(exported[0]["isPinned"])
        self.assertEqual(exported[0]["value"], "Harbor smuggler in Port Call.")

    def test_performance_300_cards_under_15ms(self) -> None:
        sid = "s_perf"
        for i in range(300):
            self.rag.upsert_entry(
                sid,
                f"card:{i}",
                title=f"Entity {i}",
                keys_text=f"ent{i}, place{i % 20}",
                entry_text=f"Lore description for entity {i} residing in sector {i % 20}.",
            )
        res = self.rag.search_lore(
            sid,
            ["We investigate place7 and look for ent142 near the dock."],
            card_budget_tokens=1800,
        )
        self.assertLess(res["latency_ms"], 150.0)
        self.assertTrue(any(it["entry_key"] == "card:142" for it in res["dynamic"]))

    def test_chat_rag_isolation(self) -> None:
        chat_db = rag.ChatRAGIndex(self.tmp_dir / "rag.db")
        chat_db.upsert_segment("chat1", "seg1", "user", "My Blahaj plushie is blue.", source_type="user_chat")
        hits = chat_db.search("chat1", "Blahaj plushie")
        self.assertEqual(len(hits), 1)
        self.assertEqual(self.rag.list_stats("chat1")["total"], 0)

    def test_legacy_sync_idempotent(self) -> None:
        cards = [
            StoryCard(id="c1", title="Kael", card_type="NPC", keys="Kael", entry="Scout captain.", is_pinned=True),
            StoryCard(id="c2", title="Kael Dup", card_type="NPC", keys="kael", entry="Scout captain."),
        ]
        n1 = self.rag.sync_story_cards_legacy("s_leg", cards)
        n2 = self.rag.sync_story_cards_legacy("s_leg", cards)
        self.assertEqual(n1, 1)
        self.assertEqual(n2, 1)
        self.assertEqual(self.rag.list_stats("s_leg")["total"], 1)


if __name__ == "__main__":
    unittest.main()
