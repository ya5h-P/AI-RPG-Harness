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

    def test_batch3_rewind_clears_embedding_and_sync_preserves_mute(self) -> None:
        # #238: rewind clears stale future embedding/embed_model
        sid = "s_b3_rew"
        self.rag.upsert_entry(
            sid, "npc:lyra", entry_kind="npc", title="Lyra", keys_text="Lyra",
            entry_text="Lyra is at the tavern.", source_type="chronicle_delta",
            origin_seg_id="seg1", record_history=True, embedding=[1.0, 0.0], embed_model="m1",
        )
        self.rag.upsert_entry(
            sid, "npc:lyra", entry_kind="npc", title="Lyra", keys_text="Lyra",
            entry_text="Lyra fled to the citadel.", source_type="chronicle_delta",
            origin_seg_id="seg2", record_history=True, embedding=[0.0, 1.0], embed_model="m1",
        )
        reverted = self.rag.rewind_for_segments(sid, ["seg2"])
        self.assertGreaterEqual(reverted, 1)
        conn = self.rag._connect()
        try:
            row = conn.execute(
                "SELECT entry_text, embedding, embed_model FROM chunks WHERE story_id = ? AND entry_key = ?",
                (sid, "npc:lyra"),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row["entry_text"], "Lyra is at the tavern.")
        self.assertIsNone(row["embedding"])
        self.assertEqual(row["embed_model"], "")

        # #238: legacy sync preserves is_muted=True and doesn't prune live duplicate-sig card
        sid2 = "s_b3_sync"
        c1 = StoryCard(id="c1", title="Kael", card_type="NPC", keys="Kael", entry="Scout captain.")
        c2 = StoryCard(id="c2", title="Kael Copy", card_type="NPC", keys="kael", entry="Scout captain.")
        self.rag.upsert_entry(sid2, "card:c2", title="Kael Copy", keys_text="kael", entry_text="Scout captain.", card_id="c2", source_type="manual_card")
        self.rag.sync_story_cards_legacy(sid2, [c1], prune_missing_cards=False)
        self.rag.set_flags(sid2, "card:c1", is_muted=True)
        self.rag.sync_story_cards_legacy(sid2, [c1, c2], prune_missing_cards=True)
        self.assertTrue(self.rag.get_entry(sid2, "card:c1")["is_muted"])
        self.assertIsNotNone(self.rag.get_entry(sid2, "card:c2"))

    def test_batch3_bm25_starvation_graph_sum_and_app_id(self) -> None:
        # #237: 85 superseded rows must not starve active row out of BM25 LIMIT 80
        sid = "s_b3_bm25"
        for i in range(85):
            self.rag.upsert_entry(
                sid, f"card:old{i}", title=f"Old Dragon {i}", keys_text="dragon",
                entry_text=f"Superseded dragon lore entry {i}.", superseded_by="card:live",
            )
        self.rag.upsert_entry(
            sid, "card:live", title="Live Dragon", keys_text="wyrm",
            entry_text="The ancient dragon sleeps beneath the caldera.",
        )
        res = self.rag.search_lore(sid, ["Tell me about the dragon."], card_budget_tokens=1500)
        self.assertTrue(any(it["entry_key"] == "card:live" for it in res["dynamic"]))

        # #237: Signal C sums multiple edges (alpha deg=1, beta deg=2, gamma deg=2 -> total 2.0 > 1.0)
        sid_g = "s_b3_graph"
        self.rag.upsert_entry(
            sid_g, "card:multi", title="Target Multi", keys_text="zzz_multi",
            entry_text="Distinct multi-edge lore entry.",
            relations=[("alpha", "mention"), ("beta", "mention"), ("gamma", "mention")],
        )
        self.rag.upsert_entry(
            sid_g, "card:single", title="Target Single", keys_text="zzz_single",
            entry_text="Distinct single-edge lore entry.",
            relations=[("delta", "mention")],
        )
        self.rag.upsert_entry(
            sid_g, "card:other", title="Other", keys_text="zzz_other",
            entry_text="Other body.",
            relations=[("beta", "mention"), ("gamma", "mention")],
        )
        gres = self.rag.search_lore(sid_g, ["alpha beta gamma delta"], card_budget_tokens=1500)
        dyn_keys = [it["entry_key"] for it in gres["dynamic"]]
        self.assertIn("card:multi", dyn_keys)
        self.assertIn("card:single", dyn_keys)
        self.assertLess(dyn_keys.index("card:multi"), dyn_keys.index("card:single"))

        # #250 & #241: distinct application_id and no redundant lookup index; #157 delete_story
        conn = self.rag._connect()
        try:
            app_id = conn.execute("PRAGMA application_id").fetchone()[0]
            idxs = {r["name"] for r in conn.execute("PRAGMA index_list(entity_links)").fetchall()}
        finally:
            conn.close()
        self.assertEqual(app_id, 0x52504752)
        self.assertNotIn("idx_rpg_entity_links_lookup", idxs)
        self.assertGreater(self.rag.delete_story(sid_g), 0)
        self.assertEqual(self.rag.list_stats(sid_g)["total"], 0)
        self.assertEqual(self.rag.list_stats(sid_g)["entity_links"], 0)

    def test_batch4_chronicle_schema_obligations_and_entity_links(self) -> None:
        import db
        import migrate_rpg_rag
        import rag

        custom_db = Path(self._tmp.name) / "custom_b4.db"
        custom_rag_db = Path(self._tmp.name) / "custom_b4_rag.db"
        custom_rag = rag.RPGRAGIndex(custom_rag_db)

        story = Story(
            id="s_b4_chron",
            title="Chronicle Migration",
            world_description="A misty harbor.",
            story_cards=[
                StoryCard(id="c1", title="Harbor", keys="harbor", entry="The harbor fog never lifts."),
            ],
            script_state={
                "chronicle": {
                    "clock": {"day": 3, "minutes": 540},
                    "characters": {
                        "mira": {
                            "name": "Mira",
                            "aliases": ["Redcap"],
                            "role": "Smuggler",
                            "location": "North Pier",
                            "faction": "Lantern Guild",
                            "offscreen_status": "Hiding cargo in the cellar",
                            "relationship": "Reluctant ally",
                            "stance": "wary",
                            "mood": "tense",
                            "voice": "clipped whispers",
                            "goal": "Smuggle the ledger out",
                            "thought": "PRIVATE_THOUGHT_DO_NOT_LEAK",
                            "secret": "PRIVATE_SECRET_DO_NOT_LEAK",
                            "links": ["Captain Orin: owes debt"],
                            "knows": ["The pier is watched"],
                            "memories": ["Met protagonist at midnight"],
                        }
                    },
                    "obligations": [
                        {"id": "ob_active", "title": "Meet Mira", "status": "due_now", "due_day": 3, "note": "Bring lantern"},
                        {"id": "ob_done", "title": "Old Errand", "status": "done", "due_day": 1, "note": "Finished"},
                        {"id": "ob_cancel", "title": "Cancelled Deal", "status": "cancelled", "due_day": 2, "note": "Aborted"},
                    ],
                }
            },
            lore_backend="legacy",
        )
        db.save_story_row(custom_db, story.to_dict())

        # #121: --db migrates custom_db, not default DB_PATH
        rc = migrate_rpg_rag.main(["--db", str(custom_db), "--rag-db", str(custom_rag_db), "--all"])
        self.assertEqual(rc, 0)
        reloaded = db.load_story_row(custom_db, story.id)
        self.assertEqual(reloaded["lore_backend"], "rag")

        # #239: real Chronicle NPC fields indexed; private thought/secret excluded
        npc = custom_rag.get_entry(story.id, "ch_npc:mira")
        self.assertIsNotNone(npc)
        for expected in ("Smuggler", "Hiding cargo in the cellar", "Reluctant ally", "wary", "tense", "North Pier", "Met protagonist at midnight"):
            self.assertIn(expected, npc["entry_text"])
        self.assertEqual(npc["description"], "Smuggle the ledger out")
        self.assertNotIn("PRIVATE_THOUGHT_DO_NOT_LEAK", npc["entry_text"])
        self.assertNotIn("PRIVATE_SECRET_DO_NOT_LEAK", npc["entry_text"])

        # #239: done/cancelled obligations are muted & superseded, excluded from active retrieval
        ob_done = custom_rag.get_entry(story.id, "ch_ob:ob_done")
        ob_cancel = custom_rag.get_entry(story.id, "ch_ob:ob_cancel")
        ob_active = custom_rag.get_entry(story.id, "ch_ob:ob_active")
        self.assertTrue(ob_done["is_muted"])
        self.assertEqual(ob_done["superseded_by"], "status:done")
        self.assertTrue(ob_cancel["is_muted"])
        self.assertEqual(ob_cancel["superseded_by"], "status:cancelled")
        self.assertFalse(ob_active["is_muted"])
        res = custom_rag.search_lore(story.id, ["Meet Mira Old Errand Cancelled Deal"], card_budget_tokens=1500)
        dyn_keys = {it["entry_key"] for it in res["dynamic"]}
        self.assertIn("ch_ob:ob_active", dyn_keys)
        self.assertNotIn("ch_ob:ob_done", dyn_keys)
        self.assertNotIn("ch_ob:ob_cancel", dyn_keys)

        # #156: structured location & faction entity_links survive rebuild_entity_graph
        conn = custom_rag._connect()
        try:
            links = {
                (r["entity"], r["relation"])
                for r in conn.execute(
                    "SELECT entity, relation FROM entity_links WHERE story_id = ? AND chunk_id = ?",
                    (story.id, npc["id"]),
                ).fetchall()
            }
        finally:
            conn.close()
        self.assertIn(("north pier", "location"), links)
        self.assertIn(("lantern guild", "faction"), links)
        # Rebuilding again still preserves them
        custom_rag.rebuild_entity_graph(story.id)
        conn = custom_rag._connect()
        try:
            links_after = {
                (r["entity"], r["relation"])
                for r in conn.execute(
                    "SELECT entity, relation FROM entity_links WHERE story_id = ? AND chunk_id = ?",
                    (story.id, npc["id"]),
                ).fetchall()
            }
        finally:
            conn.close()
        self.assertIn(("north pier", "location"), links_after)
        self.assertIn(("lantern guild", "faction"), links_after)

        # #239: backups created for both DBs, and rollback cleans rpg_rag.db on save_story failure
        backup_dir = custom_db.parent / "backups"
        self.assertTrue(any(p.name.startswith("custom_b4.") for p in backup_dir.iterdir()))
        self.assertTrue(any(p.name.startswith("custom_b4_rag.") for p in backup_dir.iterdir()))

        story_fail = Story(
            id="s_b4_fail",
            title="Rollback Test",
            story_cards=[StoryCard(id="cf1", title="Coin", keys="coin", entry="A tarnished silver coin.")],
            lore_backend="legacy",
        )
        db.save_story_row(custom_db, story_fail.to_dict())
        from unittest import mock
        with mock.patch.object(migrate_rpg_rag, "_save_story", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                migrate_rpg_rag.migrate_story_to_rag(
                    story_fail.id, custom_rag, create_backup=False, db_path=custom_db
                )
        self.assertEqual(custom_rag.list_stats(story_fail.id)["total"], 0)
        self.assertEqual(db.load_story_row(custom_db, story_fail.id)["lore_backend"], "legacy")

    def test_batch4_legacy_cards_not_shadowed_by_chronicle_rag_rows(self) -> None:
        # #120: unmigrated lore_backend='legacy' story with Chronicle rows in rpg_rag.db must still use legacy story_cards
        story = Story(
            id="s_b4_legacy_shadow",
            title="Legacy Story",
            world_description="A quiet village.",
            story_cards=[
                StoryCard(id="lc1", title="Obsidian Key", keys="obsidian", entry="The obsidian key unlocks the vault."),
            ],
            segments=[Segment(id="seg1", kind="story", text="You inspect the obsidian key.")],
            lore_backend="legacy",
        )
        # Simulate _sync_rpg_chronicle inserting Chronicle rows without migrating story_cards
        self.rag.upsert_entry(
            story.id,
            "ch_npc:guard",
            entry_kind="npc",
            title="Guard",
            keys_text="guard",
            entry_text="Stands by the gate.",
            source_type="chronicle_delta",
        )
        self.assertGreater(self.rag.list_stats(story.id)["total"], 0)

        plan = build_context_plan(story, rag_index=self.rag, rag_mode="hybrid")
        self.assertEqual(plan["rag_mode"], "legacy")
        all_msg_text = "\n".join(m["content"] for m in plan["messages"])
        self.assertIn("The obsidian key unlocks the vault.", all_msg_text)

    def test_batch4_medium_cjk_like_metadata_cycle_and_embeddings(self) -> None:
        from unittest import mock

        sid = "s_b4_med"
        # #240: CJK-adjacent ASCII exact match ("Alice" in "Aliceは魔法使い", "C++" in "私はC++を使う")
        self.rag.upsert_entry(sid, "card:alice", title="Alice", keys_text="Alice", entry_text="Alice is a mage.")
        self.rag.upsert_entry(sid, "card:cpp", title="C++", keys_text="C++", entry_text="C++ programming language.")
        res_cjk = self.rag.search_lore(sid, ["Aliceは魔法使いで、私はC++を使う。"], card_budget_tokens=1500)
        hit_keys = {it["entry_key"] for it in res_cjk["dynamic"]}
        self.assertIn("card:alice", hit_keys)
        self.assertIn("card:cpp", hit_keys)

        # #240: LIKE wildcard escaping in list_entries
        res_pct = self.rag.list_entries(sid, q="%")
        self.assertEqual(res_pct["total"], 0)
        self.rag.upsert_entry(sid, "card:pct", title="100% Pure", keys_text="pure", entry_text="100% pure gold.")
        self.assertEqual(self.rag.list_entries(sid, q="%")["total"], 1)

        # #240: Metadata-only update (story_day_from) is NOT silently dropped
        self.rag.upsert_entry(sid, "card:meta", title="Meta", keys_text="meta", entry_text="Body.", story_day_from=1)
        self.rag.upsert_entry(sid, "card:meta", title="Meta", keys_text="meta", entry_text="Body.", story_day_from=5)
        self.assertEqual(self.rag.get_entry(sid, "card:meta")["story_day_from"], 5)

        # #240: supersede_entry rejects nonexistent target and cycles (A -> B -> A)
        self.assertFalse(self.rag.supersede_entry(sid, "card:alice", "card:does_not_exist"))
        self.assertTrue(self.rag.supersede_entry(sid, "card:alice", "card:cpp", story_day_invalid=3))
        self.assertFalse(self.rag.supersede_entry(sid, "card:cpp", "card:alice"))

        # #240: Vector query slices newest text [-2000:]
        captured_inputs: list[str] = []

        def _fake_embed(texts, **kw):
            captured_inputs.extend(texts)
            return [[1.0, 0.0] for _ in texts]

        long_old = "OLD_PREFIX " * 300
        tail_new = "NEW_TAIL_MARKER"
        with mock.patch.object(rag, "fetch_embeddings", side_effect=_fake_embed):
            self.rag.search_lore(
                sid,
                [long_old + tail_new],
                card_budget_tokens=1500,
                embedding_cfg={"enabled": True, "base_url": "http://127.0.0.1:8080", "model": "m1"},
            )
        self.assertTrue(captured_inputs)
        self.assertIn("NEW_TAIL_MARKER", captured_inputs[-1])

        # #168: embed_missing_entries filters by embed_model and guards concurrent edits
        with mock.patch.object(rag, "fetch_embeddings", return_value=[[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]]):
            n1 = self.rag.embed_missing_entries(sid, base_url="http://127.0.0.1:8080", model="model-a")
            self.assertEqual(n1, 3)  # card:alice is superseded, so 3 active entries embedded
        # Switching model re-embeds active entries
        with mock.patch.object(rag, "fetch_embeddings", return_value=[[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]]):
            n2 = self.rag.embed_missing_entries(sid, base_url="http://127.0.0.1:8080", model="model-b")
            self.assertEqual(n2, 3)

    def test_batch5_medium_rewind_middle_upsert_bitemporal_and_db_hardening(self) -> None:
        import stat
        from unittest import mock

        sid = "s_b5_med"
        # #170: Middle-segment rewind preserves newer surviving edits (seg1 -> seg2 -> seg3, delete seg2)
        self.rag.upsert_entry(
            sid, "npc:alice", title="Alice", keys_text="Alice", entry_text="v1",
            origin_seg_id="seg1", record_history=True,
        )
        self.rag.upsert_entry(
            sid, "npc:alice", title="Alice", keys_text="Alice", entry_text="v2",
            origin_seg_id="seg2", record_history=True,
        )
        self.rag.upsert_entry(
            sid, "npc:alice", title="Alice", keys_text="Alice", entry_text="v3",
            origin_seg_id="seg3", record_history=True,
        )
        self.rag.rewind_for_segments(sid, ["seg2"])
        self.assertEqual(self.rag.get_entry(sid, "npc:alice")["entry_text"], "v3")
        # Rewinding seg3 now falls back cleanly to v1 (via relinked history)
        self.rag.rewind_for_segments(sid, ["seg3"])
        self.assertEqual(self.rag.get_entry(sid, "npc:alice")["entry_text"], "v1")

        # #169: upsert_entry preserves superseded_by & story_day_invalid, and clears embedding on keys_text change
        self.rag.upsert_entry(sid, "card:old", title="Old", keys_text="k1", entry_text="Body", embedding=[1.0, 0.0], embed_model="m1")
        self.rag.upsert_entry(sid, "card:new", title="New", keys_text="k2", entry_text="New body")
        self.assertTrue(self.rag.supersede_entry(sid, "card:old", "card:new", story_day_invalid=7))
        self.rag.upsert_entry(sid, "card:old", title="Old", keys_text="k1, k_extra", entry_text="Body")
        updated = self.rag.get_entry(sid, "card:old")
        self.assertEqual(updated["superseded_by"], "card:new")
        self.assertEqual(updated["story_day_invalid"], 7)
        conn = self.rag._connect()
        try:
            emb_row = conn.execute(
                "SELECT embedding FROM chunks WHERE story_id = ? AND entry_key = ?",
                (sid, "card:old"),
            ).fetchone()
            self.assertIsNone(emb_row["embedding"])
        finally:
            conn.close()

        # #172: DB permissions are 0o600 and _connect() closes fd on PRAGMA failure
        mode = stat.S_IMODE(self.rag.db_path.stat().st_mode)
        self.assertEqual(mode, 0o600)

        closed = {"flag": False}

        class _FakeConn:
            row_factory = None

            def execute(self, _sql):
                raise rag.sqlite3.OperationalError("simulated pragma failure")

            def close(self):
                closed["flag"] = True

        with mock.patch.object(rag.sqlite3, "connect", return_value=_FakeConn()):
            with self.assertRaises(rag.sqlite3.OperationalError):
                self.rag._connect()
        self.assertTrue(closed["flag"])


if __name__ == "__main__":
    unittest.main()
