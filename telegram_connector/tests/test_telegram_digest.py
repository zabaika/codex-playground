import asyncio
from contextlib import asynccontextmanager, contextmanager
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tempfile
import tomllib
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime, timezone
from email.message import Message
from pathlib import Path
from urllib import error


MODULE_PATH = Path(__file__).resolve().parents[1] / "telegram_digest.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("telegram_digest_module", MODULE_PATH)
telegram_digest = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(telegram_digest)

import digest_pipeline
import digest_rendering
import digest_settings
from telegram_shared.openai_usage import OpenAIUsage
from telegram_shared.formatting import build_message_link


@contextmanager
def recording_digest(conn):
    telemetry = digest_pipeline.digest_telemetry
    recorder = telemetry.DigestRecorder(conn, 'fixture-recording', telemetry.utc_now())
    token = telemetry.CURRENT.set(recorder)
    try:
        yield recorder
    finally:
        telemetry.CURRENT.reset(token)

TEST_DIGEST_PROMPTS = """[digest_prompts]
system_instructions = "system prompt"
shared_prompt_prefix = "Shared {channel_name} {since} {until}"
cache_breakpoint_marker = "<cache-boundary>"
single_digest_template = "Single={channel_name}; {cache_breakpoint_marker} Total={message_count}; {message_block}"
batch_digest_template = "Batch={batch_index}; {cache_breakpoint_marker} Count={message_count}; Prev={previous_batch_summary}; {message_block}"
final_digest_template = "Final={channel_name}; {cache_breakpoint_marker} Total={message_count}; Batches={batch_count}; {batch_summary_block}"
"""


class TelegramDigestTests(unittest.TestCase):
    def test_main_preserves_run_identity_prepared_by_supervised_launcher(self) -> None:
        with patch.object(sys, "argv", [str(MODULE_PATH), "run", "--audit-run-id", "prepared-run"]), \
             patch.dict(os.environ, {"XPC_SERVICE_NAME": "fixture"}), \
             patch.object(telegram_digest, "cmd_run", return_value=0) as run:
            self.assertEqual(telegram_digest.main(), 0)
        self.assertEqual(run.call_args.args[0].audit_run_id, "prepared-run")

    def test_run_integrates_stored_rows_pipeline_progressive_html_and_partial_audit(self) -> None:
        history = telegram_digest.history_client
        config = tomllib.loads((MODULE_PATH.parent / "config/runtime.example.toml").read_text())
        config["digest_ai"]["messages_per_ai_pass"] = "2"
        config["digest_limits"]["day"]["sync_limit"] = "20"
        config["processing"]["ocr"] = "false"
        config["digest"]["mark_read"] = "false"
        channels = ["@empty", "@one", "@many"]
        events, requests, delivered, connections = [], [], [], []
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runtime = history.RuntimeConfig(
                db_path=root / "history.sqlite3", media_root=root / "media",
                user_session_name="fixture-user", bot_session_name="fixture-bot",
                api_id="fixture", api_hash="fixture", phone="fixture", bot_token="fixture",
                user_password="", tesseract_binary="fixture", vision_prompt="",
                sync_batch_size=2, default_auth_mode="user", public_auth_mode="bot",
                private_auth_mode="user", default_channels=channels,
            )

            async def sync(runtime_arg, **options):
                self.assertIs(runtime_arg, runtime)
                self.assertEqual(options["total_limit"], 20)
                events.append("sync")
                conn = history.common_sqlite.connect_sqlite(runtime.db_path)
                try:
                    history.init_db(conn)
                    results = []
                    for peer, channel, count in ((1, "@empty", 0), (2, "@one", 1), (3, "@many", 3)):
                        class Channel(SimpleNamespace):
                            pass
                        entity = Channel(id=peer, username=channel[1:], title=channel[1:].title())
                        history.upsert_channel(conn, entity)
                        for number in range(1, count + 1):
                            message = SimpleNamespace(
                                id=number, message=f"fixture-body-{channel}-{number}", media=None,
                                date=datetime(2026, 10, 20, 12, number, tzinfo=timezone.utc),
                            )
                            history.upsert_message(conn, entity, message, None, None, None, None)
                        results.append({"channel": channel, "processed_messages": count,
                                        "sync_limit_reached": False})
                    return results
                finally:
                    conn.close()

            def connect(runtime_arg):
                conn = history.common_sqlite.connect_sqlite(runtime_arg.db_path)
                connections.append(conn)
                return conn

            def provider(payload, key, **options):
                identity = options['before_attempt'](1) if options.get('before_attempt') else None
                self.assertEqual(key, "fixture-key")
                self.assertTrue(all(not conn.in_transaction for conn in connections))
                requests.append(payload)
                events.append("request")
                result = SimpleNamespace(response={
                    "id": "fixture-response", "status": "completed",
                    "output_text": "Главные темы дня: Тема\n1. Тема: факт https://t.me/one/1",
                    "usage": {"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
                }, latency_ms=7)
                if options.get('after_attempt'):
                    options['after_attempt'](identity, result.response, None, 7)
                return result

            def send(token, chat, text):
                self.assertEqual((token, chat), ("fixture-token", "fixture-chat"))
                delivered.append(text)
                events.append("send")
                if "Many" in text:
                    raise SystemExit("Telegram API request timed out while calling sendMessage.")

            config["telegram"]["default_chat_id"] = "fixture-chat"
            args = telegram_digest.build_parser().parse_args([
                "run", "--since", "2026-10-20", "--until", "2026-10-20",
            ])
            audit = root / "attempt.json"
            with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture-key"}), \
                 patch("common.http.request.getproxies", return_value={}), \
                 patch.object(history, "resolve_runtime", return_value=runtime), \
                 patch.object(history, "load_runtime_config", return_value=config), \
                 patch.object(history, "connect_db", side_effect=connect), \
                 patch.object(telegram_digest, "run_sync", side_effect=sync), \
                 patch.object(telegram_digest.bridge, "require_token", return_value="fixture-token"), \
                 patch.object(telegram_digest, "send_digest_message", side_effect=send), \
                 patch.object(telegram_digest, "DIGEST_LAST_ATTEMPT_LOG", audit), \
                 patch.object(digest_pipeline, "post_responses", side_effect=provider), \
                 patch.object(digest_settings, "require_openai_api_key",
                              wraps=digest_settings.require_openai_api_key) as key, \
                 patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(telegram_digest.cmd_run(args), 0)
                result = json.loads(stdout.getvalue())
            self.assertEqual(key.call_count, 1)
            self.assertEqual(events, ["sync", "send", "request", "send",
                                      "request", "request", "request", "send", "send"])
            self.assertEqual(len(requests), 4)
            self.assertIn("fixture-body-@one-1", requests[0]["input"])
            self.assertIn("fixture-body-@many-3", requests[2]["input"])
            self.assertIn("<b>", delivered[1])
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["sent_channel_messages"], 2)
            self.assertEqual(json.loads(audit.read_text())["phase"], "completed")
            conn = history.common_sqlite.connect_sqlite(runtime.db_path)
            try:
                run = conn.execute('SELECT * FROM digest_runs').fetchone()
                self.assertIsNotNone(run)
                self.assertEqual(run['status'], 'partial')
                self.assertEqual(conn.execute(
                    'SELECT count(*) FROM ai_usage_log WHERE run_id=? AND attempt_id IS NOT NULL',
                    (run['run_id'],)).fetchone()[0], 4)
                rows = [tuple(row) for row in conn.execute(
                    "SELECT stage,channel,request_index,message_count,status FROM ai_usage_log ORDER BY id"
                )]
                self.assertEqual(rows, [("single", "@one", 1, 1, "succeeded"),
                    ("batch", "@many", 1, 2, "succeeded"), ("batch", "@many", 2, 2, "succeeded"),
                    ("final", "@many", 3, 3, "succeeded")])
            finally:
                conn.close()
            for connection in connections:
                with self.assertRaises(sqlite3.ProgrammingError):
                    connection.execute("SELECT 1")

    def test_handled_ai_failure_preserves_phase_outcome_and_next_channel(self) -> None:
        history = telegram_digest.history_client
        real_post = digest_pipeline.post_responses
        for failure in ("503", "unexpected"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                runtime = SimpleNamespace(db_path=root / "history.db", media_root=root / "media",
                    default_auth_mode="user", default_channels=["@bad", "@good"])
                config = tomllib.loads((MODULE_PATH.parent / "config/runtime.example.toml").read_text())
                config["telegram"]["default_chat_id"] = "fixture-chat"
                config["digest"]["min_messages_for_ai"] = "1"
                config["digest_ai"].update(openai_retry_attempts="2", openai_retry_backoff_seconds="0")
                conn = history.connect_db(runtime)
                try:
                    history.init_db(conn)
                    for peer, name in enumerate(("bad", "good"), 1):
                        class Channel(SimpleNamespace):
                            pass
                        entity = Channel(id=peer, username=name, title=name.title())
                        history.upsert_channel(conn, entity)
                        history.upsert_message(conn, entity, SimpleNamespace(
                            id=1, message=f"{name}-channel-body", media=None,
                            date=datetime(2026, 10, 20, 12, tzinfo=timezone.utc),
                        ), None, None, None, None)
                finally:
                    conn.close()

                async def sync(*args, **kwargs):
                    return [{"channel": channel} for channel in runtime.default_channels]

                def sender(request, **kwargs):
                    if "bad-channel-body" in request.data.decode():
                        raise error.HTTPError(request.full_url, 503, "Unavailable", {}, io.BytesIO(b'{}'))
                    return io.BytesIO(json.dumps({"id": "fixture-good", "status": "completed",
                        "output_text": "Summary", "usage": {"input_tokens": 10, "output_tokens": 4},
                    }).encode())

                def provider(payload, key, **options):
                    if failure == "unexpected" and "bad-channel-body" in json.dumps(payload["input"]):
                        raise RuntimeError("fixture processing error")
                    options["urlopen_func"] = sender
                    return real_post(payload, key, **options)

                args = telegram_digest.build_parser().parse_args([
                    "run", "--since", "2026-10-20", "--until", "2026-10-20",
                ])
                with patch("common.http.request.getproxies", return_value={}), \
                     patch.object(history, "resolve_runtime", return_value=runtime), \
                     patch.object(history, "load_runtime_config", return_value=config), \
                     patch.object(telegram_digest, "run_sync", side_effect=sync), \
                     patch.object(digest_settings, "require_openai_api_key", return_value="fixture-key"), \
                     patch.object(telegram_digest.bridge, "require_token", return_value="fixture-token"), \
                     patch.object(telegram_digest, "send_digest_message"), \
                     patch.object(telegram_digest, "DIGEST_LAST_ATTEMPT_LOG", root / "audit.json"), \
                     patch.object(digest_pipeline, "post_responses", side_effect=provider), \
                     patch("sys.stdout", new_callable=io.StringIO):
                    self.assertEqual(telegram_digest.cmd_run(args), 0)
                conn = history.connect_db(runtime)
                try:
                    report = digest_pipeline.digest_telemetry.summarize_run(conn)
                    self.assertEqual(report["effective_status"], "partial")
                    self.assertEqual(report["sent_channel_messages"], 1)
                    phases = [phase for phase in report["phases"] if phase["phase"] == "ai"]
                    self.assertEqual([(phase["channel"], phase["outcome"]) for phase in phases],
                                     [("@bad", "failed"), ("@good", "succeeded")])
                    self.assertTrue(all(phase["finished_at"] is not None for phase in phases))
                    if failure == "503":
                        attempts = conn.execute("SELECT channel,status FROM ai_usage_log ORDER BY id").fetchall()
                        self.assertEqual([tuple(row) for row in attempts],
                            [("@bad", "failed"), ("@bad", "failed"), ("@good", "succeeded")])
                        self.assertEqual(len(report["analysis_errors"]), 1)
                finally:
                    conn.close()

    def test_public_request_uses_pipeline_hook_and_restores_after_capture_or_rejection(self) -> None:
        driver = digest_pipeline
        original = driver.post_responses
        for reject in (False, True):
            with self.subTest(reject=reject):
                captured = []

                def capture(payload, api_key, **kwargs):
                    captured.append(payload)
                    if reject:
                        raise RuntimeError("fixture rejected request")
                    return SimpleNamespace(response={"id": "fixture", "output_text": "Summary"}, latency_ms=7)

                def unexpected_network(*args, **kwargs):
                    raise AssertionError("Request bypassed the owning capture hook")

                with patch.object(driver, "post_responses", side_effect=capture):
                    arguments = dict(
                        prompt_cache_key="fixture-cache", cache_breakpoint_marker="boundary",
                        reasoning_effort="none", reasoning_summary="none", urlopen_func=unexpected_network,
                    )
                    if reject:
                        with self.assertRaisesRegex(RuntimeError, "fixture rejected request"):
                            digest_pipeline.run_openai_digest("fixture-key", "gpt-5.4", "rules", "prompt", **arguments)
                    else:
                        result = digest_pipeline.run_openai_digest(
                            "fixture-key", "gpt-5.4", "rules", "prompt", **arguments,
                        )
                        self.assertEqual(result.text, "Summary")
                    self.assertEqual(len(captured), 1)
                    self.assertEqual(captured[0]["input"], "prompt")
                self.assertIs(driver.post_responses, original)

    def test_provider_failure_keeps_stage_accounting_for_single_batch_and_final(self) -> None:
        from telegram_shared import openai_api
        config_path = MODULE_PATH.parent / "config/runtime.example.toml"
        config = digest_settings.resolve_digest_config(tomllib.loads(config_path.read_text()))
        config = replace(config, messages_per_ai_pass=2, message_block_max_chars=100000,
                         message_text_max_chars=450, message_ocr_max_chars=300)
        for stage, count, failure_index in (("single", 1, 1), ("batch", 3, 1), ("final", 3, 3)):
            with self.subTest(stage=stage):
                conn = telegram_digest.history_client.common_sqlite.connect_sqlite(":memory:")
                self.addCleanup(conn.close)
                telegram_digest.history_client.init_db(conn)
                calls = []

                def provider(req, **kwargs):
                    self.assertFalse(conn.in_transaction)
                    calls.append(json.loads(req.data))
                    if len(calls) == failure_index:
                        raise error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{}'))
                    return io.BytesIO(json.dumps({
                        "id": "fixture-response", "status": "completed", "output_text": "Summary",
                        "usage": {"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
                    }).encode())

                messages = [{"message_id": i + 1, "text": "Stored fact", "ocr_text": "",
                             "date_utc": "2026-10-20T00:00:00+00:00"} for i in range(count)]
                with recording_digest(conn), patch.object(openai_api._JSON_OPENER, "open", side_effect=provider):
                    with self.assertRaises(openai_api.OpenAIRequestError):
                        digest_pipeline.summarize_channel_batches(
                            conn, api_key="fixture-key", config=config, channel="@fixture",
                            channel_name="Fixture", since="2026-10-20", until="2026-10-20",
                            total_message_count=count, messages=iter(messages),
                        )
                rows = conn.execute(
                    "SELECT stage,status,request_index,message_count FROM ai_usage_log ORDER BY id"
                ).fetchall()
                self.assertEqual(len(calls), failure_index)
                self.assertEqual(len(rows), failure_index)
                self.assertEqual(tuple(rows[-1]), (stage, "failed", failure_index,
                    count if stage != "batch" else 2))
                self.assertTrue(all(row["status"] == "succeeded" for row in rows[:-1]))

    def test_http_initialization_failures_replace_previous_audit(self) -> None:
        for failure in ("proxy", "dependency"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                audit = Path(tmp) / "digest.last_attempt.json"
                audit.write_text(json.dumps({"run_id": "old", "status": "sent"}))
                args = telegram_digest.build_parser().parse_args(["run", "--channel", "@fixture"])
                args.audit_run_id = "fixture-" + failure
                password = "proxy-fixture-redaction-marker"
                proxies = {"https": f"http://fixture:{password}@proxy.invalid"} if failure == "proxy" else {}
                expected = ValueError if failure == "proxy" else ModuleNotFoundError
                modules = {"urllib3": None} if failure == "dependency" else {}
                with patch.object(telegram_digest, "DIGEST_LAST_ATTEMPT_LOG", audit), \
                     patch("common.http.request.getproxies", return_value=proxies), \
                     patch.dict(sys.modules, modules), \
                     patch.object(telegram_digest.history_client, "resolve_runtime") as resolve:
                    with self.assertRaises(expected):
                        telegram_digest.cmd_run(args)
                payload = json.loads(audit.read_text())
                self.assertEqual(payload["run_id"], args.audit_run_id)
                self.assertEqual(payload["status"], "failed")
                self.assertEqual(payload["phase"], "starting")
                self.assertIsNotNone(payload["finished_at"])
                self.assertTrue(payload["error"])
                self.assertNotIn(password, str(payload))
                resolve.assert_not_called()

    def test_http_session_is_closed_after_later_startup_failure(self) -> None:
        from common.http import current_urlopen

        sessions = []

        def fail_runtime():
            sender = current_urlopen()
            self.assertIsNotNone(sender)
            sessions.append(sender.__self__)
            raise RuntimeError("fixture runtime failure")

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(telegram_digest, "DIGEST_LAST_ATTEMPT_LOG", Path(tmp) / "audit.json"), \
             patch("common.http.request.getproxies", return_value={}), \
             patch.object(telegram_digest.history_client, "resolve_runtime", side_effect=fail_runtime):
            args = telegram_digest.build_parser().parse_args(["run"])
            with self.assertRaisesRegex(RuntimeError, "fixture runtime failure"):
                telegram_digest.cmd_run(args)
            payload = json.loads((Path(tmp) / "audit.json").read_text())
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(len(sessions), 1)
        self.assertTrue(sessions[0]._closed)
        self.assertIsNone(current_urlopen())

    def test_digest_ai_and_delivery_use_run_scoped_http_sender(self) -> None:
        calls = []

        def send(req, *, timeout):
            calls.append((req.full_url, timeout))
            payload = (
                {"output": [{"content": [{"type": "output_text", "text": "summary"}]}]}
                if req.host == "api.openai.com"
                else {"ok": True, "result": {"message_id": 1}}
            )
            return io.BytesIO(json.dumps(payload).encode())

        with telegram_digest.pooled_http_session() as session:
            with patch.object(session, "urlopen", side_effect=send):
                result = digest_pipeline.run_openai_digest(
                    "fixture", "fixture-model", "system", "prompt",
                    prompt_cache_key="fixture", cache_breakpoint_marker="",
                    reasoning_effort="low", reasoning_summary="none",
                    timeout_seconds=17,
                )
                telegram_digest.send_digest_message("fixture", 1, result.text)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], ("https://api.openai.com/v1/responses", 17))
        self.assertEqual(calls[1][0], "https://api.telegram.org/botfixture/sendMessage")

    def write_prompt_bundle(self, directory: Path, content: str = TEST_DIGEST_PROMPTS) -> Path:
        prompt_file = directory / "digest_prompts.toml"
        prompt_file.write_text(content, encoding="utf-8")
        return prompt_file

    def test_write_digest_last_attempt_overwrites_previous_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            original_project_root = telegram_digest.PROJECT_ROOT
            original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
            original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
            try:
                telegram_digest.PROJECT_ROOT = Path(tmp_dir)
                telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
                telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"
                telegram_digest.write_digest_last_attempt({"status": "started", "started_at": "2026-05-04T06:00:00+00:00"})
                telegram_digest.write_digest_last_attempt(
                    {
                        "status": "sent",
                        "started_at": "2026-05-04T06:00:00+00:00",
                        "finished_at": "2026-05-04T06:10:00+00:00",
                    }
                )
                payload = json.loads((Path(tmp_dir) / "data" / "launchd" / "digest.last_attempt.json").read_text(encoding="utf-8"))
            finally:
                telegram_digest.PROJECT_ROOT = original_project_root
                telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
                telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log

        self.assertEqual(payload["status"], "sent")
        self.assertEqual(payload["finished_at"], "2026-05-04T06:10:00+00:00")

    def test_configure_digest_cli_logging_writes_project_launchd_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
            original_stdout = sys.stdout
            original_stderr = sys.stderr
            original_xpc_service_name = os.environ.get("XPC_SERVICE_NAME")
            try:
                telegram_digest.LAUNCHD_LOG_DIR = Path(tmp_dir) / "data" / "launchd"
                if "XPC_SERVICE_NAME" in os.environ:
                    del os.environ["XPC_SERVICE_NAME"]
                sys.stdout = io.StringIO()
                sys.stderr = io.StringIO()
                with telegram_digest.configure_digest_cli_logging():
                    print("stdout-line")
                    print("stderr-line", file=sys.stderr)
                startup_text = (telegram_digest.LAUNCHD_LOG_DIR / "digest.startup.log").read_text(encoding="utf-8")
                stdout_text = (telegram_digest.LAUNCHD_LOG_DIR / "digest.stdout.log").read_text(encoding="utf-8")
                stderr_text = (telegram_digest.LAUNCHD_LOG_DIR / "digest.stderr.log").read_text(encoding="utf-8")
            finally:
                telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
                sys.stdout = original_stdout
                sys.stderr = original_stderr
                if original_xpc_service_name is None:
                    os.environ.pop("XPC_SERVICE_NAME", None)
                else:
                    os.environ["XPC_SERVICE_NAME"] = original_xpc_service_name

        self.assertIn("starting telegram digest", startup_text)
        self.assertIn("stdout-line", stdout_text)
        self.assertIn("stderr-line", stderr_text)

    def test_resolve_digest_config_reads_prompt_templates_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(Path(tmp_dir))
            config = {
                "processing": {
                    "model": "test-model",
                    "ocr": "false",
                },
                "digest": {
                    "time": "09:30",
                    "since": "yesterday",
                    "until": "today",
                    "sync_mode": "tail",
                    "min_messages_for_ai": "7",
                    "separator_text": "────────",
                },
                "digest_ai": {
                    "max_output_tokens": "900",
                    "reasoning_effort": "low",
                    "reasoning_summary": "auto",
                    "openai_timeout_seconds": "45",
                    "openai_retry_attempts": "2",
                    "openai_retry_backoff_seconds": "3.5",
                    "store_prompt_text": "true",
                },
                "digest_prompts": {
                    "file": str(prompt_file),
                },
                "secrets": {
                    "openai_api_key": "op://Personal/item/openai_api_key",
                },
            }

            result = digest_settings.resolve_digest_config(config)

        self.assertEqual(result.time, "09:30")
        self.assertEqual(result.model, "test-model")
        self.assertEqual(result.run_total_timeout_seconds, 1800)
        self.assertEqual(result.termination_grace_seconds, 10)
        self.assertEqual(result.sync_total_timeout_seconds, 1800)
        self.assertEqual(result.sync_mode, "tail")
        self.assertEqual(result.messages_per_ai_pass, 0)
        self.assertEqual(result.min_messages_for_ai, 7)
        self.assertEqual(result.openai_max_output_tokens, 900)
        self.assertEqual(result.openai_reasoning_effort, "low")
        self.assertEqual(result.openai_reasoning_summary, "auto")
        self.assertEqual(result.openai_timeout_seconds, 45)
        self.assertEqual(result.openai_retry_attempts, 2)
        self.assertEqual(result.openai_retry_backoff_seconds, 3.5)
        self.assertTrue(result.store_prompt_text)
        self.assertEqual(result.separator_text, "────────")
        self.assertTrue(result.mark_read)
        self.assertFalse(result.use_ocr)
        self.assertEqual(result.system_instructions, "system prompt")
        self.assertEqual(result.shared_prompt_prefix, "Shared {channel_name} {since} {until}")
        self.assertEqual(result.cache_breakpoint_marker, "<cache-boundary>")
        self.assertEqual(
            result.single_prompt_template,
            "Single={channel_name}; {cache_breakpoint_marker} Total={message_count}; {message_block}",
        )
        self.assertEqual(
            result.batch_prompt_template,
            "Batch={batch_index}; {cache_breakpoint_marker} Count={message_count}; Prev={previous_batch_summary}; {message_block}",
        )
        self.assertEqual(
            result.final_prompt_template,
            "Final={channel_name}; {cache_breakpoint_marker} Total={message_count}; Batches={batch_count}; {batch_summary_block}",
        )
        self.assertEqual(result.openai_api_key, "op://Personal/item/openai_api_key")

    def test_digest_ai_timeout_has_one_config_owner(self) -> None:
        for value, expected in (("30", 30), (30, 30), (None, 120), ("0", 1)):
            with self.subTest(value=value), patch.object(
                digest_settings, "load_digest_prompts", return_value=tomllib.loads(TEST_DIGEST_PROMPTS)["digest_prompts"]
            ):
                ai = {"reasoning_effort": "low", "reasoning_summary": "none"}
                if value is not None:
                    ai["openai_timeout_seconds"] = value
                config = {
                    "processing": {"model": "test-model"},
                    # Only digest_ai owns the per-request AI timeout.
                    "digest": {"openai_timeout_seconds": "999"},
                    "digest_ai": ai,
                }
                self.assertEqual(digest_settings.resolve_digest_config(config).openai_timeout_seconds, expected)

    def test_digest_ai_timeout_rejects_invalid_value(self) -> None:
        config = {
            "processing": {"model": "test-model"},
            "digest_ai": {"openai_timeout_seconds": "invalid", "reasoning_effort": "low", "reasoning_summary": "none"},
        }
        with patch.object(digest_settings, "load_digest_prompts", return_value=tomllib.loads(TEST_DIGEST_PROMPTS)["digest_prompts"]):
            with self.assertRaisesRegex(SystemExit, "digest_ai.openai_timeout_seconds"):
                digest_settings.resolve_digest_config(config)

    def test_resolve_digest_config_requires_reasoning_effort(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(Path(tmp_dir))
            config = {
                "processing": {"model": "test-model"},
                "digest_ai": {"max_output_tokens": "900"},
                "digest_prompts": {"file": str(prompt_file)},
            }

            with self.assertRaises(SystemExit) as ctx:
                digest_settings.resolve_digest_config(config)

        self.assertEqual(str(ctx.exception), "Missing digest_ai.reasoning_effort in runtime config.")

    def test_resolve_digest_config_requires_reasoning_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(Path(tmp_dir))
            config = {
                "processing": {"model": "test-model"},
                "digest_ai": {"reasoning_effort": "none"},
                "digest_prompts": {"file": str(prompt_file)},
            }

            with self.assertRaises(SystemExit) as ctx:
                digest_settings.resolve_digest_config(config)

        self.assertEqual(str(ctx.exception), "Missing digest_ai.reasoning_summary in runtime config.")

    def test_run_sync_reuses_single_telethon_client_for_all_channels(self) -> None:
        original_connect_db = telegram_digest.history_client.connect_db
        original_init_db = telegram_digest.history_client.init_db
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_open_telethon_session = telegram_digest.history_client.open_telethon_session
        original_sync_one_channel = telegram_digest.history_client.sync_one_channel
        client_calls: list[str] = []
        seen_channels: list[tuple[str, int, bool, str | None]] = []

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return None

        shared_client = FakeClient()
        try:
            telegram_digest.history_client.connect_db = lambda runtime: sqlite3.connect(":memory:")
            telegram_digest.history_client.init_db = lambda conn: None
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a", "@b"]

            @asynccontextmanager
            async def fake_open_telethon_session(runtime, auth_mode):
                client_calls.append(auth_mode)
                yield shared_client

            async def fake_sync_one_channel(conn, runtime_arg, args_arg, mode_arg, channel_arg, *, client=None, auth_mode_override=None):
                seen_channels.append((channel_arg, args_arg.limit, client is shared_client, auth_mode_override))
                return {"channel": channel_arg, "processed_messages": 1}

            telegram_digest.history_client.open_telethon_session = fake_open_telethon_session
            telegram_digest.history_client.sync_one_channel = fake_sync_one_channel

            results = asyncio.run(
                telegram_digest.run_sync(
                    object(),
                    channel=None,
                    since="2026-05-30",
                    until="2026-05-30",
                    total_limit=4,
                    use_ocr=False,
                    mark_read=True,
                    mode="backfill",
                    auth_mode="user",
                )
            )
        finally:
            telegram_digest.history_client.connect_db = original_connect_db
            telegram_digest.history_client.init_db = original_init_db
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            telegram_digest.history_client.open_telethon_session = original_open_telethon_session
            telegram_digest.history_client.sync_one_channel = original_sync_one_channel

        self.assertEqual(client_calls, ["user"])
        self.assertEqual(
            seen_channels,
            [
                ("@a", 2, True, "user"),
                ("@b", 2, True, "user"),
            ],
        )
        self.assertEqual(results, [{"channel": "@a", "processed_messages": 1}, {"channel": "@b", "processed_messages": 1}])

    def test_resolve_digest_config_falls_back_to_common_process_timeout_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(Path(tmp_dir))
            config = {
                "processing": {
                    "model": "test-model",
                    "ocr": "false",
                },
                "digest": {
                    "time": "09:30",
                },
                "digest_ai": {"reasoning_effort": "none", "reasoning_summary": "auto"},
                "digest_prompts": {
                    "file": str(prompt_file),
                },
                "secrets": {
                    "openai_api_key": "op://Personal/item/openai_api_key",
                },
            }

            result = digest_settings.resolve_digest_config(config)

        self.assertEqual(
            result.run_total_timeout_seconds,
            digest_settings.DEFAULT_PROCESS_CONFIG.default_run_total_timeout_seconds,
        )
        self.assertEqual(
            result.termination_grace_seconds,
            digest_settings.DEFAULT_PROCESS_CONFIG.default_termination_grace_seconds,
        )

    def test_load_digest_prompts_resolves_relative_path_from_runtime_config_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_dir = Path(tmp_dir)
            self.write_prompt_bundle(config_dir)
            original_runtime_local_file = digest_settings.history_settings.RUNTIME_LOCAL_FILE
            try:
                digest_settings.history_settings.RUNTIME_LOCAL_FILE = config_dir / "runtime.local.toml"
                prompts = digest_settings.load_digest_prompts({"digest_prompts": {"file": "digest_prompts.toml"}})
            finally:
                digest_settings.history_settings.RUNTIME_LOCAL_FILE = original_runtime_local_file

        self.assertEqual(prompts["system_instructions"], "system prompt")
        self.assertEqual(prompts["shared_prompt_prefix"], "Shared {channel_name} {since} {until}")

    def test_resolve_digest_config_requires_digest_prompt_file_reference(self) -> None:
        with self.assertRaises(SystemExit) as context:
            digest_settings.resolve_digest_config({"processing": {"model": "test-model"}})

        self.assertIn("Missing digest_prompts.file", str(context.exception))

    def test_resolve_digest_config_rejects_invalid_timeout_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(Path(tmp_dir))
            with self.assertRaises(SystemExit) as context:
                digest_settings.resolve_digest_config(
                    {
                        "processing": {"model": "test-model"},
                        "digest": {
                            "run_total_timeout_seconds": "bad",
                            "termination_grace_seconds": "10",
                        },
                        "digest_prompts": {"file": str(prompt_file)},
                    }
                )

        self.assertIn("Invalid digest.min_messages_for_ai", str(context.exception))
        self.assertIn("digest.run_total_timeout_seconds", str(context.exception))
        self.assertIn("digest.termination_grace_seconds", str(context.exception))

    def test_load_digest_prompts_requires_all_prompt_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(
                Path(tmp_dir),
                content="""[digest_prompts]
system_instructions = "system prompt"
shared_prompt_prefix = "Shared {channel_name} {since} {until}"
cache_breakpoint_marker = "<cache-boundary>"
single_digest_template = "Single={channel_name}; {cache_breakpoint_marker} Total={message_count}; {message_block}"
batch_digest_template = "Batch={batch_index}; {cache_breakpoint_marker}"
""",
            )

            with self.assertRaises(SystemExit) as context:
                digest_settings.load_digest_prompts({"digest_prompts": {"file": str(prompt_file)}})

        self.assertIn("digest_prompts.final_digest_template", str(context.exception))

    def test_load_digest_prompts_requires_one_cache_breakpoint_placeholder_per_template(self) -> None:
        invalid_templates = (
            TEST_DIGEST_PROMPTS.replace("{cache_breakpoint_marker}", "", 1),
            TEST_DIGEST_PROMPTS.replace(
                "{cache_breakpoint_marker}",
                "{cache_breakpoint_marker} {cache_breakpoint_marker}",
                1,
            ),
        )
        for content in invalid_templates:
            with self.subTest(content=content):
                with tempfile.TemporaryDirectory() as tmp_dir:
                    prompt_file = self.write_prompt_bundle(Path(tmp_dir), content=content)

                    with self.assertRaises(SystemExit) as context:
                        digest_settings.load_digest_prompts({"digest_prompts": {"file": str(prompt_file)}})

                self.assertIn(
                    "single_digest_template must contain {cache_breakpoint_marker} exactly once",
                    str(context.exception),
                )

    def test_repository_prompt_templates_keep_dynamic_data_after_static_rules(self) -> None:
        prompt_file = MODULE_PATH.parent / "config" / "digest_prompts.toml"
        with prompt_file.open("rb") as fh:
            prompts = tomllib.load(fh)["digest_prompts"]

        dynamic_fields = {
            "single_digest_template": ("{channel_name}", "{since}", "{until}", "{message_count}", "{message_block}"),
            "batch_digest_template": (
                "{channel_name}",
                "{since}",
                "{until}",
                "{batch_index}",
                "{message_count}",
                "{message_block}",
                "{previous_batch_summary}",
            ),
            "final_digest_template": (
                "{channel_name}",
                "{since}",
                "{until}",
                "{message_count}",
                "{batch_count}",
                "{batch_summary_block}",
            ),
        }
        for template_name, fields in dynamic_fields.items():
            template = prompts[template_name]
            data_marker = template.index(digest_settings.PROMPT_CACHE_BREAKPOINT_PLACEHOLDER)
            for field in fields:
                self.assertNotIn(field, template[:data_marker])
                self.assertIn(field, template[data_marker:])

    def test_resolve_digest_window_uses_relative_defaults(self) -> None:
        config = digest_settings.DigestConfig(
            time="08:00",
            since="yesterday",
            until="yesterday",
            model="gpt-5-mini",
            sync_mode="update",
            run_total_timeout_seconds=1800,
            termination_grace_seconds=10,
            sync_total_timeout_seconds=1800,
            messages_per_ai_pass=100,
            message_text_max_chars=450,
            message_ocr_max_chars=300,
            message_block_max_chars=50000,
            min_messages_for_ai=1,
            separator_text="",
            mark_read=False,
            use_ocr=True,
            system_instructions="system",
            shared_prompt_prefix="shared {channel_name} {since} {until}",
            cache_breakpoint_marker="<cache-boundary>",
            single_prompt_template="{channel_name} {message_count} {message_block}",
            batch_prompt_template="{channel_name} {message_block}",
            final_prompt_template="{channel_name} {batch_summary_block}",
            openai_api_key="k",
            openai_reasoning_effort="none",
            openai_reasoning_summary="auto",
        )

        since, until = digest_settings.resolve_digest_window(
            config,
            now=datetime(2026, 3, 18, 7, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(since, "2026-03-17")
        self.assertEqual(until, "2026-03-17")

    def test_resolve_relative_date_token_supports_week_and_month_aliases(self) -> None:
        today = datetime(2026, 3, 18, 8, 0, tzinfo=timezone.utc).date()
        self.assertEqual(digest_settings.resolve_relative_date_token("week", today), "2026-03-11")
        self.assertEqual(digest_settings.resolve_relative_date_token("month", today), "2026-02-16")
        self.assertEqual(digest_settings.resolve_relative_date_token("-3d", today), "2026-03-15")

    def test_normalize_digest_window_values_resolves_cli_aliases(self) -> None:
        since, until = digest_settings.normalize_digest_window_values(
            "yesterday",
            "week",
            now=datetime(2026, 3, 18, 8, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(since, "2026-03-17")
        self.assertEqual(until, "2026-03-11")

    def test_render_message_block_includes_sender_metadata(self) -> None:
        rendered = digest_pipeline.render_message_block(
            [
                {
                    "channel_id": 123,
                    "title": "vc.ru",
                    "username": "vcnews",
                    "message_id": 1,
                    "date_utc": "2026-03-17T09:00:00+00:00",
                    "sender_username": "alice",
                    "sender_display_name": "Alice",
                    "forwards": 12,
                    "replies": 34,
                    "text": "hello",
                    "ocr_text": "caption",
                }
            ],
            max_chars=500,
            message_text_max_chars=450,
            message_ocr_max_chars=300,
        )

        self.assertEqual(rendered.channel_name, "vc.ru")
        self.assertEqual(rendered.message_count, 1)
        self.assertIn("sender=Alice (@alice)", rendered.message_block)
        self.assertIn("link=https://t.me/vcnews/1", rendered.message_block)
        self.assertIn("forwards=12", rendered.message_block)
        self.assertIn("replies=34", rendered.message_block)
        self.assertIn("ocr=caption", rendered.message_block)

    def test_send_digest_message_sends_text_only(self) -> None:
        sent: list[str] = []
        original_send_chunks = telegram_digest.bridge.send_text_chunks
        try:
            telegram_digest.bridge.send_text_chunks = lambda token, chat_id, text, chunk_size=None, parse_mode=None: sent.append(text)
            telegram_digest.send_digest_message(
                "token",
                42,
                "digest text",
            )
        finally:
            telegram_digest.bridge.send_text_chunks = original_send_chunks

    def test_run_openai_digest_retries_after_timeout(self) -> None:
        attempts = {"count": 0}
        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return json_bytes

        json_bytes = b'{"id":"resp_1","status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"summary"}]}],"usage":{"input_tokens":10,"output_tokens":5,"total_tokens":15,"output_tokens_details":{"reasoning_tokens":3}}}'

        def fake_urlopen(req, timeout=120):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise TimeoutError("The read operation timed out")
            return FakeResponse()

        result = digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.4-mini",
            "system",
            "prompt",
            prompt_cache_key="digest:test",
            cache_breakpoint_marker="<cache-boundary>",
            reasoning_effort="none",
            reasoning_summary="auto",
            urlopen_func=fake_urlopen,
            sleep_func=lambda seconds: None,
        )

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(result.text, "summary")
        self.assertEqual(result.usage.reasoning_tokens, 3)
        self.assertEqual(result.usage.response_status, "completed")
        self.assertEqual(result.usage.output_chars, len("summary"))

    def test_run_openai_digest_retries_503_with_exponential_backoff(self) -> None:
        attempts = {"count": 0}
        delays: list[float] = []

        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return b'{"id":"resp_1","output_text":"summary"}'

        def fake_urlopen(req, timeout=120):
            attempts["count"] += 1
            if attempts["count"] == 1:
                headers = Message()
                headers["x-request-id"] = "req_503"
                raise error.HTTPError(
                    "https://api.openai.com/v1/responses",
                    503,
                    "overloaded",
                    headers,
                    io.BytesIO(b'{"error":{"type":"server_error","code":"overloaded"}}'),
                )
            return FakeResponse()

        result = digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.4-mini",
            "system",
            "prompt",
            prompt_cache_key="digest:test",
            cache_breakpoint_marker="<cache-boundary>",
            reasoning_effort="none",
            reasoning_summary="auto",
            retry_backoff_seconds=2,
            urlopen_func=fake_urlopen,
            sleep_func=delays.append,
            random_func=lambda: 0.5,
        )

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(delays, [3.0])
        self.assertEqual(result.text, "summary")

    def test_run_openai_digest_respects_retry_after_for_429(self) -> None:
        attempts = {"count": 0}
        delays: list[float] = []

        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return b'{"id":"resp_1","output_text":"summary"}'

        def fake_urlopen(req, timeout=120):
            attempts["count"] += 1
            if attempts["count"] == 1:
                headers = Message()
                headers["Retry-After"] = "7"
                raise error.HTTPError(
                    "https://api.openai.com/v1/responses",
                    429,
                    "rate limited",
                    headers,
                    io.BytesIO(b'{"error":{"type":"rate_limit_error","code":"rate_limit_exceeded"}}'),
                )
            return FakeResponse()

        digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.4-mini",
            "system",
            "prompt",
            prompt_cache_key="digest:test",
            cache_breakpoint_marker="<cache-boundary>",
            reasoning_effort="none",
            reasoning_summary="auto",
            urlopen_func=fake_urlopen,
            sleep_func=delays.append,
        )

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(delays, [7.0])

    def test_run_openai_digest_does_not_retry_403_and_keeps_diagnostics(self) -> None:
        attempts = {"count": 0}

        def fake_urlopen(req, timeout=120):
            attempts["count"] += 1
            headers = Message()
            headers["x-request-id"] = "req_403"
            raise error.HTTPError(
                "https://api.openai.com/v1/responses",
                403,
                "forbidden",
                headers,
                io.BytesIO(
                    b'{"error":{"type":"permission_error","code":"content_policy_violation","message":"blocked"}}'
                ),
            )

        with self.assertRaises(digest_pipeline.OpenAIDigestRequestError) as ctx:
            digest_pipeline.run_openai_digest(
                "k",
                "gpt-5.4-mini",
                "system",
                "prompt",
                prompt_cache_key="digest:test",
                cache_breakpoint_marker="<cache-boundary>",
                reasoning_effort="none",
                reasoning_summary="auto",
                urlopen_func=fake_urlopen,
                sleep_func=lambda seconds: self.fail("403 must not be retried"),
            )

        self.assertEqual(attempts["count"], 1)
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.error_code, "content_policy_violation")
        self.assertEqual(ctx.exception.request_id, "req_403")
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(ctx.exception.operator_summary(), "HTTP 403 (permission_error; not retryable)")

    def test_openai_usage_error_message_includes_safe_network_diagnostics(self) -> None:
        exc = digest_pipeline.OpenAIDigestRequestError(
            "OpenAI API network request failed.",
            error_type="network_error",
            cause_type="OSError",
            cause_errno="ENETDOWN",
            cause_message="Network is down",
            attempts_made=3,
            retry_exhausted=True,
        )

        self.assertEqual(
            digest_pipeline.openai_usage_error_message(exc),
            "OpenAI API network request failed. [cause_type=OSError, cause_errno=ENETDOWN, "
            "cause_message=Network is down, attempts_made=3, retry_exhausted=true]",
        )

    def test_run_openai_digest_does_not_retry_nontransient_429(self) -> None:
        attempts = {"count": 0}

        def fake_urlopen(req, timeout=120):
            attempts["count"] += 1
            raise error.HTTPError(
                "https://api.openai.com/v1/responses",
                429,
                "credits exhausted",
                Message(),
                io.BytesIO(b'{"error":{"type":"insufficient_quota","code":"credit_balance_exhausted"}}'),
            )

        with self.assertRaises(digest_pipeline.OpenAIDigestRequestError) as ctx:
            digest_pipeline.run_openai_digest(
                "k",
                "gpt-5.4-mini",
                "system",
                "prompt",
                prompt_cache_key="digest:test",
                cache_breakpoint_marker="<cache-boundary>",
                reasoning_effort="none",
                reasoning_summary="auto",
                urlopen_func=fake_urlopen,
                sleep_func=lambda seconds: self.fail("quota errors must not be retried"),
            )

        self.assertEqual(attempts["count"], 1)
        self.assertEqual(ctx.exception.error_code, "credit_balance_exhausted")
        self.assertFalse(ctx.exception.retryable)

    def test_run_openai_digest_accepts_empty_text_when_output_limit_is_reached(self) -> None:
        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return (
                    b'{"id":"resp_1","status":"incomplete",'
                    b'"incomplete_details":{"reason":"max_output_tokens"},'
                    b'"output":[{"type":"reasoning","summary":[]}],'
                    b'"usage":{"input_tokens":10,"output_tokens":1500,"total_tokens":1510}}'
                )

        result = digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.4-mini",
            "system",
            "prompt",
            prompt_cache_key="digest:test",
            cache_breakpoint_marker="<cache-boundary>",
            reasoning_effort="low",
            reasoning_summary="auto",
            max_output_tokens=1500,
            urlopen_func=lambda req, timeout=120: FakeResponse(),
        )

        self.assertEqual(result.text, "")
        self.assertEqual(result.usage.output_chars, 0)
        self.assertTrue(digest_pipeline.has_reached_output_token_limit(result.usage))

    def test_run_openai_digest_keeps_legacy_prompt_payload_for_gpt_5_4(self) -> None:
        captured_payload: dict[str, object] = {}

        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return b'{"id":"resp_1","output_text":"summary"}'

        def fake_urlopen(req, timeout=120):
            captured_payload.update(json.loads(req.data.decode("utf-8")))
            return FakeResponse()

        marker = "<cache-boundary>"
        prompt = f"static prompt\n\n{marker}\ndynamic payload"
        digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.4-mini",
            "system",
            prompt,
            prompt_cache_key="digest:test",
            cache_breakpoint_marker=marker,
            reasoning_effort="low",
            reasoning_summary="auto",
            urlopen_func=fake_urlopen,
        )

        self.assertEqual(captured_payload["input"], prompt)
        self.assertEqual(captured_payload["reasoning"], {"effort": "low", "summary": "auto"})
        self.assertNotIn("prompt_cache_options", captured_payload)

        digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.4-mini",
            "system",
            prompt,
            prompt_cache_key="digest:test",
            cache_breakpoint_marker=marker,
            reasoning_effort="low",
            reasoning_summary="none",
            urlopen_func=fake_urlopen,
        )

        self.assertEqual(captured_payload["reasoning"], {"effort": "low"})

    def test_run_openai_digest_adds_explicit_cache_breakpoint_for_gpt_5_6(self) -> None:
        captured_payload: dict[str, object] = {}

        class FakeResponse:
            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return b'{"id":"resp_1","output_text":"summary"}'

        def fake_urlopen(req, timeout=120):
            captured_payload.update(json.loads(req.data.decode("utf-8")))
            return FakeResponse()

        marker = "<cache-boundary>"
        prompt = f"static prompt\n\n{marker}\ndynamic payload"
        digest_pipeline.run_openai_digest(
            "k",
            "gpt-5.6-luna",
            "system",
            prompt,
            prompt_cache_key="digest:test",
            cache_breakpoint_marker=marker,
            reasoning_effort="low",
            reasoning_summary="auto",
            urlopen_func=fake_urlopen,
        )

        self.assertEqual(captured_payload["prompt_cache_options"], {"mode": "explicit"})
        content = captured_payload["input"][0]["content"]
        self.assertEqual(content[0]["text"] + content[1]["text"], prompt)
        self.assertEqual(content[0]["prompt_cache_breakpoint"], {"mode": "explicit"})
        self.assertNotIn("prompt_cache_breakpoint", content[1])

    def test_run_openai_digest_raises_after_exhausted_timeouts(self) -> None:
        attempts = {"count": 0}

        def fake_urlopen(req, timeout=120):
            attempts["count"] += 1
            raise error.URLError("timed out")

        with self.assertRaises(digest_pipeline.OpenAIDigestRequestError) as ctx:
            digest_pipeline.run_openai_digest(
                "k",
                "gpt-5.4-mini",
                "system",
                "prompt",
                prompt_cache_key="digest:test",
                cache_breakpoint_marker="<cache-boundary>",
                reasoning_effort="none",
                reasoning_summary="auto",
                urlopen_func=fake_urlopen,
                sleep_func=lambda seconds: None,
            )

        self.assertEqual(attempts["count"], digest_settings.OPENAI_DIGEST_RETRY_ATTEMPTS)
        self.assertEqual(ctx.exception.error_type, "network_error")

    def test_build_channel_digest_message_appends_separator_text(self) -> None:
        message = digest_rendering.build_channel_digest_message(
            "Channel A",
            since="2026-03-17",
            until="2026-03-17",
            message_count=3,
            summary="Главные темы дня: тема.",
            separator_text="────────",
        )

        self.assertTrue(message.endswith("────────\n────────"))

    def test_build_channel_digest_message_appends_char_limit_warning(self) -> None:
        message = digest_rendering.build_channel_digest_message(
            "Channel A",
            since="2026-03-17",
            until="2026-03-17",
            message_count=3,
            summary="Главные темы дня: тема.",
            char_limit_reached=True,
        )

        self.assertIn("достигнут лимит message_block_max_chars", message)

    def test_build_channel_digest_message_appends_output_token_limit_warning(self) -> None:
        message = digest_rendering.build_channel_digest_message(
            "Channel A",
            since="2026-03-17",
            until="2026-03-17",
            message_count=3,
            summary="Главные темы дня: тема.",
            output_token_limit_reached=True,
            output_token_limit=1200,
            sync_limit_reached=True,
        )

        self.assertIn("ответ ИИ достиг лимита выходных токенов (1200)", message)
        self.assertGreater(
            message.index("ответ ИИ достиг лимита выходных токенов"),
            message.index("достигнут sync_limit"),
        )

    def test_has_reached_output_token_limit_requires_explicit_incomplete_status(self) -> None:
        at_limit = OpenAIUsage(100, 0, 0, 1200, 1300, 50)
        incomplete = OpenAIUsage(
            100,
            0,
            0,
            500,
            600,
            50,
            response_status="incomplete",
            incomplete_reason="max_output_tokens",
        )
        below_limit = OpenAIUsage(100, 0, 0, 1199, 1299, 50)

        self.assertFalse(digest_pipeline.has_reached_output_token_limit(at_limit))
        self.assertTrue(digest_pipeline.has_reached_output_token_limit(incomplete))
        self.assertFalse(digest_pipeline.has_reached_output_token_limit(below_limit))

    def test_build_channel_digest_message_appends_sync_limit_warning(self) -> None:
        message = digest_rendering.build_channel_digest_message(
            "Channel A",
            since="2026-03-17",
            until="2026-03-17",
            message_count=3,
            summary="Главные темы дня: тема.",
            sync_limit_reached=True,
        )

        self.assertIn("достигнут sync_limit", message)

    def test_build_message_link_uses_private_channel_fallback(self) -> None:
        link = build_message_link({"channel_id": 2428609899, "message_id": 8, "username": None})
        self.assertEqual(link, "https://t.me/c/2428609899/8")

    def test_resolve_display_channel_name_uses_db_title_when_preview_is_empty(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE channels (
                channel_id INTEGER PRIMARY KEY,
                access_hash INTEGER,
                username TEXT,
                title TEXT NOT NULL,
                channel_type TEXT NOT NULL,
                raw_json TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO channels (
                channel_id, access_hash, username, title, channel_type, raw_json, first_seen_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                123,
                None,
                "safetraveltrip",
                "Визы, выезд и вояжи в условиях санкций",
                "Channel",
                "{}",
                "2026-04-05T00:00:00+00:00",
                "2026-04-05T00:00:00+00:00",
            ),
        )

        self.assertEqual(
            telegram_digest.resolve_display_channel_name(conn, "@safetraveltrip", ""),
            "Визы, выезд и вояжи в условиях санкций",
        )

    def test_format_digest_summary_for_telegram_adds_blank_lines_but_keeps_popular_dense(self) -> None:
        summary = "\n".join(
            [
                "Заметны три главные темы.",
                "Главные темы дня: тема 1 и тема 2.",
                "- Первый пункт",
                "- Второй пункт",
                "Наиболее популярное",
                "<https://t.me/refugecard/1> - Пункт 1",
                "<https://t.me/refugecard/2> - Пункт 2",
                "Незакрытые вопросы/продолжения",
                "- Вопрос 1",
                "- Вопрос 2",
            ]
        )

        formatted = digest_rendering.format_digest_summary_for_telegram(summary)

        self.assertIn("<b>Главные темы дня</b>\nЗаметны три главные темы.\n\n<b>Главные темы дня</b>\nтема 1 и тема 2.", formatted)
        self.assertIn("<b>Главные темы дня</b>\nтема 1 и тема 2.\n\n- Первый пункт\n\n- Второй пункт", formatted)
        self.assertIn("<b>Наиболее популярное</b>\nhttps://t.me/refugecard/1 - Пункт 1\nhttps://t.me/refugecard/2 - Пункт 2", formatted)
        self.assertIn("<b>Незакрытые вопросы/продолжения</b>\n- Вопрос 1\n\n- Вопрос 2", formatted)

    def test_format_digest_summary_for_telegram_keeps_plain_popular_links_dense(self) -> None:
        summary = "\n".join(
            [
                "Главные темы дня: тема.",
                "Наиболее популярное",
                "https://t.me/tlbootcamp/245438 - Продуктивность как ловушка",
                "https://t.me/tlbootcamp/245467 - Ищу продактов для интервью о встречах",
                "https://t.me/tlbootcamp/245472 - В канбане работа никогда не заканчивается",
            ]
        )

        formatted = digest_rendering.format_digest_summary_for_telegram(summary)

        self.assertIn(
            "<b>Наиболее популярное</b>\n"
            "https://t.me/tlbootcamp/245438 - Продуктивность как ловушка\n"
            "https://t.me/tlbootcamp/245467 - Ищу продактов для интервью о встречах\n"
            "https://t.me/tlbootcamp/245472 - В канбане работа никогда не заканчивается",
            formatted,
        )
        self.assertNotIn(
            "https://t.me/tlbootcamp/245438 - Продуктивность как ловушка\n\n"
            "https://t.me/tlbootcamp/245467 - Ищу продактов для интервью о встречах",
            formatted,
        )

    def test_repair_popular_links_in_summary_rewrites_external_urls_to_message_links(self) -> None:
        messages = [
            {
                "channel_id": 1869930854,
                "title": "Живу в Испании Чат | Digital nomad visa Spain",
                "username": "nomadespanolchat",
                "message_id": 10293,
                "date_utc": "2026-05-30T08:20:11+00:00",
                "text": "https://www.boe.es/eli/es/ai/2022/07/21/(2)",
                "ocr_text": None,
            },
            {
                "channel_id": 1869930854,
                "title": "Живу в Испании Чат | Digital nomad visa Spain",
                "username": "nomadespanolchat",
                "message_id": 10297,
                "date_utc": "2026-05-30T08:53:04+00:00",
                "text": "есть  https://www.seg-social.es/wps/portal/wss/internet/InformacionUtil/32078/32253",
                "ocr_text": None,
            },
            {
                "channel_id": 1869930854,
                "title": "Живу в Испании Чат | Digital nomad visa Spain",
                "username": "nomadespanolchat",
                "message_id": 10306,
                "date_utc": "2026-05-30T14:44:17+00:00",
                "text": "ну, если вы в РФ и банк в РФ, то, наверное, проще взять выписку с печатью в самом банке.",
                "ocr_text": None,
            },
            {
                "channel_id": 1869930854,
                "title": "Живу в Испании Чат | Digital nomad visa Spain",
                "username": "nomadespanolchat",
                "message_id": 10312,
                "date_utc": "2026-05-30T16:31:43+00:00",
                "text": "Доверенность делается в консульстве рф на Васю или брата/свата/маму",
                "ocr_text": None,
            },
            {
                "channel_id": 1869930854,
                "title": "Живу в Испании Чат | Digital nomad visa Spain",
                "username": "nomadespanolchat",
                "message_id": 10310,
                "date_utc": "2026-05-30T15:41:11+00:00",
                "text": "Всем привет! Кому-нибудь удалось в последние несколько дней поймать ситу на отпечатки?",
                "ocr_text": None,
            },
        ]
        summary = "\n".join(
            [
                "Главные темы дня: подтверждение доходов и банковских выписок для документов, а также вопросы по записи на отпечатки.",
                "Наиболее популярное",
                "1. https://www.boe.es/eli/es/ai/2022/07/21/(2) - Соглашение Испании и Молдовы по соцстраху",
                "2. https://www.seg-social.es/wps/portal/wss/internet/InformacionUtil/32078/32253 - Страница Seg-Social по теме соглашения",
                "3. https://t.me/nomadespanolchat/10306 - Как проверяют выписки из банковских приложений",
                "4. https://t.me/nomadespanolchat/10312 - Доверенность в консульстве РФ для получения выписки",
                "5. https://t.me/nomadespanolchat/10310 - Есть ли запись на отпечатки в последние дни",
            ]
        )

        repaired = digest_rendering.repair_popular_links_in_summary(summary, messages)

        self.assertIn("https://t.me/nomadespanolchat/10293 - Соглашение Испании и Молдовы по соцстраху", repaired)
        self.assertIn("https://t.me/nomadespanolchat/10297 - Страница Seg-Social по теме соглашения", repaired)
        self.assertNotIn("https://www.boe.es/eli/es/ai/2022/07/21/(2)", repaired)
        self.assertNotIn("https://www.seg-social.es/wps/portal/wss/internet/InformacionUtil/32078/32253", repaired)

    def test_repair_popular_links_in_summary_rewrites_bulleted_external_and_public_links(self) -> None:
        messages = [
            {
                "channel_id": 1449711572,
                "title": "Mentors @ GetMentor.dev",
                "username": None,
                "message_id": 54394,
                "date_utc": "2026-06-01T06:23:32+00:00",
                "text": "ещё наброс про ИИ конкретно для 1Сников делал недавно: https://habr.com/ru/articles/1040812/",
                "ocr_text": None,
            },
            {
                "channel_id": 1449711572,
                "title": "Mentors @ GetMentor.dev",
                "username": None,
                "message_id": 54397,
                "date_utc": "2026-06-01T08:25:33+00:00",
                "text": "https://tolk.ws/@wingedfox/630-kak-pisat-knizhku-s-ii-uroki-i-vyvody?utm_source=tolk_ref&utm_campaign=44b085b8d9910756 Вот немного про мой опыт затачивания ИИшки в процессе написания книги",
                "ocr_text": None,
            },
            {
                "channel_id": 1449711572,
                "title": "Mentors @ GetMentor.dev",
                "username": None,
                "message_id": 54404,
                "date_utc": "2026-06-01T16:36:16+00:00",
                "text": "Мы запускаем Гильдию ИИ-Инженеров 🤖 https://t.me/ai_engineers_guild",
                "ocr_text": None,
            },
            {
                "channel_id": 1449711572,
                "title": "Mentors @ GetMentor.dev",
                "username": None,
                "message_id": 54401,
                "date_utc": "2026-06-01T15:57:06+00:00",
                "text": "нарушу ли я правила, если кину сюда анонс макрокомьюинити ИИ инжинерной гильдии?",
                "ocr_text": None,
            },
        ]
        summary = "\n".join(
            [
                "Главные темы дня",
                "ИИ в работе и запуск гильдии ИИ-инженеров",
                "Наиболее популярное",
                "- https://habr.com/ru/articles/1040812/ - ИИ для 1С: обсуждение статьи и оговорок к её выводам",
                "- https://tolk.ws/@wingedfox/630-kak-pisat-knizhku-s-ii-uroki-i-vyvody?utm_source=tolk_ref&utm_campaign=44b085b8d9910756 - Опыт использования ИИ при написании книги",
                "- https://t.me/ai_engineers_guild - Запуск Гильдии ИИ-инженеров",
                "- https://t.me/c/1449711572/54401 - Можно ли публиковать анонс сообщества в чате",
            ]
        )

        repaired = digest_rendering.repair_popular_links_in_summary(summary, messages)

        self.assertIn("- https://t.me/c/1449711572/54394 - ИИ для 1С: обсуждение статьи и оговорок к её выводам", repaired)
        self.assertIn("- https://t.me/c/1449711572/54397 - Опыт использования ИИ при написании книги", repaired)
        self.assertIn("- https://t.me/c/1449711572/54404 - Запуск Гильдии ИИ-инженеров", repaired)
        self.assertIn("- https://t.me/c/1449711572/54401 - Можно ли публиковать анонс сообщества в чате", repaired)
        self.assertNotIn("https://habr.com/ru/articles/1040812/", repaired)
        self.assertNotIn("https://tolk.ws/@wingedfox/630-kak-pisat-knizhku-s-ii-uroki-i-vyvody?utm_source=tolk_ref&utm_campaign=44b085b8d9910756", repaired)
        self.assertNotIn("https://t.me/ai_engineers_guild - Запуск Гильдии ИИ-инженеров", repaired)

    def test_format_digest_summary_for_telegram_normalizes_lead_line_named_as_main_topics(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главные темы дня — eSIM, переводы и налоговые уведомления.",
                    "- Первый пункт",
                ]
            ),
        )

        self.assertIn("<b>Главные темы дня</b>\neSIM, переводы и налоговые уведомления.", formatted)
        self.assertNotIn("<b>Главные темы дня — eSIM", formatted)

    def test_format_digest_summary_for_telegram_normalizes_singular_main_topic_lead_line(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главная тема дня — рабочие схемы переводов и доступность карт.",
                    "- Первый пункт",
                ]
            ),
        )

        self.assertIn("<b>Главные темы дня</b>\nрабочие схемы переводов и доступность карт.", formatted)
        self.assertNotIn("Главная тема дня —", formatted)

    def test_format_digest_summary_for_telegram_accepts_case_insensitive_main_topics(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "главные темы дня: eSIM, переводы и налоговые уведомления.",
                    "- Первый пункт",
                ]
            ),
        )

        self.assertIn("<b>Главные темы дня</b>\neSIM, переводы и налоговые уведомления.", formatted)

    def test_format_digest_summary_for_telegram_accepts_short_main_topics_heading(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главные темы: eSIM, переводы и налоговые уведомления.",
                    "- Первый пункт",
                ]
            ),
        )

        self.assertIn("<b>Главные темы дня</b>\neSIM, переводы и налоговые уведомления.", formatted)

    def test_format_digest_summary_for_telegram_accepts_short_section_prefixes(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главные темы дня: тема.",
                    "Незакрытые вопросы",
                    "- Вопрос 1",
                    "Связки вопрос-ответ",
                    "- Связка 1",
                ]
            ),
        )

        self.assertIn("<b>Незакрытые вопросы/продолжения</b>\n- Вопрос 1", formatted)
        self.assertIn("<b>Связки вопрос-ответ/развитие темы</b>\n- Связка 1", formatted)

    def test_format_digest_summary_for_telegram_accepts_case_insensitive_section_headings(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "главные темы: тема.",
                    "наиболее популярное",
                    "<https://t.me/refugecard/1> - Пункт 1",
                    "незакрытые вопросы",
                    "- Вопрос 1",
                    "связки вопрос-ответ",
                    "- Связка 1",
                ]
            ),
        )

        self.assertIn("<b>Главные темы дня</b>\nтема.", formatted)
        self.assertIn("<b>Наиболее популярное</b>\nhttps://t.me/refugecard/1 - Пункт 1", formatted)
        self.assertIn("<b>Незакрытые вопросы/продолжения</b>\n- Вопрос 1", formatted)
        self.assertIn("<b>Связки вопрос-ответ/развитие темы</b>\n- Связка 1", formatted)

    def test_format_digest_summary_for_telegram_accepts_inline_section_bodies_with_separators(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главные темы - eSIM и налоги.",
                    "Незакрытые вопросы: нужен свежий кейс по банкам.",
                    "Связки вопрос-ответ — обсуждение перешло к картам и переводам.",
                ]
            ),
        )

        self.assertIn("<b>Главные темы дня</b>\neSIM и налоги.", formatted)
        self.assertIn("<b>Незакрытые вопросы/продолжения</b>\nнужен свежий кейс по банкам.", formatted)
        self.assertIn("<b>Связки вопрос-ответ/развитие темы</b>\nобсуждение перешло к картам и переводам.", formatted)

    def test_format_digest_summary_keeps_topic_links_inline_and_markdown_heading_popular_dense(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join([
                "Главные темы дня: рейсы и документы",
                "1. Рейсы: частоту снизили до одного в неделю.",
                "",
                "https://t.me/ranarod/30911",
                "2. Документы: исключение действует до 31 декабря. https://t.me/ranarod/30921",
                "**Наиболее популярное**",
                "https://t.me/ranarod/30914 - Дипломаты: высланы 10 сотрудников",
                "https://t.me/ranarod/30923 - Туристы застряли на маршруте",
            ])
        )

        self.assertIn("частоту снизили до одного в неделю. https://t.me/ranarod/30911", formatted)
        self.assertIn("до 31 декабря. https://t.me/ranarod/30921", formatted)
        self.assertIn(
            "<b>Наиболее популярное</b>\n"
            "https://t.me/ranarod/30914 - Дипломаты: высланы 10 сотрудников\n"
            "https://t.me/ranarod/30923 - Туристы застряли на маршруте", formatted,
        )
        self.assertNotIn("**", formatted)
        self.assertNotIn("<b>https", formatted)
        self.assertNotIn("https:\n", formatted)

    def test_format_digest_summary_does_not_treat_inline_url_as_topic_separator(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "Главные темы дня: рейсы\n"
            "1. Частоту рейсов снизили. https://t.me/ranarod/30911"
        )
        self.assertIn("1. Частоту рейсов снизили. https://t.me/ranarod/30911", formatted)
        self.assertNotIn("<b>Частоту", formatted)
        self.assertNotIn("<b>https", formatted)

    def test_format_digest_summary_normalizes_markdown_topics_links_and_hash_heading(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "Главные темы дня: авиасообщение\n"
            "1. **Рейсы в ОАЭ**: билеты от 23 500 рублей. "
            "[Обсуждение](https://t.me/ranarod/30913) [Utair](https://t.me/ranarod/30920)\n"
            "2. __Страховка__: обязательна с 1 октября.\n"
            "[Обсуждение](https://t.me/ranarod/30922)\n"
            "### Наиболее популярное\n\n"
            "https://t.me/ranarod/30925 - Отмена рейсов\n\n"
            "https://t.me/ranarod/30919 - Изменения на границе"
        )
        self.assertIn(
            "1. <b>Рейсы в ОАЭ:</b>\nбилеты от 23 500 рублей. "
            "https://t.me/ranarod/30913 https://t.me/ranarod/30920", formatted,
        )
        self.assertIn(
            "2. <b>Страховка:</b>\nобязательна с 1 октября. https://t.me/ranarod/30922", formatted,
        )
        self.assertIn(
            "<b>Наиболее популярное</b>\n"
            "https://t.me/ranarod/30925 - Отмена рейсов\n"
            "https://t.me/ranarod/30919 - Изменения на границе", formatted,
        )
        for marker in ("**", "__", "###", "[Обсуждение]", "[Utair]", "https:\n"):
            self.assertNotIn(marker, formatted)

    def test_format_digest_summary_preserves_abbreviations_in_colon_headings(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "Главные темы дня: записи и консультации\n"
            "1. г. Москва: запись открыта. https://t.me/example/1\n"
            "2. Dr. Smith: консультация доступна.\n"
            "3. Запись закрыта. Новых дат нет."
        )
        self.assertIn(
            "1. <b>г. Москва:</b>\nзапись открыта. https://t.me/example/1", formatted,
        )
        self.assertIn(
            "2. <b>Dr. Smith:</b>\nконсультация доступна.", formatted,
        )
        self.assertIn("3. Запись закрыта. Новых дат нет.", formatted)
        self.assertNotIn("<b>Запись закрыта", formatted)
        self.assertNotIn("<b>https", formatted)

    def test_format_digest_summary_for_telegram_bolds_numbered_main_topics_leads(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главные темы дня: переводы, сбои балансов и адрес во Freedom.",
                    "1. Обсуждали, как вывести рубли из Альфы РБ на карту Мир в РФ: участники писали про комиссии и варианты перевода.",
                    "2. Много сообщений было про БЦК, Freedom и Статус: обсуждали лимиты, минусы и странные списания.",
                ]
            ),
        )

        self.assertIn(
            "1. <b>Обсуждали, как вывести рубли из Альфы РБ на карту Мир в РФ:</b>\nучастники писали про комиссии и варианты перевода.",
            formatted,
        )
        self.assertIn(
            "2. <b>Много сообщений было про БЦК, Freedom и Статус:</b>\nобсуждали лимиты, минусы и странные списания.",
            formatted,
        )

    def test_format_digest_summary_for_telegram_bolds_bulleted_main_topics_leads(self) -> None:
        formatted = digest_rendering.format_digest_summary_for_telegram(
            "\n".join(
                [
                    "Главные темы дня",
                    "переводы из Альфы и Сбербанка, сбои и минусы в Freedom/БЦК, настройка Статуса и вопросы по регистрации во Freedom",
                    "- Переводы из Альфы РБ и на МИР: участники быстро нашли рабочий вариант перевода рублей на карту МИР.",
                    "- Freedom и адрес регистрации: обсуждали, какой адрес безопаснее указывать при регистрации.",
                    "Наиболее популярное",
                    "<https://t.me/refugecard/1> - Пункт 1",
                ]
            ),
        )

        self.assertIn(
            "- <b>Переводы из Альфы РБ и на МИР:</b>\nучастники быстро нашли рабочий вариант перевода рублей на карту МИР.",
            formatted,
        )
        self.assertIn(
            "- <b>Freedom и адрес регистрации:</b>\nобсуждали, какой адрес безопаснее указывать при регистрации.",
            formatted,
        )

    def test_build_channel_digest_message_keeps_header_compact(self) -> None:
        message = digest_rendering.build_channel_digest_message(
            "Channel A",
            since="2026-03-22",
            until="2026-03-22",
            message_count=3,
            summary="Главные темы дня: тема.\n- Пункт 1\n- Пункт 2",
        )

        self.assertTrue(
            message.startswith(
                "<b>Channel A</b>\n\n"
                "Период UTC: 2026-03-22 .. 2026-03-22\n"
                "Сообщений в анализе: 3\n\n"
                "<b>Главные темы дня</b>\n"
                "тема."
            )
        )

    def test_build_batch_digest_prompt_uses_template(self) -> None:
        prompt = digest_pipeline.build_batch_digest_prompt(
            "Shared {channel_name} {since} {until}",
            "Digest {channel_name} {since} {until} {batch_index} {message_count} {previous_batch_summary}\n{message_block}",
            "vc.ru",
            "2026-03-17",
            "2026-03-17",
            2,
            1,
            "id=1\nsender=Alice (@alice)\ntext=hello",
            "prev summary",
            cache_breakpoint_marker="<cache-boundary>",
        )

        self.assertTrue(prompt.startswith("Shared vc.ru 2026-03-17 2026-03-17"))
        self.assertIn("Digest vc.ru 2026-03-17 2026-03-17 2 1 prev summary", prompt)
        self.assertIn("sender=Alice (@alice)", prompt)

    def test_build_single_digest_prompt_uses_template(self) -> None:
        prompt = digest_pipeline.build_single_digest_prompt(
            "Shared {channel_name} {since} {until}",
            "Single {channel_name} {since} {until} {message_count}\n{message_block}",
            "vc.ru",
            "2026-03-17",
            "2026-03-17",
            2,
            "id=1\nsender=Alice (@alice)\ntext=hello",
            cache_breakpoint_marker="<cache-boundary>",
        )

        self.assertTrue(prompt.startswith("Shared vc.ru 2026-03-17 2026-03-17"))
        self.assertIn("Single vc.ru 2026-03-17 2026-03-17 2", prompt)
        self.assertIn("sender=Alice (@alice)", prompt)

    def test_build_prompt_cache_info_uses_stable_prefix_and_cross_channel_key(self) -> None:
        info = digest_pipeline.build_prompt_cache_info(
            stage="batch",
            model="gpt-5.4-mini",
            display_channel="vc.ru",
            since="2026-03-17",
            until="2026-03-17",
            system_instructions="system",
            shared_prompt_prefix="Shared stable instructions",
            cache_breakpoint_marker="<cache-boundary>",
            stage_template="Batch={channel_name}; {message_block}",
            prompt="Shared stable instructions\n\nBatch=vc.ru; body",
        )
        other_info = digest_pipeline.build_prompt_cache_info(
            stage="batch",
            model="gpt-5.4-mini",
            display_channel="another channel",
            since="2026-03-18",
            until="2026-03-18",
            system_instructions="system",
            shared_prompt_prefix="Shared stable instructions",
            cache_breakpoint_marker="<cache-boundary>",
            stage_template="Batch={channel_name}; {message_block}",
            prompt="Shared stable instructions\n\nBatch=another channel; body",
        )

        self.assertTrue(info.cache_key.startswith("digest:"))
        self.assertLessEqual(len(info.cache_key), 64)
        self.assertEqual(
            info.cache_key,
            digest_pipeline.build_prompt_cache_key(
                model="gpt-5.4-mini",
                stage="batch",
                system_instructions="system",
                shared_prompt_prefix="Shared stable instructions",
                stage_template="Batch={channel_name}; {message_block}",
            ),
        )
        self.assertEqual(info.cache_key, other_info.cache_key)
        self.assertEqual(info.cache_retention, "api_default")
        self.assertEqual(info.system_chars, len("system"))
        self.assertEqual(info.prompt_chars, len("Shared stable instructions\n\nBatch=vc.ru; body"))
        self.assertEqual(info.shared_prefix_chars, len("Shared stable instructions"))
        self.assertTrue(info.shared_prefix_hash)
        self.assertTrue(info.prompt_version_hash)

    def test_build_prompt_cache_key_splits_by_stage(self) -> None:
        batch_key = digest_pipeline.build_prompt_cache_key(
            model="gpt-5.4-mini",
            stage="batch",
            system_instructions="system",
            shared_prompt_prefix="Shared stable instructions",
            stage_template="Batch template",
        )
        final_key = digest_pipeline.build_prompt_cache_key(
            model="gpt-5.4-mini",
            stage="final",
            system_instructions="system",
            shared_prompt_prefix="Shared stable instructions",
            stage_template="Final template",
        )

        self.assertNotEqual(batch_key, final_key)

    def test_allocate_sync_limits_splits_total_across_channels(self) -> None:
        plans = telegram_digest.allocate_sync_limits(["@a", "@b", "@c"], 10)
        self.assertEqual([plan.limit for plan in plans], [4, 3, 3])

    def test_iter_message_batches_uses_overlap(self) -> None:
        messages = [{"message_id": idx} for idx in range(1, 8)]
        batches = list(digest_pipeline.iter_message_batches(messages, 3))
        self.assertEqual([[item["message_id"] for item in batch] for batch in batches], [[1, 2, 3], [3, 4, 5], [5, 6, 7]])

    def test_iter_rendered_message_batches_does_not_drop_messages_when_char_limit_hits(self) -> None:
        messages = [
            {
                "channel_id": 123,
                "title": "vc.ru",
                "username": "vcnews",
                "message_id": idx,
                "date_utc": f"2026-03-17T09:0{idx}:00+00:00",
                "sender_username": "alice",
                "sender_display_name": "Alice",
                "forwards": 0,
                "replies": 0,
                "text": "x" * 260,
                "ocr_text": None,
            }
            for idx in range(1, 5)
        ]

        batches = list(
            digest_pipeline.iter_rendered_message_batches(
                messages,
                batch_size=4,
                max_chars=900,
                message_text_max_chars=260,
                message_ocr_max_chars=0,
            )
        )

        self.assertEqual(
            [[item["message_id"] for item in batch] for batch, _rendered in batches],
            [[1, 2], [2, 3], [3, 4]],
        )
        self.assertEqual(
            {item["message_id"] for batch, _rendered in batches for item in batch},
            {1, 2, 3, 4},
        )

    def test_build_parser_accepts_run_overrides(self) -> None:
        parser = telegram_digest.build_parser()

        args = parser.parse_args(["run", "--channel", "@vcnews", "--since", "2026-03-15", "--until", "2026-03-16", "--auth-mode", "bot"])

        self.assertEqual(args.channel, "@vcnews")
        self.assertEqual(args.since, "2026-03-15")
        self.assertEqual(args.until, "2026-03-16")
        self.assertEqual(args.auth_mode, "bot")

    def test_resolve_digest_limits_uses_profile_specific_defaults(self) -> None:
        config = {
            "digest_ai": {
                "messages_per_ai_pass": "111",
                "message_text_max_chars": "121",
                "message_ocr_max_chars": "221",
                "message_block_max_chars": "100000",
            },
            "digest_limits": {
                "day": {
                    "sync_limit": "6100",
                },
                "week": {
                    "sync_limit": "43000",
                },
                "month": {
                    "sync_limit": "181000",
                },
            }
        }

        day = digest_settings.resolve_digest_limits(config, "2026-03-17", "2026-03-17")
        week = digest_settings.resolve_digest_limits(config, "2026-03-11", "2026-03-17")
        month = digest_settings.resolve_digest_limits(config, "2026-02-17", "2026-03-17")

        self.assertEqual(
            (day.profile, day.sync_limit, day.messages_per_ai_pass, day.message_text_max_chars, day.message_ocr_max_chars, day.message_block_max_chars),
            ("day", 6100, 111, 121, 221, 100000),
        )
        self.assertEqual(
            (week.profile, week.sync_limit, week.messages_per_ai_pass, week.message_text_max_chars, week.message_ocr_max_chars, week.message_block_max_chars),
            ("week", 43000, 111, 121, 221, 100000),
        )
        self.assertEqual(
            (month.profile, month.sync_limit, month.messages_per_ai_pass, month.message_text_max_chars, month.message_ocr_max_chars, month.message_block_max_chars),
            ("month", 181000, 111, 121, 221, 100000),
        )

    def test_summarize_channel_batches_handles_single_pass_results(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        telegram_digest.history_client.init_db(conn)
        messages = [
            {
                "channel_id": 123,
                "title": "vc.ru",
                "username": "vcnews",
                "message_id": 1,
                "date_utc": "2026-03-17T09:00:00+00:00",
                "sender_username": "alice",
                "sender_display_name": "Alice",
                "forwards": 2,
                "replies": 3,
                "text": "first",
                "ocr_text": None,
            },
            {
                "channel_id": 123,
                "title": "vc.ru",
                "username": "vcnews",
                "message_id": 2,
                "date_utc": "2026-03-17T10:00:00+00:00",
                "sender_username": "bob",
                "sender_display_name": "Bob",
                "forwards": 1,
                "replies": 0,
                "text": "second",
                "ocr_text": None,
            },
        ]
        config = digest_settings.DigestConfig(
            time="08:00",
            since="yesterday",
            until="yesterday",
            model="gpt-5.4-mini",
            sync_mode="update",
            run_total_timeout_seconds=1800,
            termination_grace_seconds=10,
            sync_total_timeout_seconds=1800,
            messages_per_ai_pass=10,
            message_text_max_chars=450,
            message_ocr_max_chars=300,
            message_block_max_chars=50000,
            min_messages_for_ai=1,
            separator_text="",
            mark_read=False,
            use_ocr=True,
            system_instructions="system",
            shared_prompt_prefix="Shared {channel_name} {since} {until}",
            cache_breakpoint_marker="<cache-boundary>",
            single_prompt_template="Single {channel_name} {message_count}\n{message_block}",
            batch_prompt_template="Digest {channel_name} {message_count}\n{message_block}",
            final_prompt_template="Final {channel_name}\n{batch_summary_block}",
            openai_api_key="k",
            openai_reasoning_effort="none",
            openai_reasoning_summary="auto",
        )
        original_run_openai_digest = digest_pipeline.run_openai_digest
        calls: list[str] = []
        with recording_digest(conn):
            try:
                def fake_run_openai_digest(api_key, model, system_instructions, prompt, *, prompt_cache_key, **kwargs):
                    calls.append(prompt)
                    if len(calls) == 2:
                        return digest_pipeline.OpenAIResult(
                            response_id="resp_2",
                            text="",
                            usage=OpenAIUsage(
                                input_tokens=100,
                                cached_input_tokens=0,
                                cache_write_tokens=0,
                                output_tokens=1500,
                                total_tokens=1600,
                                latency_ms=50,
                                response_status="incomplete",
                                incomplete_reason="max_output_tokens",
                                output_chars=0,
                            ),
                        )
                    return digest_pipeline.OpenAIResult(
                        response_id="resp_1",
                        text="Main topics of the day: one direct digest.",
                        usage=OpenAIUsage(
                            input_tokens=100,
                            cached_input_tokens=0,
                            cache_write_tokens=0,
                            output_tokens=20,
                            total_tokens=120,
                            latency_ms=50,
                        ),
                    )

                digest_pipeline.run_openai_digest = fake_run_openai_digest
                count, summary, char_limit_reached, output_token_limit_reached = digest_pipeline.summarize_channel_batches(
                    conn,
                    api_key="k",
                    config=config,
                    channel="@vcnews",
                    channel_name="vc.ru",
                    since="2026-03-17",
                    until="2026-03-17",
                    total_message_count=2,
                    messages=iter(messages),
                )
                capped_count, capped_summary, capped_char_limit_reached, capped_output_token_limit_reached = digest_pipeline.summarize_channel_batches(
                    conn,
                    api_key="k",
                    config=config,
                    channel="@vcnews",
                    channel_name="vc.ru",
                    since="2026-03-17",
                    until="2026-03-17",
                    total_message_count=2,
                    messages=iter(messages),
                )
            finally:
                digest_pipeline.run_openai_digest = original_run_openai_digest

        self.assertEqual(count, 2)
        self.assertEqual(summary, "Main topics of the day: one direct digest.")
        self.assertFalse(char_limit_reached)
        self.assertFalse(output_token_limit_reached)
        self.assertEqual(capped_count, 2)
        self.assertEqual(capped_summary, digest_pipeline.OUTPUT_TOKEN_LIMIT_EMPTY_RESPONSE_TEXT)
        self.assertFalse(capped_char_limit_reached)
        self.assertTrue(capped_output_token_limit_reached)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("Final vc.ru", calls[0])

    def test_summarize_channel_batches_reports_char_limit_hit(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        telegram_digest.history_client.init_db(conn)
        messages = [
            {
                "channel_id": 123,
                "title": "vc.ru",
                "username": "vcnews",
                "message_id": 1,
                "date_utc": "2026-03-17T09:00:00+00:00",
                "sender_username": "alice",
                "sender_display_name": "Alice",
                "forwards": 0,
                "replies": 0,
                "text": "x" * 260,
                "ocr_text": None,
            },
            {
                "channel_id": 123,
                "title": "vc.ru",
                "username": "vcnews",
                "message_id": 2,
                "date_utc": "2026-03-17T10:00:00+00:00",
                "sender_username": "bob",
                "sender_display_name": "Bob",
                "forwards": 0,
                "replies": 0,
                "text": "y" * 260,
                "ocr_text": None,
            },
        ]
        config = digest_settings.DigestConfig(
            time="08:00",
            since="yesterday",
            until="yesterday",
            model="gpt-5.4-mini",
            sync_mode="update",
            run_total_timeout_seconds=1800,
            termination_grace_seconds=10,
            sync_total_timeout_seconds=1800,
            messages_per_ai_pass=10,
            message_text_max_chars=260,
            message_ocr_max_chars=0,
            message_block_max_chars=520,
            min_messages_for_ai=1,
            separator_text="",
            mark_read=False,
            use_ocr=False,
            system_instructions="system",
            shared_prompt_prefix="Shared {channel_name} {since} {until}",
            cache_breakpoint_marker="<cache-boundary>",
            single_prompt_template="Single {channel_name} {message_count}\n{message_block}",
            batch_prompt_template="Digest {channel_name} {message_count}\n{message_block}",
            final_prompt_template="Final {channel_name}\n{batch_summary_block}",
            openai_api_key="k",
            openai_reasoning_effort="none",
            openai_reasoning_summary="auto",
        )
        original_run_openai_digest = digest_pipeline.run_openai_digest
        with recording_digest(conn):
            try:
                digest_pipeline.run_openai_digest = lambda *args, **kwargs: digest_pipeline.OpenAIResult(
                    response_id="resp_1",
                    text="Главные темы дня: тема.",
                    usage=OpenAIUsage(
                        input_tokens=100,
                        cached_input_tokens=0,
                        cache_write_tokens=0,
                        output_tokens=20,
                        total_tokens=120,
                        latency_ms=50,
                    ),
                )
                count, summary, char_limit_reached, output_token_limit_reached = digest_pipeline.summarize_channel_batches(
                    conn,
                    api_key="k",
                    config=config,
                    channel="@vcnews",
                    channel_name="vc.ru",
                    since="2026-03-17",
                    until="2026-03-17",
                    total_message_count=2,
                    messages=iter(messages),
                )
            finally:
                digest_pipeline.run_openai_digest = original_run_openai_digest

        self.assertEqual(count, 2)
        self.assertEqual(summary, "Главные темы дня: тема.")
        self.assertTrue(char_limit_reached)
        self.assertFalse(output_token_limit_reached)
        conn.close()

    def test_cmd_run_sends_per_channel_messages_and_final_error_only_when_needed(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        prompt_file = self.write_prompt_bundle(Path(temp_dir.name))
        original_resolve_runtime = telegram_digest.history_client.resolve_runtime
        original_load_runtime_config = telegram_digest.history_client.load_runtime_config
        original_connect_db = telegram_digest.history_client.connect_db
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_require_openai_api_key = digest_settings.require_openai_api_key
        original_run_sync = telegram_digest.run_sync
        original_iter_channel_messages = telegram_digest.iter_channel_messages
        original_count_channel_messages = telegram_digest.count_channel_messages
        original_render_message_block = digest_pipeline.render_message_block
        original_summarize_channel_batches = digest_pipeline.summarize_channel_batches
        original_require_token = telegram_digest.bridge.require_token
        original_send_text_chunks = telegram_digest.bridge.send_text_chunks
        original_project_root = telegram_digest.PROJECT_ROOT
        original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
        original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
        try:
            telegram_digest.PROJECT_ROOT = Path(temp_dir.name)
            telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"
            telegram_digest.history_client.resolve_runtime = lambda: type("Runtime", (), {"default_auth_mode": "user"})()
            telegram_digest.history_client.load_runtime_config = lambda: {
                "telegram": {"default_chat_id": "1"},
                "processing": {"model": "test-model"},
                "digest_prompts": {"file": str(prompt_file)},
                "digest_ai": {
                    "reasoning_effort": "none",
                    "reasoning_summary": "auto",
                    "messages_per_ai_pass": "111",
                    "message_text_max_chars": "450",
                    "message_ocr_max_chars": "300",
                    "message_block_max_chars": "100000",
                },
                "digest_limits": {
                    "day": {
                        "sync_limit": "6100",
                    },
                },
            }
            telegram_digest.history_client.connect_db = lambda runtime: sqlite3.connect(":memory:")
            original_init_db = telegram_digest.history_client.init_db
            telegram_digest.history_client.init_db = digest_pipeline.history_store.init_db
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a", "@b"]
            digest_settings.require_openai_api_key = lambda config: "k"

            async def fake_run_sync(runtime, **kwargs):
                return [{"channel": "@a", "sync_limit_reached": True}, {"channel": "@b"}]

            telegram_digest.run_sync = fake_run_sync
            telegram_digest.iter_channel_messages = lambda conn, channel, since, until, max_messages=None: iter(
                [{"title": channel, "username": channel.lstrip("@"), "message_id": 1, "date_utc": since, "sender_username": "u", "sender_display_name": "User", "forwards": 0, "replies": 0, "text": "x", "ocr_text": None}]
            )
            telegram_digest.count_channel_messages = lambda conn, channel, since, until: 1

            def fake_render_message_block(messages, **kwargs):
                max_chars = kwargs.get("max_chars")
                return digest_pipeline.ChannelDigestInput(
                    channel_name="Channel A" if max_chars == 1000 else "unused",
                    message_count=1,
                    message_block="block",
                    hit_char_limit=False,
                )

            digest_pipeline.render_message_block = fake_render_message_block

            def fake_summarize_channel_batches(conn, **kwargs):
                if kwargs["channel"] == "@b":
                    raise digest_pipeline.OpenAIDigestRequestError(
                        "OpenAI API request failed (HTTP 403, code=content_policy_violation, request_id=req_403).",
                        status_code=403,
                        error_type="permission_error",
                        error_code="content_policy_violation",
                        request_id="req_403",
                    )
                return (1, "summary ok", False, True)

            digest_pipeline.summarize_channel_batches = fake_summarize_channel_batches
            telegram_digest.bridge.require_token = lambda: "token"
            sent: list[str] = []
            telegram_digest.bridge.send_text_chunks = lambda token, chat_id, message, chunk_size=None, parse_mode=None: sent.append(message)

            args = type("Args", (), {"channel": None, "since": None, "until": None, "auth_mode": None})()
            exit_code = telegram_digest.cmd_run(args)
        finally:
            telegram_digest.history_client.resolve_runtime = original_resolve_runtime
            telegram_digest.history_client.load_runtime_config = original_load_runtime_config
            telegram_digest.history_client.connect_db = original_connect_db
            telegram_digest.history_client.init_db = original_init_db
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            digest_settings.require_openai_api_key = original_require_openai_api_key
            telegram_digest.run_sync = original_run_sync
            telegram_digest.iter_channel_messages = original_iter_channel_messages
            telegram_digest.count_channel_messages = original_count_channel_messages
            digest_pipeline.render_message_block = original_render_message_block
            digest_pipeline.summarize_channel_batches = original_summarize_channel_batches
            telegram_digest.bridge.require_token = original_require_token
            telegram_digest.bridge.send_text_chunks = original_send_text_chunks
            telegram_digest.PROJECT_ROOT = original_project_root
            telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log
            temp_dir.cleanup()

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(sent), 2)
        self.assertIn("@a", sent[0])
        self.assertIn("summary ok", sent[0])
        self.assertIn("ответ ИИ достиг лимита выходных токенов (1200)", sent[0])
        self.assertIn("достигнут sync_limit", sent[0])
        self.assertIn("Digest completed with errors", sent[1])
        self.assertIn("@b: analysis failed", sent[1])
        self.assertIn("analysis failed: HTTP 403 (permission_error)", sent[1])

    def test_format_digest_channel_reference_keeps_copyable_selector(self) -> None:
        self.assertEqual(
            digest_rendering.format_digest_channel_reference(
                "@arraigo_spain",
                "Оседлость в Испании",
            ),
            "Оседлость в Испании (@arraigo_spain)",
        )
        self.assertEqual(
            digest_rendering.format_digest_channel_reference("-1001449711572", "-1001449711572"),
            "-1001449711572",
        )

    def test_cmd_run_continues_after_channel_delivery_failure_and_marks_partial(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        prompt_file = self.write_prompt_bundle(Path(temp_dir.name))
        original_resolve_runtime = telegram_digest.history_client.resolve_runtime
        original_load_runtime_config = telegram_digest.history_client.load_runtime_config
        original_connect_db = telegram_digest.history_client.connect_db
        original_init_db = telegram_digest.history_client.init_db
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_require_openai_api_key = digest_settings.require_openai_api_key
        original_run_sync = telegram_digest.run_sync
        original_iter_channel_messages = telegram_digest.iter_channel_messages
        original_count_channel_messages = telegram_digest.count_channel_messages
        original_summarize_channel_batches = digest_pipeline.summarize_channel_batches
        original_require_token = telegram_digest.bridge.require_token
        original_send_text_chunks = telegram_digest.bridge.send_text_chunks
        original_project_root = telegram_digest.PROJECT_ROOT
        original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
        original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
        original_write_digest_last_attempt = telegram_digest.write_digest_last_attempt
        attempts: list[dict[str, object]] = []
        try:
            telegram_digest.PROJECT_ROOT = Path(temp_dir.name)
            telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"

            def recording_write_digest_last_attempt(payload: dict[str, object]) -> None:
                attempts.append(dict(payload))
                original_write_digest_last_attempt(payload)

            telegram_digest.write_digest_last_attempt = recording_write_digest_last_attempt
            telegram_digest.history_client.resolve_runtime = lambda: type("Runtime", (), {"default_auth_mode": "user"})()
            telegram_digest.history_client.load_runtime_config = lambda: {
                "telegram": {"default_chat_id": "1"},
                "processing": {"model": "test-model"},
                "digest_prompts": {"file": str(prompt_file)},
                "digest_ai": {
                    "reasoning_effort": "none",
                    "reasoning_summary": "auto",
                    "messages_per_ai_pass": "111",
                    "message_text_max_chars": "450",
                    "message_ocr_max_chars": "300",
                    "message_block_max_chars": "100000",
                },
                "digest_limits": {
                    "day": {
                        "sync_limit": "6100",
                    },
                },
            }
            telegram_digest.history_client.connect_db = lambda runtime: sqlite3.connect(":memory:")
            telegram_digest.history_client.init_db = digest_pipeline.history_store.init_db
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a", "@b", "@c"]
            digest_settings.require_openai_api_key = lambda config: "k"

            async def fake_run_sync(runtime, **kwargs):
                return [{"channel": "@a"}, {"channel": "@b"}, {"channel": "@c"}]

            telegram_digest.run_sync = fake_run_sync
            telegram_digest.iter_channel_messages = lambda conn, channel, since, until, max_messages=None: iter(
                [
                    {
                        "title": channel,
                        "username": channel.lstrip("@"),
                        "message_id": 1,
                        "date_utc": since,
                        "sender_username": "u",
                        "sender_display_name": "User",
                        "forwards": 0,
                        "replies": 0,
                        "text": "x",
                        "ocr_text": None,
                    }
                ]
            )
            telegram_digest.count_channel_messages = lambda conn, channel, since, until: 1
            digest_pipeline.summarize_channel_batches = lambda conn, **kwargs: (
                1,
                f"summary {kwargs['channel']}",
                False,
                False,
            )
            telegram_digest.bridge.require_token = lambda: "token"
            sent: list[str] = []

            def fake_send_text_chunks(token, chat_id, message, chunk_size=None, parse_mode=None):
                if "Digest completed with errors" in message:
                    raise RuntimeError("Telegram API request failed while calling sendMessage: summary reset.")
                if "@b" in message:
                    raise RuntimeError("Telegram API request failed while calling sendMessage: telegram reset.")
                sent.append(message)

            telegram_digest.bridge.send_text_chunks = fake_send_text_chunks

            args = type("Args", (), {"channel": None, "since": None, "until": None, "auth_mode": None})()
            exit_code = telegram_digest.cmd_run(args)
            payload = json.loads(telegram_digest.DIGEST_LAST_ATTEMPT_LOG.read_text(encoding="utf-8"))
        finally:
            telegram_digest.history_client.resolve_runtime = original_resolve_runtime
            telegram_digest.history_client.load_runtime_config = original_load_runtime_config
            telegram_digest.history_client.connect_db = original_connect_db
            telegram_digest.history_client.init_db = original_init_db
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            digest_settings.require_openai_api_key = original_require_openai_api_key
            telegram_digest.run_sync = original_run_sync
            telegram_digest.iter_channel_messages = original_iter_channel_messages
            telegram_digest.count_channel_messages = original_count_channel_messages
            digest_pipeline.summarize_channel_batches = original_summarize_channel_batches
            telegram_digest.bridge.require_token = original_require_token
            telegram_digest.bridge.send_text_chunks = original_send_text_chunks
            telegram_digest.PROJECT_ROOT = original_project_root
            telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log
            telegram_digest.write_digest_last_attempt = original_write_digest_last_attempt
            temp_dir.cleanup()

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(sent), 2)
        self.assertIn("@a", sent[0])
        self.assertIn("@c", sent[1])
        self.assertEqual(payload["status"], "partial")
        self.assertEqual(payload["phase"], "completed")
        self.assertEqual(payload["sent_channel_messages"], 2)
        self.assertTrue(any(item.get("phase") == "sending_channel" and item.get("current_channel") == "@b" for item in attempts))
        self.assertTrue(
            any(
                "@b: delivery failed: Telegram API request failed while calling sendMessage: telegram reset." in item
                for item in payload["errors"]
            )
        )
        self.assertTrue(
            any(
                "Digest error summary delivery failed: Telegram API request failed while calling sendMessage: summary reset."
                in item
                for item in payload["errors"]
            )
        )

    def test_cmd_run_fails_on_permanent_channel_delivery_error(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        prompt_file = self.write_prompt_bundle(Path(temp_dir.name))
        original_resolve_runtime = telegram_digest.history_client.resolve_runtime
        original_load_runtime_config = telegram_digest.history_client.load_runtime_config
        original_connect_db = telegram_digest.history_client.connect_db
        original_init_db = telegram_digest.history_client.init_db
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_run_sync = telegram_digest.run_sync
        original_iter_channel_messages = telegram_digest.iter_channel_messages
        original_count_channel_messages = telegram_digest.count_channel_messages
        original_require_token = telegram_digest.bridge.require_token
        original_send_text_chunks = telegram_digest.bridge.send_text_chunks
        original_project_root = telegram_digest.PROJECT_ROOT
        original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
        original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
        raised_error: str | None = None
        try:
            telegram_digest.PROJECT_ROOT = Path(temp_dir.name)
            telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"
            telegram_digest.history_client.resolve_runtime = lambda: type("Runtime", (), {"default_auth_mode": "user"})()
            telegram_digest.history_client.load_runtime_config = lambda: {
                "telegram": {"default_chat_id": "1"},
                "processing": {"model": "test-model"},
                "digest_prompts": {"file": str(prompt_file)},
                "digest_ai": {
                    "reasoning_effort": "none",
                    "reasoning_summary": "auto",
                    "messages_per_ai_pass": "111",
                    "message_text_max_chars": "450",
                    "message_ocr_max_chars": "300",
                    "message_block_max_chars": "100000",
                },
                "digest_limits": {"day": {"sync_limit": "6100"}},
            }
            telegram_digest.history_client.connect_db = lambda runtime: sqlite3.connect(":memory:")
            telegram_digest.history_client.init_db = digest_pipeline.history_store.init_db
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a"]

            async def fake_run_sync(runtime, **kwargs):
                return [{"channel": "@a"}]

            telegram_digest.run_sync = fake_run_sync
            telegram_digest.iter_channel_messages = lambda conn, channel, since, until, max_messages=None: iter(
                [{"title": "@a", "username": "a"}]
            )
            telegram_digest.count_channel_messages = lambda conn, channel, since, until: 0
            telegram_digest.bridge.require_token = lambda: "token"

            def fake_send_text_chunks(token, chat_id, message, chunk_size=None, parse_mode=None):
                raise SystemExit("Telegram API HTTP 400 while calling sendMessage.")

            telegram_digest.bridge.send_text_chunks = fake_send_text_chunks

            args = type("Args", (), {"channel": None, "since": None, "until": None, "auth_mode": None})()
            try:
                telegram_digest.cmd_run(args)
            except SystemExit as exc:
                raised_error = str(exc)
            payload = json.loads(telegram_digest.DIGEST_LAST_ATTEMPT_LOG.read_text(encoding="utf-8"))
        finally:
            telegram_digest.history_client.resolve_runtime = original_resolve_runtime
            telegram_digest.history_client.load_runtime_config = original_load_runtime_config
            telegram_digest.history_client.connect_db = original_connect_db
            telegram_digest.history_client.init_db = original_init_db
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            telegram_digest.run_sync = original_run_sync
            telegram_digest.iter_channel_messages = original_iter_channel_messages
            telegram_digest.count_channel_messages = original_count_channel_messages
            telegram_digest.bridge.require_token = original_require_token
            telegram_digest.bridge.send_text_chunks = original_send_text_chunks
            telegram_digest.PROJECT_ROOT = original_project_root
            telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log
            temp_dir.cleanup()

        self.assertEqual(raised_error, "Telegram API HTTP 400 while calling sendMessage.")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["error"], "Telegram API HTTP 400 while calling sendMessage.")
        self.assertEqual(payload["sent_channel_messages"], 0)

    def test_cmd_run_skips_ai_when_channel_has_too_few_messages(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        prompt_file = self.write_prompt_bundle(Path(temp_dir.name))
        original_resolve_runtime = telegram_digest.history_client.resolve_runtime
        original_load_runtime_config = telegram_digest.history_client.load_runtime_config
        original_connect_db = telegram_digest.history_client.connect_db
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_require_openai_api_key = digest_settings.require_openai_api_key
        original_run_sync = telegram_digest.run_sync
        original_iter_channel_messages = telegram_digest.iter_channel_messages
        original_count_channel_messages = telegram_digest.count_channel_messages
        original_render_message_block = digest_pipeline.render_message_block
        original_summarize_channel_batches = digest_pipeline.summarize_channel_batches
        original_require_token = telegram_digest.bridge.require_token
        original_send_text_chunks = telegram_digest.bridge.send_text_chunks
        original_project_root = telegram_digest.PROJECT_ROOT
        original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
        original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
        try:
            telegram_digest.PROJECT_ROOT = Path(temp_dir.name)
            telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"
            telegram_digest.history_client.resolve_runtime = lambda: type("Runtime", (), {"default_auth_mode": "user"})()
            telegram_digest.history_client.load_runtime_config = lambda: {
                "telegram": {"default_chat_id": "1"},
                "processing": {"model": "test-model"},
                "digest": {"min_messages_for_ai": "5"},
                "digest_prompts": {"file": str(prompt_file)},
                "digest_ai": {
                    "reasoning_effort": "none",
                    "reasoning_summary": "auto",
                    "messages_per_ai_pass": "111",
                    "message_text_max_chars": "450",
                    "message_ocr_max_chars": "300",
                    "message_block_max_chars": "100000",
                },
                "digest_limits": {
                    "day": {
                        "sync_limit": "6100",
                    },
                },
            }
            telegram_digest.history_client.connect_db = lambda runtime: sqlite3.connect(":memory:")
            original_init_db = telegram_digest.history_client.init_db
            telegram_digest.history_client.init_db = digest_pipeline.history_store.init_db
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a"]

            async def fake_run_sync(runtime, **kwargs):
                return [{"channel": "@a"}]

            telegram_digest.run_sync = fake_run_sync
            telegram_digest.iter_channel_messages = lambda conn, channel, since, until, max_messages=None: iter(
                [{"title": "Channel A", "username": "a", "message_id": 1, "date_utc": since, "sender_username": "u", "sender_display_name": "User", "forwards": 0, "replies": 0, "text": "x", "ocr_text": None}] * (1 if max_messages == 1 else 3)
            )
            telegram_digest.count_channel_messages = lambda conn, channel, since, until: 3

            def fake_render_message_block(messages, **kwargs):
                return digest_pipeline.ChannelDigestInput(
                    channel_name="Channel A",
                    message_count=1,
                    message_block="block",
                    hit_char_limit=False,
                )

            digest_pipeline.render_message_block = fake_render_message_block

            def fail_require_openai_api_key(config):
                raise AssertionError("OpenAI key should not be required when skipping AI")

            def fail_summarize_channel_batches(*args, **kwargs):
                raise AssertionError("summarize_channel_batches should not be called when below min_messages_for_ai")

            digest_settings.require_openai_api_key = fail_require_openai_api_key
            digest_pipeline.summarize_channel_batches = fail_summarize_channel_batches
            telegram_digest.bridge.require_token = lambda: "token"
            sent: list[str] = []
            telegram_digest.bridge.send_text_chunks = lambda token, chat_id, message, chunk_size=None, parse_mode=None: sent.append(message)

            args = type("Args", (), {"channel": None, "since": None, "until": None, "auth_mode": None})()
            exit_code = telegram_digest.cmd_run(args)
        finally:
            telegram_digest.history_client.resolve_runtime = original_resolve_runtime
            telegram_digest.history_client.load_runtime_config = original_load_runtime_config
            telegram_digest.history_client.connect_db = original_connect_db
            telegram_digest.history_client.init_db = original_init_db
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            digest_settings.require_openai_api_key = original_require_openai_api_key
            telegram_digest.run_sync = original_run_sync
            telegram_digest.iter_channel_messages = original_iter_channel_messages
            telegram_digest.count_channel_messages = original_count_channel_messages
            digest_pipeline.render_message_block = original_render_message_block
            digest_pipeline.summarize_channel_batches = original_summarize_channel_batches
            telegram_digest.bridge.require_token = original_require_token
            telegram_digest.bridge.send_text_chunks = original_send_text_chunks
            telegram_digest.PROJECT_ROOT = original_project_root
            telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log
            temp_dir.cleanup()

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(sent), 1)
        self.assertIn("Channel A", sent[0])
        self.assertIn("Сообщений меньше порога для AI-обработки (5)", sent[0])
        self.assertIn("Сообщений в анализе: 3", sent[0])

    def test_cmd_run_persists_digest_ttl_values_in_last_attempt_log(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        prompt_file = self.write_prompt_bundle(Path(temp_dir.name))
        original_resolve_runtime = telegram_digest.history_client.resolve_runtime
        original_load_runtime_config = telegram_digest.history_client.load_runtime_config
        original_connect_db = telegram_digest.history_client.connect_db
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_require_openai_api_key = digest_settings.require_openai_api_key
        original_run_sync = telegram_digest.run_sync
        original_iter_channel_messages = telegram_digest.iter_channel_messages
        original_count_channel_messages = telegram_digest.count_channel_messages
        original_render_message_block = digest_pipeline.render_message_block
        original_summarize_channel_batches = digest_pipeline.summarize_channel_batches
        original_require_token = telegram_digest.bridge.require_token
        original_send_text_chunks = telegram_digest.bridge.send_text_chunks
        original_project_root = telegram_digest.PROJECT_ROOT
        original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
        original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
        try:
            telegram_digest.PROJECT_ROOT = Path(temp_dir.name)
            telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"
            telegram_digest.history_client.resolve_runtime = lambda: type("Runtime", (), {"default_auth_mode": "user"})()
            telegram_digest.history_client.load_runtime_config = lambda: {
                "telegram": {"default_chat_id": "1"},
                "processing": {"model": "test-model"},
                "digest": {
                    "run_total_timeout_seconds": "77",
                    "termination_grace_seconds": "9",
                },
                "digest_prompts": {"file": str(prompt_file)},
                "digest_ai": {
                    "reasoning_effort": "none",
                    "reasoning_summary": "auto",
                    "messages_per_ai_pass": "111",
                    "message_text_max_chars": "450",
                    "message_ocr_max_chars": "300",
                    "message_block_max_chars": "100000",
                },
                "digest_limits": {
                    "day": {
                        "sync_limit": "6100",
                    },
                },
            }
            telegram_digest.history_client.connect_db = lambda runtime: sqlite3.connect(":memory:")
            original_init_db = telegram_digest.history_client.init_db
            telegram_digest.history_client.init_db = digest_pipeline.history_store.init_db
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a"]
            digest_settings.require_openai_api_key = lambda config: "k"

            async def fake_run_sync(runtime, **kwargs):
                return [{"channel": "@a"}]

            telegram_digest.run_sync = fake_run_sync
            telegram_digest.iter_channel_messages = lambda conn, channel, since, until, max_messages=None: iter(
                [{"title": "Channel A", "username": "a", "message_id": 1, "date_utc": since, "sender_username": "u", "sender_display_name": "User", "forwards": 0, "replies": 0, "text": "x", "ocr_text": None}]
            )
            telegram_digest.count_channel_messages = lambda conn, channel, since, until: 1
            digest_pipeline.render_message_block = lambda messages, **kwargs: digest_pipeline.ChannelDigestInput(
                channel_name="Channel A",
                message_count=1,
                message_block="block",
                hit_char_limit=False,
            )
            digest_pipeline.summarize_channel_batches = lambda conn, **kwargs: (1, "summary ok", False, False)
            telegram_digest.bridge.require_token = lambda: "token"
            telegram_digest.bridge.send_text_chunks = lambda token, chat_id, message, chunk_size=None, parse_mode=None: None

            args = type("Args", (), {"channel": None, "since": None, "until": None, "auth_mode": None})()
            exit_code = telegram_digest.cmd_run(args)
            payload = json.loads(telegram_digest.DIGEST_LAST_ATTEMPT_LOG.read_text(encoding="utf-8"))
        finally:
            telegram_digest.history_client.resolve_runtime = original_resolve_runtime
            telegram_digest.history_client.load_runtime_config = original_load_runtime_config
            telegram_digest.history_client.connect_db = original_connect_db
            telegram_digest.history_client.init_db = original_init_db
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            digest_settings.require_openai_api_key = original_require_openai_api_key
            telegram_digest.run_sync = original_run_sync
            telegram_digest.iter_channel_messages = original_iter_channel_messages
            telegram_digest.count_channel_messages = original_count_channel_messages
            digest_pipeline.render_message_block = original_render_message_block
            digest_pipeline.summarize_channel_batches = original_summarize_channel_batches
            telegram_digest.bridge.require_token = original_require_token
            telegram_digest.bridge.send_text_chunks = original_send_text_chunks
            telegram_digest.PROJECT_ROOT = original_project_root
            telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log
            temp_dir.cleanup()

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["status"], "sent")
        self.assertEqual(payload["phase"], "completed")
        self.assertEqual(payload["run_total_timeout_seconds"], 77)
        self.assertEqual(payload["termination_grace_seconds"], 9)

    def test_extract_response_text_reads_output_text(self) -> None:
        self.assertEqual(
            digest_pipeline.extract_response_text({"output_text": "hello"}),
            "hello",
        )

    def test_resolve_digest_config_requires_processing_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            prompt_file = self.write_prompt_bundle(Path(tmp_dir))
            with self.assertRaises(SystemExit) as context:
                digest_settings.resolve_digest_config(
                    {
                        "processing": {},
                        "digest_prompts": {"file": str(prompt_file)},
                    }
                )

        self.assertIn("Missing processing.model", str(context.exception))

    def test_connection_failure_notifies_and_preserves_safe_audit(self) -> None:
        for notification_fails in (False, True):
            with tempfile.TemporaryDirectory() as tmp_dir:
                root = Path(tmp_dir)
                prompt_file = self.write_prompt_bundle(root)
                audit_file = root / "digest.last_attempt.json"
                config = {
                    "telegram": {"default_chat_id": "123"},
                    "processing": {"model": "test-model"},
                    "digest_prompts": {"file": str(prompt_file)},
                    "digest_ai": {
                        "reasoning_effort": "none", "reasoning_summary": "auto",
                        "messages_per_ai_pass": "111", "message_text_max_chars": "450",
                        "message_ocr_max_chars": "300", "message_block_max_chars": "100000",
                    },
                    "digest_limits": {"day": {"sync_limit": "6100"}},
                }
                notifications = []

                async def fail_sync(*args, **kwargs):
                    raise telegram_digest.history_client.TelegramConnectionError(TimeoutError("secret"), 3, 3)

                def notify(token, chat_id, message):
                    notifications.append(message)
                    if notification_fails:
                        raise RuntimeError("secret notification payload")

                with patch.multiple(telegram_digest, PROJECT_ROOT=root, DIGEST_LAST_ATTEMPT_LOG=audit_file,
                                    run_sync=fail_sync, send_digest_message=notify), \
                     patch.object(telegram_digest.history_client, "connect_db", side_effect=lambda runtime: sqlite3.connect(':memory:')), \
                     patch.object(telegram_digest.history_client, "resolve_runtime", return_value=type("Runtime", (), {"default_auth_mode": "user"})()), \
                     patch.object(telegram_digest.history_client, "load_runtime_config", return_value=config), \
                     patch.object(telegram_digest.history_client, "resolve_channels_argument", return_value=["@a"]), \
                     patch.object(telegram_digest.bridge, "require_token", return_value="secret-token"):
                    args = type("Args", (), {"channel": None, "since": "2026-10-08", "until": "2026-10-08", "auth_mode": None})()
                    with self.assertRaises(SystemExit) as caught:
                        telegram_digest.cmd_run(args)
                payload = json.loads(audit_file.read_text())
                self.assertEqual(payload["status"], "failed")
                self.assertEqual(payload["phase"], "syncing")
                self.assertIn("Telegram connection timeout (attempts: 3/3)", payload["error"])
                self.assertEqual(len(notifications), 1)
                self.assertIn("обработка каналов не началась", notifications[0])
                self.assertIn("2026-10-08", notifications[0])
                self.assertNotIn("secret", str(payload) + notifications[0] + str(caught.exception))
                if notification_fails:
                    self.assertIn("Digest error notification failed: RuntimeError", payload["errors"])

    def test_empty_digest_distinguishes_complete_and_limited_history(self) -> None:
        for incomplete in (False, True):
            with self.subTest(incomplete=incomplete), tempfile.TemporaryDirectory() as tmp_dir:
                root = Path(tmp_dir)
                config = {
                    "telegram": {"default_chat_id": "123"},
                    "processing": {"model": "test-model"},
                    "digest_prompts": {"file": str(self.write_prompt_bundle(root))},
                    "digest_ai": {
                        "reasoning_effort": "none", "reasoning_summary": "auto",
                        "messages_per_ai_pass": "100", "message_text_max_chars": "450",
                        "message_ocr_max_chars": "300", "message_block_max_chars": "100000",
                    },
                    "digest_limits": {"day": {"sync_limit": "100"}},
                }
                notifications = []

                async def sync(*args, **kwargs):
                    return [{"channel": "@fixture", "sync_limit_reached": incomplete}]

                def connection(runtime):
                    return sqlite3.connect(":memory:")

                with patch.multiple(
                    telegram_digest, DIGEST_LAST_ATTEMPT_LOG=root / "audit.json", run_sync=sync,
                    send_digest_message=lambda token, chat, text: notifications.append(text),
                    iter_channel_messages=lambda *args, **kwargs: iter([]),
                    count_channel_messages=lambda *args, **kwargs: 0,
                    resolve_display_channel_name=lambda *args: "Fixture",
                ), patch.object(telegram_digest.history_client, "resolve_runtime",
                                return_value=type("Runtime", (), {"default_auth_mode": "user"})()), \
                     patch.object(telegram_digest.history_client, "load_runtime_config", return_value=config), \
                     patch.object(telegram_digest.history_client, "resolve_channels_argument", return_value=["@fixture"]), \
                     patch.object(telegram_digest.history_client, "connect_db", side_effect=connection), \
                     patch.object(telegram_digest.bridge, "require_token", return_value="fixture-token"), \
                     patch("sys.stdout", io.StringIO()):
                    args = type("Args", (), {
                        "channel": None, "since": "2026-03-16", "until": "2026-03-16", "auth_mode": None,
                    })()
                    self.assertEqual(telegram_digest.cmd_run(args), 0)
                self.assertEqual(len(notifications), 1)
                if incomplete:
                    self.assertIn("В загруженной части выбранного периода сообщений нет", notifications[0])
                    self.assertIn("результат может быть неполным", notifications[0])
                    self.assertNotIn("Новых сообщений в выбранном периоде нет", notifications[0])
                else:
                    self.assertIn("Новых сообщений в выбранном периоде нет", notifications[0])
                    self.assertNotIn("результат может быть неполным", notifications[0])

    def test_cmd_run_fails_when_sync_exceeds_total_timeout(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        prompt_file = self.write_prompt_bundle(Path(temp_dir.name))
        original_resolve_runtime = telegram_digest.history_client.resolve_runtime
        original_load_runtime_config = telegram_digest.history_client.load_runtime_config
        original_resolve_channels_argument = telegram_digest.history_client.resolve_channels_argument
        original_run_sync = telegram_digest.run_sync
        original_project_root = telegram_digest.PROJECT_ROOT
        original_launchd_log_dir = telegram_digest.LAUNCHD_LOG_DIR
        original_digest_last_attempt_log = telegram_digest.DIGEST_LAST_ATTEMPT_LOG
        try:
            telegram_digest.PROJECT_ROOT = Path(temp_dir.name)
            telegram_digest.LAUNCHD_LOG_DIR = telegram_digest.PROJECT_ROOT / "data" / "launchd"
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = telegram_digest.LAUNCHD_LOG_DIR / "digest.last_attempt.json"
            telegram_digest.history_client.resolve_runtime = lambda: type("Runtime", (), {"default_auth_mode": "user"})()
            telegram_digest.history_client.load_runtime_config = lambda: {
                "processing": {"model": "test-model"},
                "digest": {"sync_total_timeout_seconds": "1"},
                "digest_prompts": {"file": str(prompt_file)},
                "digest_ai": {
                    "reasoning_effort": "none",
                    "reasoning_summary": "auto",
                    "messages_per_ai_pass": "111",
                    "message_text_max_chars": "450",
                    "message_ocr_max_chars": "300",
                    "message_block_max_chars": "100000",
                },
                "digest_limits": {
                    "day": {
                        "sync_limit": "6100",
                    },
                },
            }
            telegram_digest.history_client.resolve_channels_argument = lambda runtime, channel: ["@a"]

            async def fake_run_sync(runtime, **kwargs):
                raise TimeoutError()

            telegram_digest.run_sync = fake_run_sync
            args = type("Args", (), {"channel": None, "since": None, "until": None, "auth_mode": None})()
            with patch.object(telegram_digest.history_client, 'connect_db',
                              side_effect=lambda runtime: sqlite3.connect(':memory:')), \
                 self.assertRaises(SystemExit) as context:
                telegram_digest.cmd_run(args)
            payload = json.loads(telegram_digest.DIGEST_LAST_ATTEMPT_LOG.read_text(encoding="utf-8"))
        finally:
            telegram_digest.history_client.resolve_runtime = original_resolve_runtime
            telegram_digest.history_client.load_runtime_config = original_load_runtime_config
            telegram_digest.history_client.resolve_channels_argument = original_resolve_channels_argument
            telegram_digest.run_sync = original_run_sync
            telegram_digest.PROJECT_ROOT = original_project_root
            telegram_digest.LAUNCHD_LOG_DIR = original_launchd_log_dir
            telegram_digest.DIGEST_LAST_ATTEMPT_LOG = original_digest_last_attempt_log
            temp_dir.cleanup()

        self.assertEqual(str(context.exception), "Digest sync timed out after 1 seconds.")
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["phase"], "syncing")
        self.assertEqual(payload["sync_timeout_seconds"], 1)


if __name__ == "__main__":
    unittest.main()
