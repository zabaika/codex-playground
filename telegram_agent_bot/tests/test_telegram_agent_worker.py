import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib import error


MODULE_PATH = Path(__file__).resolve().parents[1] / "telegram_agent_worker.py"
SPEC = importlib.util.spec_from_file_location("telegram_agent_worker_module", MODULE_PATH)
telegram_agent_worker = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(telegram_agent_worker)


class TelegramAgentWorkerTests(unittest.TestCase):
    def test_search_redirect_decoding_requires_duckduckgo_domain(self):
        for host, unwrap in [("duckduckgo.com", True),
                             ("www.duckduckgo.com:443", True),
                             ("evilduckduckgo.com", False),
                             ("duckduckgo.com.evil.test", False),
                             ("duckduckgo.com@evil.test", False)]:
            with self.subTest(host=host):
                href = f"https://{host}/l/?uddg=https%3A%2F%2Fexample.com%2Farticle"
                html = (f'<a class="result__a" href="{href}">Title</a>'
                        '<div class="result__snippet">Snippet</div>')
                result = telegram_agent_worker.extract_search_results(html, 1)
                self.assertEqual(result[0]["url"],
                                 "https://example.com/article" if unwrap else href)

    def test_parse_allowed_roots_defaults_to_project_root(self) -> None:
        roots = telegram_agent_worker.parse_allowed_roots({})
        self.assertEqual(roots, [telegram_agent_worker.BASE_DIR.resolve()])

    def test_parse_allowed_roots_supports_relative_and_absolute_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            config = {"agent": {"allowed_roots": ["tests", tmp_dir]}}
            roots = telegram_agent_worker.parse_allowed_roots(config)
        self.assertIn((telegram_agent_worker.BASE_DIR / "tests").resolve(), roots)
        self.assertIn(Path(tmp_dir).resolve(), roots)

    def test_resolve_user_path_rejects_paths_outside_allowed_roots(self) -> None:
        allowed_roots = [(telegram_agent_worker.BASE_DIR / "tests").resolve()]
        with self.assertRaises(ValueError):
            telegram_agent_worker.resolve_user_path("../README.md", allowed_roots)

    def test_list_local_files_reads_allowed_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "a.txt").write_text("hello", encoding="utf-8")
            result = telegram_agent_worker.list_local_files(str(root), [root], limit=10)
        self.assertEqual(result["path"], str(root.resolve()))
        self.assertEqual(result["entries"][0]["name"], "a.txt")

    def test_read_local_file_returns_numbered_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            file_path = root / "note.txt"
            file_path.write_text("one\ntwo\nthree\n", encoding="utf-8")
            result = telegram_agent_worker.read_local_file(str(file_path), [root], start_line=2, max_lines=2)
        self.assertEqual(result["start_line"], 2)
        self.assertEqual(result["end_line"], 3)
        self.assertEqual(result["content"], "2: two\n3: three")

    def test_state_round_trip_and_reset(self) -> None:
        original_state_file = telegram_agent_worker.STATE_FILE
        with tempfile.TemporaryDirectory() as tmp_dir:
            telegram_agent_worker.STATE_FILE = Path(tmp_dir) / "agent_sessions.local.json"
            telegram_agent_worker.set_previous_response_id("42", "resp_123", "alice")
            self.assertEqual(telegram_agent_worker.get_previous_response_id("42"), "resp_123")
            telegram_agent_worker.reset_chat_state("42")
            self.assertEqual(telegram_agent_worker.get_previous_response_id("42"), "")
        telegram_agent_worker.STATE_FILE = original_state_file

    def test_extract_output_text_reads_message_content(self) -> None:
        response = {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": "line 1"},
                        {"type": "output_text", "text": "line 2"},
                    ],
                }
            ]
        }
        self.assertEqual(telegram_agent_worker.extract_output_text(response), "line 1\n\nline 2")

    def test_execute_tool_rejects_outside_path(self) -> None:
        runtime = {
            "model": "gpt-5.4-mini",
            "openai_api_key": "key",
            "system_instructions": "test",
            "max_tool_rounds": 4,
            "web_search_limit": 5,
            "fetch_char_limit": 12000,
            "max_local_matches": 50,
            "max_file_lines": 400,
            "max_directory_entries": 200,
            "max_tool_output_chars": 50000,
            "prompt_cache_scope": "global",
            "allowed_roots": [(telegram_agent_worker.BASE_DIR / "tests").resolve()],
        }
        with self.assertRaises(ValueError):
            telegram_agent_worker.execute_tool(
                {
                    "name": "read_local_file",
                    "call_id": "call_1",
                    "arguments": json.dumps({"path": "/etc/passwd"}),
                },
                runtime,
            )

    def test_build_prompt_cache_key_global_is_stable_for_same_roots(self) -> None:
        roots = [Path("/tmp/a"), Path("/tmp/b")]
        left = telegram_agent_worker.build_prompt_cache_key(
            model="gpt-5.4-mini",
            scope="global",
            chat_id="111",
            allowed_roots=roots,
        )
        right = telegram_agent_worker.build_prompt_cache_key(
            model="gpt-5.4-mini",
            scope="global",
            chat_id="222",
            allowed_roots=roots,
        )
        self.assertEqual(left, right)
        self.assertTrue(left.startswith("agent:"))

    def test_build_prompt_cache_key_chat_depends_on_chat_id(self) -> None:
        roots = [Path("/tmp/a")]
        left = telegram_agent_worker.build_prompt_cache_key(
            model="gpt-5.4-mini",
            scope="chat",
            chat_id="111",
            allowed_roots=roots,
        )
        right = telegram_agent_worker.build_prompt_cache_key(
            model="gpt-5.4-mini",
            scope="chat",
            chat_id="222",
            allowed_roots=roots,
        )
        self.assertNotEqual(left, right)

    def test_build_round_prompt_text_uses_stable_sorted_json_after_tool_calls(self) -> None:
        prompt_text, shared_prefix, message_count = telegram_agent_worker.build_round_prompt_text(
            round_index=2,
            prompt="ignored",
            username="alice",
            allowed_roots=[Path("/tmp")],
            current_input=[{"call_id": "1", "type": "function_call_output", "output": "{\"b\":1,\"a\":2}"}],
        )
        self.assertEqual(shared_prefix, "function_call_output")
        self.assertEqual(message_count, 1)
        self.assertEqual(
            prompt_text,
            '[{"call_id": "1", "output": "{\\"b\\":1,\\"a\\":2}", "type": "function_call_output"}]',
        )

    def test_build_round_log_text_does_not_store_raw_prompt_or_output(self) -> None:
        prompt_log_text = telegram_agent_worker.build_round_log_text(
            round_index=1,
            prompt="secret prompt contents",
            username="alice",
            allowed_roots=[Path("/tmp/a"), Path("/tmp/b")],
            current_input=[],
        )
        self.assertNotIn("secret prompt contents", prompt_log_text)
        self.assertIn("prompt_hash=", prompt_log_text)
        tool_log_text = telegram_agent_worker.build_round_log_text(
            round_index=2,
            prompt="ignored",
            username="alice",
            allowed_roots=[Path("/tmp")],
            current_input=[{"type": "function_call_output", "output": "{\"secret\":\"value\"}"}],
        )
        self.assertNotIn("\"secret\":\"value\"", tool_log_text)
        self.assertIn("item_1_output_hash=", tool_log_text)

    def test_log_openai_usage_skips_prompt_text_by_default_but_keeps_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            original_db_file = telegram_agent_worker.DB_FILE
            telegram_agent_worker.DB_FILE = Path(tmp_dir) / "telegram_agent.sqlite3"
            conn = telegram_agent_worker.connect_db()
            try:
                telegram_agent_worker.init_db(conn)
                cache_info_1 = telegram_agent_worker.build_prompt_cache_info(
                    model="gpt-5.4-mini",
                    cache_key="agent:test-cache",
                    system_instructions="sys",
                    prompt_text="prefix\n\nfirst",
                    shared_prefix="prefix",
                    prompt_version_text=telegram_agent_worker.build_round_prompt_version_text(1),
                )
                telegram_agent_worker.log_openai_usage(
                    conn,
                    stage="round_1",
                    channel="1337",
                    model="gpt-5.4-mini",
                    request_index=1,
                    message_count=1,
                    status="succeeded",
                    cache_info=cache_info_1,
                    prompt_text="prefix\n\nfirst",
                    usage=telegram_agent_worker.OpenAIUsage(10, 4, 2, 3, 13, 200),
                    response_id="resp_1",
                )
                cache_info_2 = telegram_agent_worker.build_prompt_cache_info(
                    model="gpt-5.4-mini",
                    cache_key="agent:test-cache",
                    system_instructions="sys",
                    prompt_text="prefix\n\nfirst plus more",
                    shared_prefix="prefix",
                    prompt_version_text=telegram_agent_worker.build_round_prompt_version_text(2),
                )
                telegram_agent_worker.log_openai_usage(
                    conn,
                    stage="round_2",
                    channel="1337",
                    model="gpt-5.4-mini",
                    request_index=2,
                    message_count=1,
                    status="succeeded",
                    cache_info=cache_info_2,
                    prompt_text="prefix\n\nfirst plus more",
                    usage=telegram_agent_worker.OpenAIUsage(12, 8, 1, 5, 17, 250),
                    response_id="resp_2",
                )
                row = conn.execute(
                    """
                    SELECT previous_response_id, previous_prompt_hash, prefix_match_chars_with_previous,
                           cached_input_tokens, cache_write_tokens, prompt_version_hash, prompt_cache_key, feature, prompt_text
                    FROM ai_usage_log
                    WHERE response_id = 'resp_2'
                    """
                ).fetchone()
            finally:
                conn.close()
                telegram_agent_worker.DB_FILE = original_db_file
        assert row is not None
        self.assertEqual(row["previous_response_id"], "resp_1")
        self.assertIsNotNone(row["previous_prompt_hash"])
        self.assertEqual(row["prefix_match_chars_with_previous"], 0)
        self.assertIsNone(row["prompt_text"])
        self.assertEqual(row["cached_input_tokens"], 8)
        self.assertEqual(row["cache_write_tokens"], 1)
        self.assertIsNotNone(row["prompt_version_hash"])
        self.assertEqual(row["prompt_cache_key"], "agent:test-cache")
        self.assertEqual(row["feature"], "agent")

    def test_init_db_creates_current_shared_schema_with_nullable_metadata(self) -> None:
        from telegram_shared.openai_usage import AI_USAGE_COLUMNS
        from telegram_shared.ai_usage_stats import fetch_ai_usage_summary

        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / 'agent.sqlite3'
            with sqlite3.connect(path) as conn:
                telegram_agent_worker.init_db(conn)
                columns = {row[1] for row in conn.execute('PRAGMA table_info(ai_usage_log)')}
                self.assertEqual(columns, set(AI_USAGE_COLUMNS))
                conn.execute("""INSERT INTO ai_usage_log
                    (created_at,feature,stage,model,status)
                    VALUES ('2026-11-17','agent','round_1','fixture','succeeded')""")
            summary = fetch_ai_usage_summary(path, feature='agent', row_limit=1)
            self.assertEqual(summary['global']['total_requests'], 1)
            self.assertIsNone(summary['global']['observed_logical_operations'])
            self.assertIsNone(summary['global']['reasoning_tokens'])

    def test_init_db_rejects_incomplete_usage_schema(self) -> None:
        conn = sqlite3.connect(':memory:')
        try:
            conn.executescript(telegram_agent_worker.SCHEMA_SQL)
            conn.execute('ALTER TABLE ai_usage_log DROP COLUMN reasoning_tokens')
            with self.assertRaisesRegex(RuntimeError, 'missing columns reasoning_tokens'):
                telegram_agent_worker.init_db(conn)
            columns = {row[1] for row in conn.execute('PRAGMA table_info(ai_usage_log)')}
            self.assertNotIn('reasoning_tokens', columns)
        finally:
            conn.close()

    def test_serialize_tool_result_truncates_oversized_payload(self) -> None:
        result = {"content": "x" * (telegram_agent_worker.DEFAULT_MAX_TOOL_OUTPUT_CHARS + 5000)}
        serialized = telegram_agent_worker.serialize_tool_result(result)
        parsed = json.loads(serialized)
        self.assertTrue(parsed["truncated"])
        self.assertGreater(parsed["original_chars"], telegram_agent_worker.DEFAULT_MAX_TOOL_OUTPUT_CHARS)
        self.assertIn("...[truncated]", parsed["preview"])
        self.assertLessEqual(len(serialized), telegram_agent_worker.DEFAULT_MAX_TOOL_OUTPUT_CHARS)

    def test_resolve_runtime_reads_limit_overrides_from_config(self) -> None:
        original_load_runtime_config = telegram_agent_worker.load_runtime_config
        original_resolve_secret_value = telegram_agent_worker.resolve_secret_value
        telegram_agent_worker.load_runtime_config = lambda: {
            "agent": {
                "max_tool_rounds": "6",
                "openai_timeout_seconds": "240",
                "openai_retry_attempts": "2",
                "openai_retry_backoff_seconds": "4",
                "web_search_limit": "4",
                "fetch_char_limit": "15000",
                "local_search_timeout_seconds": "11",
                "web_search_timeout_seconds": "12",
                "fetch_url_timeout_seconds": "13",
                "max_local_matches": "12",
                "max_file_lines": "250",
                "max_directory_entries": "80",
                "max_tool_output_chars": "42000",
                "store_prompt_text": "true",
                "allowed_roots": ["."],
            },
            "secrets": {"openai_api_key": "dummy-key"},
        }
        telegram_agent_worker.resolve_secret_value = lambda raw_value, label: raw_value
        try:
            runtime = telegram_agent_worker.resolve_runtime()
        finally:
            telegram_agent_worker.load_runtime_config = original_load_runtime_config
            telegram_agent_worker.resolve_secret_value = original_resolve_secret_value
        self.assertEqual(runtime["max_tool_rounds"], 6)
        self.assertEqual(runtime["openai_timeout_seconds"], 240)
        self.assertEqual(runtime["openai_retry_attempts"], 2)
        self.assertEqual(runtime["openai_retry_backoff_seconds"], 4)
        self.assertEqual(runtime["web_search_limit"], 4)
        self.assertEqual(runtime["fetch_char_limit"], 15000)
        self.assertEqual(runtime["local_search_timeout_seconds"], 11)
        self.assertEqual(runtime["web_search_timeout_seconds"], 12)
        self.assertEqual(runtime["fetch_url_timeout_seconds"], 13)
        self.assertEqual(runtime["max_local_matches"], 12)
        self.assertEqual(runtime["max_file_lines"], 250)
        self.assertEqual(runtime["max_directory_entries"], 80)
        self.assertEqual(runtime["max_tool_output_chars"], 42000)
        self.assertTrue(runtime["store_prompt_text"])

    def test_api_request_without_http_body_keeps_base_error_message(self) -> None:
        def fake_urlopen(_req: object, timeout: int = 180) -> object:
            raise error.HTTPError(
                url="https://api.openai.com/v1/responses",
                code=400,
                msg="Bad Request",
                hdrs=None,
                fp=None,
            )

        with self.assertRaises(SystemExit) as ctx:
            telegram_agent_worker.api_request(
                {"model": "gpt-5.4-mini"},
                "key",
                urlopen_func=fake_urlopen,
            )
        self.assertEqual(
            str(ctx.exception),
            "OpenAI API request failed while running telegram agent worker: OpenAI API request failed (HTTP 400).",
        )

    def test_api_request_includes_openai_error_message_from_body(self) -> None:
        def fake_urlopen(_req: object, timeout: int = 180) -> object:
            body = io.BytesIO(b'{"error":{"message":"Input is too large."}}')
            raise error.HTTPError(
                url="https://api.openai.com/v1/responses",
                code=400,
                msg="Bad Request",
                hdrs=None,
                fp=body,
            )

        with self.assertRaises(SystemExit) as ctx:
            telegram_agent_worker.api_request(
                {"model": "gpt-5.4-mini"},
                "key",
                urlopen_func=fake_urlopen,
            )
        self.assertEqual(
            str(ctx.exception),
            "OpenAI API request failed while running telegram agent worker: "
            "OpenAI API request failed (HTTP 400, message=Input is too large.).",
        )

    def test_api_request_uses_configured_timeout(self) -> None:
        captured: dict[str, object] = {}

        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return b'{"id":"resp_1","output":[]}'

        def fake_urlopen(_req: object, timeout: int = 180) -> object:
            captured["timeout"] = timeout
            return FakeResponse()

        telegram_agent_worker.api_request(
            {"model": "gpt-5.4-mini"},
            "key",
            timeout_seconds=240,
            urlopen_func=fake_urlopen,
        )

        self.assertEqual(captured["timeout"], 240)

    def test_validate_public_http_url_rejects_localhost(self) -> None:
        with self.assertRaises(ValueError):
            telegram_agent_worker.validate_public_http_url("http://127.0.0.1:8000/test")

    def test_validate_public_http_url_accepts_public_ip(self) -> None:
        parsed = telegram_agent_worker.validate_public_http_url("https://1.1.1.1/test")
        self.assertEqual(parsed.hostname, "1.1.1.1")

    def test_public_only_redirect_handler_rejects_local_redirect_target(self) -> None:
        handler = telegram_agent_worker.PublicOnlyRedirectHandler()
        with self.assertRaises(ValueError):
            handler.redirect_request(object(), None, 302, "Found", {}, "http://127.0.0.1:8000/private")


if __name__ == "__main__":
    unittest.main()
