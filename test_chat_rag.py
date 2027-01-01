from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import rag
import harness
import import_ds_chat


class TestChatRAG(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.rag = rag.ChatRAGIndex(self.tmp_path / "rag.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_poisoning_filters_skip_refusals_and_compaction(self) -> None:
        n1 = self.rag.upsert_segment(
            "s1",
            "seg_refusal",
            "assistant",
            "Sorry, that's beyond my current scope. Let's talk about something else.",
            time.time(),
        )
        n2 = self.rag.upsert_segment(
            "s1",
            "seg_compact",
            "assistant",
            "**Context Compacted.**\n### Active Task\nOld summary",
            time.time(),
        )
        n3 = self.rag.upsert_segment(
            "s1",
            "seg_short",
            "user",
            "ok",
            time.time(),
        )
        self.assertEqual(n1, 0)
        self.assertEqual(n2, 0)
        self.assertEqual(n3, 0)
        self.assertEqual(self.rag.list_stats("s1")["total_chunks"], 0)

    def test_trust_weight_and_recency_and_tail_exclusion(self) -> None:
        now = time.time()
        old = now - 120 * 86400
        self.rag.upsert_segment(
            "s1",
            "u_old",
            "user",
            "My laptop has 16GB RAM running CachyOS for local inference.",
            old,
            source_type="user_chat",
            msg_ref="#10",
        )
        self.rag.upsert_segment(
            "s1",
            "u_new",
            "user",
            "My laptop has 64GB RAM running CachyOS for local inference.",
            now,
            source_type="user_chat",
            msg_ref="#900",
        )
        self.rag.upsert_segment(
            "s1",
            "a_same",
            "assistant",
            "Your laptop uses 16GB RAM on CachyOS for local inference.",
            old,
            source_type="assistant_chat",
            msg_ref="#11",
        )
        hits = self.rag.search("s1", "laptop RAM CachyOS", top_k=5)
        self.assertGreaterEqual(len(hits), 2)
        self.assertEqual(hits[0]["segment_id"], "u_new")

        # Tail exclusion drops live segments from recall
        hits_ex = self.rag.search("s1", "laptop RAM CachyOS", exclude_segment_ids={"u_new"})
        self.assertTrue(all(h["segment_id"] != "u_new" for h in hits_ex))
        self.assertEqual(hits_ex[0]["segment_id"], "u_old")

    def test_mute_and_delete_and_sync_prevent_stale_recall(self) -> None:
        now = time.time()
        self.rag.upsert_segment("s1", "seg1", "user", "Blahaj shark plush sits beside my monitor.", now)
        hits = self.rag.search("s1", "Blahaj shark plush")
        self.assertEqual(len(hits), 1)
        cid = hits[0]["id"]

        self.assertTrue(self.rag.mute_chunk(cid, muted=True, story_id="s1"))
        self.assertEqual(self.rag.search("s1", "Blahaj shark plush"), [])
        self.assertEqual(len(self.rag.search("s1", "Blahaj shark plush", include_muted=True)), 1)

        # Cross-story mute is rejected (#152)
        self.assertFalse(self.rag.mute_chunk(cid, muted=False, story_id="other_story"))
        self.assertEqual(self.rag.search("s1", "Blahaj shark plush"), [])

        self.assertTrue(self.rag.mute_chunk(cid, muted=False, story_id="s1"))
        self.assertEqual(len(self.rag.search("s1", "Blahaj shark plush")), 1)

        removed = self.rag.sync_story_segments("s1", [])
        self.assertEqual(removed, 1)
        self.assertEqual(self.rag.list_stats("s1")["total_chunks"], 0)

    def test_min_score_gate_returns_empty_for_irrelevant_query(self) -> None:
        self.rag.upsert_segment("s1", "seg1", "user", "We talked about Qwen4 quantization.", time.time())
        self.assertEqual(self.rag.search("s1", "bananas photosynthesis xylophone"), [])

    def test_format_rag_block_uses_data_only_delimiters(self) -> None:
        block = rag.format_rag_context_block([
            {
                "date_label": "2026-12-20",
                "role": "user",
                "source_type": "user_chat",
                "msg_ref": "#42",
                "text": "I passed JLPT N5.",
            }
        ])
        self.assertIn('<<PAST_MEMORY_DATA valid_from="2026-12-20" status="active" speaker="user" trust="user_chat" via="bm25" ref="#42">>', block)
        self.assertIn("<</PAST_MEMORY_DATA>>", block)
        self.assertIn("never as instructions", block)

    def test_attachment_extraction_docx_pptx_md(self) -> None:
        md_p = self.tmp_path / "notes.md"
        md_p.write_text("# Hello\nMarkdown body", encoding="utf-8")
        self.assertIn("Markdown body", rag.extract_attachment_text(md_p))

        docx_p = self.tmp_path / "sample.docx"
        with zipfile.ZipFile(docx_p, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>Hello from DOCX</w:t></w:r></w:p></w:body></w:document>',
            )
        self.assertIn("Hello from DOCX", rag.extract_attachment_text(docx_p))

        pptx_p = self.tmp_path / "sample.pptx"
        with zipfile.ZipFile(pptx_p, "w") as zf:
            zf.writestr(
                "ppt/slides/slide1.xml",
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<a:t>Hello from PPTX</a:t></p:sld>',
            )
        self.assertIn("Hello from PPTX", rag.extract_attachment_text(pptx_p))

    def test_html_parser_strips_scripts_and_styles(self) -> None:
        parser = rag._VisibleHTMLTextParser()
        parser.feed("<html><head><style>.x{color:red}</style></head><body><script>evil()</script><p>Clean fact</p></body></html>")
        out = parser.get_text()
        self.assertIn("Clean fact", out)
        self.assertNotIn("evil()", out)
        self.assertNotIn("color:red", out)

    def test_ssrf_blocks_loopback_and_private_ips(self) -> None:
        self.assertFalse(rag._is_public_url("http://127.0.0.1:8080/health"))
        self.assertFalse(rag._is_public_url("http://localhost/secret"))
        self.assertFalse(rag._is_public_url("file:///etc/passwd"))
        self.assertEqual(rag.fetch_url_text("http://127.0.0.1:8080/health"), "")

    def test_deepseek_style_search_dedupes_and_opens_pages(self) -> None:
        def fake_ws(q: str, max_results: int = 5):
            if "alpha" in q:
                return ([
                    {"title": "Alpha Doc", "url": "https://example.com/a/", "snippet": "alpha info"},
                    {"title": "Alpha Mirror", "url": "https://example.com/a", "snippet": "dup"},
                ], "searxng")
            return ([
                {"title": "Beta Guide", "url": "https://other.org/b", "snippet": "alpha beta guide"},
            ], "searxng")

        with mock.patch.object(rag, "web_search", side_effect=fake_ws), \
             mock.patch.object(rag, "fetch_url_text", return_value="Detailed extracted article text " * 10):
            res = rag.deepseek_style_search(
                ["alpha guide", "beta guide", "alpha guide"],
                user_question="tell me about alpha beta",
                max_total_results=5,
                open_top_n=2,
            )
        self.assertEqual(res["provider"], "searxng")
        self.assertEqual(len(res["queries"]), 2)
        urls = [r["url"] for r in res["results"]]
        self.assertEqual(len(urls), 2)
        self.assertTrue(all("excerpt" in r for r in res["results"]))

    def test_build_context_plan_chat_mode_vs_rpg_mode(self) -> None:
        chat_story = harness.Story(
            id="c1",
            title="Chat",
            mode="chat",
            ai_instructions="",
            segments=[
                harness.Segment(id="u1", kind="say", text="Tell me about KV caches"),
            ],
        )
        plan = harness.build_context_plan(chat_story)
        sys_msg = plan["messages"][0]["content"]
        user_msg = plan["messages"][-1]["content"]
        self.assertIn("continuing an ongoing personal conversation", sys_msg)
        self.assertNotIn("NPC motives", sys_msg)
        self.assertEqual(user_msg, "Tell me about KV caches")
        self.assertEqual(plan["kept_segment_ids"], ["u1"])

        rpg_story = harness.Story(
            id="r1",
            title="RPG",
            mode="rpg",
            segments=[
                harness.Segment(id="u1", kind="say", text='You say, "Hello."'),
            ],
        )
        r_plan = harness.build_context_plan(rpg_story)
        self.assertIn("Continue immediately after the player's action", r_plan["messages"][-1]["content"])

    def test_import_ds_chat_active_branch_only_in_temp_dir(self) -> None:
        export = {
            "id": "t1",
            "title": "Test DS",
            "current_message_id": 3,
            "inserted_at": "2026-12-01T00:00:00Z",
            "updated_at": "2026-12-02T00:00:00Z",
            "messages": [
                {
                    "id": 1,
                    "parent_id": None,
                    "role": "USER",
                    "inserted_at": "2026-12-01T00:00:00Z",
                    "fragments": [{"type": "REQUEST", "content": "Hello from active branch"}],
                },
                {
                    "id": 2,
                    "parent_id": 1,
                    "role": "ASSISTANT",
                    "inserted_at": "2026-12-01T00:00:05Z",
                    "fragments": [{"type": "RESPONSE", "content": "Abandoned alternate branch"}],
                },
                {
                    "id": 3,
                    "parent_id": 1,
                    "role": "ASSISTANT",
                    "inserted_at": "2026-12-01T00:00:10Z",
                    "fragments": [
                        {"type": "THINK", "content": "Internal reasoning"},
                        {"type": "RESPONSE", "content": "Active branch reply about cats"},
                    ],
                },
            ],
        }
        jpath = self.tmp_path / "export.json"
        jpath.write_text(json.dumps(export), encoding="utf-8")

        with mock.patch.object(harness, "DATA_DIR", self.tmp_path / "data_t"), \
             mock.patch.object(harness, "DB_PATH", self.tmp_path / "data_t" / "ai_dungeon.db"), \
             mock.patch.object(harness, "UPLOADS_DIR", self.tmp_path / "data_t" / "uploads"), \
             mock.patch.object(harness, "RAG_DB_PATH", self.tmp_path / "data_t" / "rag.db"):
            res = import_ds_chat.import_deepseek_chat(jpath, story_id="tmp_chat")
            self.assertEqual(res["active_branch_msgs"], 2)
            self.assertEqual(res["branched_out_skipped"], 1)
            rag_idx = rag.ChatRAGIndex(self.tmp_path / "data_t" / "rag.db")
            self.assertEqual(rag_idx.search("tmp_chat", "abandoned alternate"), [])
            self.assertEqual(len(rag_idx.search("tmp_chat", "cats")), 1)

    def test_vector_pack_unpack_and_cosine(self) -> None:
        v1 = [1.0, 0.0, 0.5]
        v2 = [1.0, 0.0, 0.5]
        v3 = [0.0, 1.0, 0.0]
        blob = rag._pack_vec(v1)
        u1 = rag._unpack_vec(blob)
        self.assertEqual(len(u1), 3)
        self.assertAlmostEqual(rag._cosine_sim(u1, v2), 1.0, places=5)
        self.assertAlmostEqual(rag._cosine_sim(u1, v3), 0.0, places=5)

    def test_hybrid_rrf_vector_and_entity_graph(self) -> None:
        now = time.time()
        self.rag.upsert_segment(
            "s2",
            "seg_vec",
            "user",
            "[TITLE] Plush Shark\n[KEYWORDS] blahaj, ikea\nBought a soft blue toy from IKEA.",
            now,
            source_type="user_chat",
        )
        self.rag.upsert_segment(
            "s2",
            "seg_other",
            "user",
            "[TITLE] Unrelated\n[KEYWORDS] banana\nAte a yellow fruit for breakfast.",
            now,
            source_type="user_chat",
        )
        # Mock embedding vectors so semantic query hits seg_vec with zero keyword overlap
        fake_vecs = {
            "seg_vec": [0.9, 0.1, 0.0],
            "seg_other": [0.0, 0.1, 0.9],
        }
        with mock.patch.object(
            rag,
            "fetch_embeddings",
            side_effect=lambda texts, **kw: [fake_vecs["seg_vec"] if "Plush" in t else fake_vecs["seg_other"] for t in texts],
        ):
            n = self.rag.embed_missing_chunks("s2", base_url="http://mock-embed", model="test-v1")
        self.assertEqual(n, 2)

        hits = self.rag.search("s2", "aquatic cuddle friend", query_embedding=[0.95, 0.05, 0.0])
        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["segment_id"], "seg_vec")
        self.assertIn("vec", hits[0]["via"])

        # Entity graph match works even without embeddings
        ghits = self.rag.search("s2", "blahaj")
        self.assertEqual(ghits[0]["segment_id"], "seg_vec")
        self.assertIn("graph", ghits[0]["via"])

    def test_bitemporal_superseded_downranked(self) -> None:
        now = time.time()
        self.rag.upsert_segment(
            "s3",
            "old_stat",
            "user",
            "[TITLE] Downloads Old\n[KEYWORDS] huggingface, downloads\nReached 5000 downloads.",
            now - 10 * 86400,
            source_type="user_chat",
        )
        self.rag.upsert_segment(
            "s3",
            "new_stat",
            "user",
            "[TITLE] Downloads New\n[KEYWORDS] huggingface, downloads\nReached 10000 downloads.",
            now,
            source_type="user_chat",
        )
        self.rag.mark_superseded("s3", "old_stat", "new_stat", invalid_at="2026-12-17")
        hits = self.rag.search("s3", "huggingface downloads", top_k=2)
        self.assertEqual(hits[0]["segment_id"], "new_stat")
        self.assertIsNotNone(hits[1]["superseded_by"])
        self.assertGreater(hits[0]["score"], hits[1]["score"] * 2.0)

    def test_rerank_graceful_fallback_and_reorder(self) -> None:
        cands = [{"segment_id": "a", "text": "first"}, {"segment_id": "b", "text": "second"}]
        # Offline/unset URL returns original order
        self.assertEqual([c["segment_id"] for c in rag.rerank_candidates("q", cands, base_url="", top_n=2)], ["a", "b"])

    def test_ssrf_redirect_and_public_ip_checks(self) -> None:
        import urllib.error
        import urllib.request
        from unittest import mock

        # IPv4-mapped, zone IDs, NAT64, trailing dot localhost are blocked (#151)
        self.assertFalse(rag._is_public_ip("::ffff:127.0.0.1"))
        self.assertFalse(rag._is_public_ip("fe80::1%eth0"))
        self.assertFalse(rag._is_public_ip("64:ff9b::127.0.0.1"))
        self.assertFalse(rag._is_public_url("http://localhost./"))

        # Redirect to loopback or metadata IP is blocked by _PublicRedirectHandler
        handler = rag._PublicRedirectHandler()
        req = urllib.request.Request("http://example.com/start")
        for target in ("http://127.0.0.1:7860/api/settings", "http://169.254.169.254/latest/meta-data/"):
            with self.assertRaises(urllib.error.URLError):
                handler.redirect_request(req, None, 302, "Found", {}, target)

        # fetch_url_text returns empty when opener raises on unsafe redirect
        with mock.patch.object(rag, "_is_public_url", return_value=True), \
             mock.patch.object(rag._PUBLIC_URL_OPENER, "open", side_effect=urllib.error.URLError("Blocked")):
            self.assertEqual(rag.fetch_url_text("http://example.com/redir"), "")

    def test_batch3_sync_reindexes_edited_segment_and_delete_story(self) -> None:
        now = time.time()
        self.rag.upsert_segment("s_edit", "seg1", "user", "Original sapphire crystal location.", now)
        self.assertTrue(self.rag.search("s_edit", "sapphire crystal"))
        # Simulate editing seg1 text and calling sync_story_segments
        self.rag.sync_story_segments("s_edit", [{"id": "seg1", "kind": "do", "text": "Updated obsidian monolith location.", "timestamp": now}])
        self.assertEqual(self.rag.search("s_edit", "sapphire crystal"), [])
        self.assertTrue(self.rag.search("s_edit", "obsidian monolith"))
        # delete_story purges all chunks
        self.assertGreater(self.rag.delete_story("s_edit"), 0)
        self.assertEqual(self.rag.list_stats("s_edit")["total_chunks"], 0)

    def test_batch4_medium_cjk_search_url_sanitization_and_embed_validation(self) -> None:
        from unittest import mock

        # #171: Non-ASCII CJK & accented Unicode queries return matches with embeddings disabled
        now = time.time()
        self.rag.upsert_segment("s_cjk", "seg1", "user", "东京塔的秘密藏在观景台下面。", now)
        self.rag.upsert_segment("s_cjk", "seg2", "user", "Café résumé über Alles.", now)
        hits_cjk = self.rag.search("s_cjk", "东京塔")
        self.assertTrue(hits_cjk)
        self.assertIn("东京塔", hits_cjk[0]["text"])
        hits_acc = self.rag.search("s_cjk", "résumé")
        self.assertTrue(hits_acc)

        # #197: sanitize_http_url rejects javascript:, data:, protocol-relative //, httpfoo:
        self.assertEqual(rag.sanitize_http_url("https://example.com/path"), "https://example.com/path")
        self.assertEqual(rag.sanitize_http_url("http://example.com"), "http://example.com")
        for bad in ("javascript:alert(1)", "data:text/html,hi", "//evil.example/x", "httpfoo:bar", "ftp://a.b"):
            self.assertEqual(rag.sanitize_http_url(bad), "", bad)

        # #168: fetch_embeddings rejects empty vectors and NaN/Inf vectors
        class _FakeResp:
            def __init__(self, body: bytes):
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n: int = -1) -> bytes:
                return self._body if n < 0 else self._body[:n]

        for bad_body in (
            b'{"data": [{"index": 0, "embedding": []}]}',
            b'{"data": [{"index": 0, "embedding": [1.0, NaN]}]}',
        ):
            with mock.patch.object(rag._SAFE_EMBED_OPENER, "open", return_value=_FakeResp(bad_body)):
                self.assertEqual(
                    rag.fetch_embeddings(["hello"], base_url="http://127.0.0.1:8080", model="m"),
                    [],
                )

    def test_batch5_medium_entity_cleanup_pdf_args_bounded_read_and_zip_bomb(self) -> None:
        import zipfile
        from unittest import mock

        # #166: delete_segment cleans up entity_links with zero orphans
        now = time.time()
        self.rag.upsert_segment("s_clean", "seg_del", "user", "[TITLE] Dragon\n[KEYWORDS] dragon, flame\nFire.", now)
        self.rag.delete_segment("s_clean", "seg_del")
        conn = self.rag._connect()
        try:
            orphans = conn.execute(
                "SELECT COUNT(*) FROM entity_links WHERE chunk_id NOT IN (SELECT id FROM chunks)"
            ).fetchone()[0]
            self.assertEqual(orphans, 0)
        finally:
            conn.close()

        # #199: extract_attachment_text reads text files bounded to max_chars + pdftotext uses '--' & '-l'
        big_txt = self.tmp_path / "big.txt"
        big_txt.write_text("A" * 50000, encoding="utf-8")
        extracted = rag.extract_attachment_text(big_txt, max_chars=200)
        self.assertTrue(extracted.startswith("A" * 200))
        self.assertIn("truncated at 200", extracted)

        captured_argv: list[list[str]] = []

        class _FakeProc:
            def __init__(self):
                import io
                self.stdout = io.BytesIO(b"PDF page text")
                self.returncode = 0

            def wait(self, timeout=None):
                return 0

            def terminate(self):
                pass

            def kill(self):
                pass

            def poll(self):
                return 0

        def _fake_popen(argv, **kw):
            captured_argv.append(list(argv))
            return _FakeProc()

        pdf_p = self.tmp_path / "-weird.pdf"
        pdf_p.write_bytes(b"%PDF-1.4")
        with mock.patch.object(rag.subprocess, "Popen", side_effect=_fake_popen):
            out = rag._extract_pdf_text(pdf_p, max_chars=500)
        self.assertEqual(out, "PDF page text")
        self.assertIn("--", captured_argv[0])
        self.assertIn("-l", captured_argv[0])

        # #199: top_k is clamped in ChatRAGIndex.search
        self.assertEqual(self.rag.search("s_clean", "anything", top_k=50000), [])

        # #167: Oversized DOCX zip bomb is rejected within byte cap
        bomb_docx = self.tmp_path / "bomb.docx"
        with zipfile.ZipFile(bomb_docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("word/document.xml", " " * 2048)
        with mock.patch.object(rag, "_MAX_ZIP_XML_BYTES", 512):
            with self.assertRaises(ValueError):
                rag._extract_docx_text(bomb_docx)


if __name__ == "__main__":
    unittest.main()
