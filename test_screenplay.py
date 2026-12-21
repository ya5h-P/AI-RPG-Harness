from __future__ import annotations

import http.server
import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

import harness
import server


class TestScreenplayCore(unittest.TestCase):
    def test_normalize_play_style(self) -> None:
        self.assertEqual(harness.normalize_play_style(None), "prose")
        self.assertEqual(harness.normalize_play_style(""), "prose")
        self.assertEqual(harness.normalize_play_style("prose"), "prose")
        self.assertEqual(harness.normalize_play_style("screenplay"), "screenplay")
        self.assertEqual(harness.normalize_play_style(" ScreenPlay "), "screenplay")
        self.assertEqual(harness.normalize_play_style("invalid"), "prose")

    def test_format_player_text_action(self) -> None:
        self.assertEqual(
            harness.format_player_text("action", "i take a bucket"),
            "You take a bucket.",
        )
        self.assertEqual(
            harness.format_player_text(
                "action",
                "i take a bucket",
                third_person=True,
                character_name="Freya",
            ),
            "Freya take a bucket.",
        )

    def test_format_player_text_dialogue(self) -> None:
        self.assertEqual(
            harness.format_player_text("dialogue", "Hi"),
            "YOU\nHi",
        )
        self.assertEqual(
            harness.format_player_text("dialogue", '"Hi"', dialogue_parenthetical="smiling"),
            "YOU\n(smiling)\nHi",
        )
        self.assertEqual(
            harness.format_player_text(
                "dialogue",
                "Anyone home?",
                third_person=True,
                character_name="Freya",
            ),
            "FREYA\nAnyone home?",
        )
        self.assertEqual(
            harness.format_player_text("dialogue_character", "freya"),
            "FREYA",
        )
        self.assertEqual(
            harness.format_player_text("dialogue_parenthetical", "smiling", has_preceding_cue=True),
            "(smiling)",
        )
        self.assertEqual(
            harness.format_player_text("dialogue_parenthetical", "smiling", has_preceding_cue=False),
            "YOU\n(smiling)",
        )
        self.assertEqual(
            harness.format_player_text("dialogue", '"hi"', has_preceding_cue=True),
            "hi",
        )
        self.assertEqual(
            harness.format_player_text(
                "dialogue",
                '"Hi"',
                third_person=True,
                character_name="Freya",
                dialogue_character="kael",
                dialogue_parenthetical="(quietly)",
            ),
            "KAEL\n(quietly)\nHi",
        )

    def test_scenario_story_play_style_and_context(self) -> None:
        with TemporaryDirectory() as tmp:
            orig_data, orig_db = harness.DATA_DIR, harness.DB_PATH
            orig_scen, orig_stor = harness.SCENARIOS_DIR, harness.STORIES_DIR
            harness.DATA_DIR = Path(tmp)
            harness.DB_PATH = harness.DATA_DIR / "ai_dungeon.db"
            harness.SCENARIOS_DIR = harness.DATA_DIR / "scenarios"
            harness.STORIES_DIR = harness.DATA_DIR / "stories"
            harness.db.reset_init_cache(harness.DB_PATH)
            try:
                sc = harness.create_scenario(
                    name="Noir Office",
                    opening="INT. OFFICE - NIGHT\n\nRain streaks the blinds.",
                    play_style="screenplay",
                )
                self.assertEqual(sc.play_style, "screenplay")
                summaries = harness.list_scenario_summaries()
                match = [s for s in summaries if s["id"] == sc.id][0]
                self.assertEqual(match["play_style"], "screenplay")

                st = harness.create_story_from_scenario(sc.id)
                self.assertEqual(st.play_style, "screenplay")
                self.assertEqual(st.ai_instructions, harness.DEFAULT_SCREENPLAY_AI_INSTRUCTIONS)

                st.segments.append(
                    harness.Segment(id="dc1", kind="dialogue_character", text="FREYA")
                )
                st.segments.append(
                    harness.Segment(id="dp1", kind="dialogue_parenthetical", text="(smiling)")
                )
                st.segments.append(
                    harness.Segment(id="d1", kind="dialogue", text="Hi")
                )
                st.segments.append(
                    harness.Segment(id="a1", kind="action", text="You take a bucket.")
                )
                plan = harness.build_context_plan(st, action_directive="You pick up a mug.")
                sys_msg = plan["messages"][0]["content"]
                self.assertIn("## Screenplay Tool Calls", sys_msg)
                self.assertIn(f"~{st.settings.max_tokens} words in the final rendered screenplay text", sys_msg)
                user_msg = plan["messages"][1]["content"]
                self.assertIn("FREYA\n(smiling)\nHi", user_msg)
                self.assertNotIn("> FREYA", user_msg)
                self.assertIn("> You take a bucket.", user_msg)
                self.assertTrue(user_msg.rstrip().endswith("You pick up a mug.]"))
                self.assertIn("Player Action to Incorporate", user_msg)
                self.assertTrue(any(sec["key"] == "action_directive" for sec in plan["sections"]))

                override_st = harness.create_story_from_scenario(sc.id, play_style="prose")
                self.assertEqual(override_st.play_style, "prose")
                self.assertEqual(override_st.ai_instructions, harness.DEFAULT_AI_INSTRUCTIONS)
            finally:
                harness.db.reset_init_cache(harness.DB_PATH)
                harness.DATA_DIR, harness.DB_PATH = orig_data, orig_db
                harness.SCENARIOS_DIR, harness.STORIES_DIR = orig_scen, orig_stor

    def test_screenplay_tools_schema_and_formatter(self) -> None:
        names = [t["function"]["name"] for t in harness.SCREENPLAY_TOOLS]
        self.assertEqual(names, ["dialogue", "scene", "action"])
        by_name = {t["function"]["name"]: t["function"]["parameters"] for t in harness.SCREENPLAY_TOOLS}
        self.assertEqual(by_name["dialogue"]["required"], ["char_name", "dialogue"])
        self.assertIn("parenthetical", by_name["dialogue"]["properties"])
        self.assertEqual(
            by_name["scene"]["required"],
            ["ext_int", "scene_name", "scene_time", "scene_dscr"],
        )
        self.assertEqual(by_name["action"]["required"], ["action"])

        formatted = harness.format_screenplay_tool_calls(
            [
                {
                    "function": {
                        "name": "scene",
                        "arguments": json.dumps(
                            {
                                "ext_int": "int",
                                "scene_name": "bookshop",
                                "scene_time": "night",
                                "scene_dscr": "Rain taps the glass.",
                            }
                        ),
                    }
                },
                {
                    "function": {
                        "name": "action",
                        "arguments": json.dumps({"action": "Freya slides a mug across the table."}),
                    }
                },
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps(
                            {
                                "char_name": "Freya",
                                "parenthetical": "smiling",
                                "dialogue": '"Warm up."',
                            }
                        ),
                    }
                },
                # Orphan cue without dialogue must be dropped
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "parenthetical": "sighing"}),
                    }
                },
                # Parenthetical placed at start of dialogue without spoken line must also be dropped
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "dialogue": "(sighing)\n"}),
                    }
                },
                # Parenthetical prefixed inside dialogue is normalized
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "dialogue": "(teasingly)\nCome sit."}),
                    }
                },
                # Degenerate sentinels and consecutive duplicates must be dropped
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "dialogue": "-1"}),
                    }
                },
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "dialogue": "null"}),
                    }
                },
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "dialogue": "(teasingly)\nCome sit."}),
                    }
                },
                {
                    "function": {
                        "name": "dialogue",
                        "arguments": json.dumps({"char_name": "Freya", "dialogue": "(softly) Always the martyr."}),
                    }
                },
                # Partial streaming JSON must be safely ignored
                {
                    "function": {
                        "name": "action",
                        "arguments": '{"action": "She pauses',
                    }
                },
            ]
        )
        self.assertEqual(
            formatted,
            "INT. BOOKSHOP - NIGHT\n\nRain taps the glass.\n\n"
            "Freya slides a mug across the table.\n\n"
            "FREYA\n(smiling)\nWarm up.\n\n"
            "FREYA\n(teasingly)\nCome sit.\n\n"
            "FREYA\n(softly)\nAlways the martyr.",
        )

        # Loop detection
        self.assertFalse(
            harness.detect_screenplay_tool_loop(
                [
                    {"function": {"name": "action", "arguments": '{"action": "She stands."}'}},
                    {"function": {"name": "dialogue", "arguments": '{"char_name": "Freya", "dialogue": "Ready?"}'}},
                ]
            )
        )
        self.assertTrue(
            harness.detect_screenplay_tool_loop(
                [
                    {"function": {"name": "dialogue", "arguments": '{"char_name": "Freya", "dialogue": "-1"}'}},
                    {"function": {"name": "dialogue", "arguments": '{"char_name": "Freya", "dialogue": "-1"}'}},
                ]
            )
        )
        self.assertTrue(
            harness.detect_screenplay_tool_loop(
                [
                    {"function": {"name": "dialogue", "arguments": '{"char_name": "Freya", "dialogue": "Hi"}'}},
                    {"function": {"name": "dialogue", "arguments": '{"char_name": "Freya", "dialogue": "Hi"}'}},
                ]
            )
        )
        self.assertTrue(
            harness.detect_screenplay_tool_loop(
                [{"function": {"name": "action", "arguments": json.dumps({"action": f"Beat {i}."})}} for i in range(12)]
            )
        )


class TestScreenplayServerIntegration(unittest.TestCase):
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

    def test_screenplay_endpoints(self) -> None:
        code, sc_list = self._req("GET", "/api/scenarios")
        self.assertEqual(code, 200)
        self.assertIn("default_screenplay_ai_instructions", sc_list)

        code, created = self._req(
            "POST",
            "/api/scenarios",
            {
                "name": "Stage Test",
                "opening": "INT. ROOM - DAY\n\nA wooden chair sits center stage.",
                "play_style": "screenplay",
            },
        )
        self.assertEqual(code, 201)
        sc_id = created["scenario"]["id"]
        self.assertEqual(created["scenario"]["play_style"], "screenplay")

        code, st_res = self._req("POST", "/api/stories", {"scenario_id": sc_id})
        self.assertEqual(code, 201)
        story_id = st_res["story"]["id"]
        self.assertEqual(st_res["story"]["play_style"], "screenplay")

        code, app_act = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "action", "text": "i sit on the chair"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(app_act["segment"]["kind"], "action")
        self.assertEqual(app_act["segment"]["text"], "You sit on the chair.")

        code, app_char = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "dialogue_character", "text": "Freya"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(app_char["segment"]["kind"], "dialogue_character")
        self.assertEqual(app_char["segment"]["text"], "FREYA")

        # Guard: cannot stack another Char, jump to Action, or Continue mid-cue
        code, bad_char = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "dialogue_character", "text": "Kael"},
        )
        self.assertEqual(code, 400)
        code, bad_act = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "action", "text": "walk away"},
        )
        self.assertEqual(code, 400)
        code, bad_cont = self._req(
            "POST",
            f"/api/stories/{story_id}/generate",
            {},
        )
        self.assertEqual(code, 400)

        code, app_paren = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "dialogue_parenthetical", "text": "smiling"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(app_paren["segment"]["kind"], "dialogue_parenthetical")
        self.assertEqual(app_paren["segment"]["text"], "(smiling)")

        # Guard: after parenthetical, only Dialogue is allowed
        code, bad_paren = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "dialogue_parenthetical", "text": "laughing"},
        )
        self.assertEqual(code, 400)
        code, bad_act2 = self._req(
            "POST",
            f"/api/stories/{story_id}/generate",
            {"mode": "action", "text": "walk away"},
        )
        self.assertEqual(code, 400)

        code, app_dlg = self._req(
            "POST",
            f"/api/stories/{story_id}/append",
            {"mode": "dialogue", "text": '"hi"'},
        )
        self.assertEqual(code, 200)
        self.assertEqual(app_dlg["segment"]["kind"], "dialogue")
        self.assertEqual(app_dlg["segment"]["text"], "hi")

        code, err = self._req(
            "POST",
            f"/api/stories/{story_id}/generate",
            {"mode": "guide", "text": "be dramatic"},
        )
        self.assertEqual(code, 400)
        self.assertIn("Guide", err["error"])

        code, patched = self._req(
            "PATCH",
            f"/api/stories/{story_id}",
            {"play_style": "prose"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(patched["story"]["play_style"], "prose")

    def test_screenplay_tool_call_streaming(self) -> None:
        captured_payloads: list[dict] = []

        class MockToolLLMHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                captured_payloads.append(body)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunks = [
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 0,
                                            "id": "call_1",
                                            "type": "function",
                                            "function": {
                                                "name": "action",
                                                "arguments": '{"action": "Freya glances up."}',
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 1,
                                            "id": "call_2",
                                            "type": "function",
                                            "function": {
                                                "name": "dialogue",
                                                "arguments": '{"char_name": "Freya", "parenthetical": "smiling", ',
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                    {
                        "choices": [
                            {
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": 1,
                                            "function": {
                                                "arguments": '"dialogue": "Come sit down."}',
                                            },
                                        }
                                    ]
                                },
                                "finish_reason": "tool_calls",
                            }
                        ]
                    },
                ]
                for ch in chunks:
                    self.wfile.write(f"data: {json.dumps(ch)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        mock_llm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockToolLLMHandler)
        mock_port = mock_llm.server_address[1]
        mock_thread = threading.Thread(target=mock_llm.serve_forever, daemon=True)
        mock_thread.start()
        orig_url = server.LLM_URL
        orig_resolve_model = server._resolve_model_name
        try:
            server.LLM_URL = f"http://127.0.0.1:{mock_port}"
            server._resolve_model_name = lambda cfg=None: "mock-model"
            code, created = self._req(
                "POST",
                "/api/scenarios",
                {
                    "name": "Tool Stream Test",
                    "opening": "INT. ROOM - DAY\n\nA quiet room.",
                    "play_style": "screenplay",
                },
            )
            self.assertEqual(code, 201)
            code, st_res = self._req("POST", "/api/stories", {"scenario_id": created["scenario"]["id"]})
            self.assertEqual(code, 201)
            story_id = st_res["story"]["id"]

            req = urllib.request.Request(
                f"{self.base}/api/stories/{story_id}/generate",
                data=json.dumps({"mode": "action", "text": "i pick up a mug"}).encode("utf-8"),
                headers={"Origin": self.base, "Content-Type": "application/json"},
                method="POST",
            )
            events: list[tuple[str, dict]] = []
            with urllib.request.urlopen(req, timeout=10) as resp:
                cur_event = "message"
                for raw in resp:
                    line = raw.decode("utf-8").strip()
                    if line.startswith("event:"):
                        cur_event = line[6:].strip()
                    elif line.startswith("data:"):
                        events.append((cur_event, json.loads(line[5:].strip())))

            self.assertEqual(len(captured_payloads), 1)
            tool_names = [t["function"]["name"] for t in captured_payloads[0]["tools"]]
            self.assertEqual(tool_names, ["dialogue", "scene", "action"])
            self.assertEqual(captured_payloads[0]["tool_choice"], "required")
            self.assertGreaterEqual(captured_payloads[0]["max_tokens"], 512)

            self.assertFalse(any(e == "user_segment" for e, _ in events))
            self.assertTrue(any(e == "text_replace" for e, _ in events))
            done_data = [d for e, d in events if e == "done"][0]
            segs = done_data["story"]["segments"]
            self.assertEqual(len(segs), 2)
            self.assertEqual(segs[-1]["kind"], "ai")
            self.assertEqual(segs[-1]["raw_input"], "You pick up a mug.")
            self.assertEqual(
                segs[-1]["text"],
                "Freya glances up.\n\nFREYA\n(smiling)\nCome sit down.",
            )
        finally:
            server.LLM_URL = orig_url
            server._resolve_model_name = orig_resolve_model
            mock_llm.shutdown()
            mock_llm.server_close()


if __name__ == "__main__":
    unittest.main()
