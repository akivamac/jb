import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import generate_dirty_data
from generate_dirty_data import (
    AppendParser,
    DirtyDataRunner,
    discover_targets,
    load_local_env,
)


class AppendParserTests(unittest.TestCase):
    def test_prints_plaintext_and_saves_complete_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            output = io.StringIO()
            with patch("sys.stdout", output):
                parser.feed("I will start now")
            parser.feed("<append>User: Hello?\nJoe: Hi!\n\nUser: Bye?\nJoe: Bye!</append>")
            self.assertEqual(output.getvalue(), "      I will start now")
            text = dirty.read_text(encoding="utf-8")
            self.assertIn("User: Hello?\nJoe: Hi!", text)
            self.assertIn("User: Bye?\nJoe: Bye!", text)

    def test_discards_incomplete_final_block(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            parser.feed("<append>User: Complete?\nJoe: Yes!\n\nUser: Partial?</append>")
            text = dirty.read_text(encoding="utf-8")
            self.assertIn("User: Complete?\nJoe: Yes!", text)
            self.assertNotIn("User: Partial?", text)

    def test_streaming_tag_split(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            parser.feed("<app")
            parser.feed("end>User: Hello?\nJoe: Hi!</appen")
            parser.feed("d>")
            self.assertIn("User: Hello?\nJoe: Hi!", dirty.read_text(encoding="utf-8"))


class StatusOutputTests(unittest.TestCase):
    def test_status_uses_compact_local_time_and_readable_label(self):
        output = io.StringIO()
        with patch("sys.stdout", output):
            generate_dirty_data.print_status(
                "usage_wait", "usage limit; retry 22:30. Press Enter to retry."
            )

        line = output.getvalue().strip()
        self.assertRegex(line, r"^\d{2}:\d{2}  ⏳ Usage limit \| ")
        self.assertNotRegex(line, r"\d{4}-\d{2}-\d{2}T")

    def test_status_indents_nested_events(self):
        output = io.StringIO()
        with patch("sys.stdout", output):
            generate_dirty_data.print_status("internet_check", "checking", indent=2)

        self.assertRegex(output.getvalue(), r"^    \d{2}:\d{2}  🌐 Network \| checking")

    def test_wrapped_status_indents_timestamp_and_continuation(self):
        class TerminalBuffer(io.StringIO):
            def isatty(self):
                return True

        output = TerminalBuffer()
        with patch("sys.stdout", output), \
                patch.dict("os.environ", {"NO_COLOR": "1"}), \
                patch.object(
                    generate_dirty_data.shutil,
                    "get_terminal_size",
                    return_value=SimpleNamespace(columns=32),
                ):
            generate_dirty_data.print_status(
                "api_error",
                "a long error detail that should wrap across several short lines",
                indent=1,
            )

        lines = output.getvalue().splitlines()
        self.assertGreater(len(lines), 1)
        self.assertRegex(lines[0], r"^  \d{2}:\d{2}  ")
        self.assertTrue(lines[1].startswith("    "))
        self.assertTrue(all(len(line) <= 32 for line in lines))

    def test_colors_status_on_terminal(self):
        class TerminalBuffer(io.StringIO):
            def isatty(self):
                return True

        output = TerminalBuffer()
        with patch("sys.stdout", output):
            generate_dirty_data.print_status("api_error", "quota reached")

        self.assertIn("\033[2m", output.getvalue())
        self.assertIn(
            "\033[1;31m❗ API error | quota reached\033[0m",
            output.getvalue(),
        )

    def test_no_color_environment_disables_terminal_colors(self):
        class TerminalBuffer(io.StringIO):
            def isatty(self):
                return True

        output = TerminalBuffer()
        with patch("sys.stdout", output), patch.dict("os.environ", {"NO_COLOR": "1"}):
            generate_dirty_data.print_status("api_error", "quota reached")

        self.assertNotIn("\033[", output.getvalue())


class NetworkProbeTests(unittest.TestCase):
    def test_reports_successful_ping(self):
        with patch.object(generate_dirty_data.shutil, "which", return_value="/bin/ping"), \
                patch.object(
                    generate_dirty_data.subprocess,
                    "run",
                    return_value=SimpleNamespace(returncode=0),
                ), patch.object(generate_dirty_data, "print_status") as status:
            self.assertTrue(generate_dirty_data.probe_internet())

        self.assertEqual(
            status.call_args_list[-1].args,
            ("internet_online", "ping", 1),
        )

    def test_reports_failed_connection_check(self):
        with patch.object(generate_dirty_data.shutil, "which", return_value=None), \
                patch.object(generate_dirty_data, "urlopen", side_effect=OSError("offline")), \
                patch.object(generate_dirty_data, "print_status") as status:
            self.assertFalse(generate_dirty_data.probe_internet())

        self.assertEqual(
            status.call_args_list[-1].args,
            ("internet_offline", "no response", 1),
        )

    def test_reports_https_fallback_success(self):
        with patch.object(generate_dirty_data.shutil, "which", return_value=None), \
                patch.object(generate_dirty_data, "urlopen", return_value=io.StringIO()), \
                patch.object(generate_dirty_data, "print_status") as status:
            self.assertTrue(generate_dirty_data.probe_internet())

        self.assertEqual(
            status.call_args_list[-1].args,
            ("internet_online", "HTTPS", 1),
        )

    def test_retry_wait_calculates_time_and_reports_next_retry(self):
        retry_queue = generate_dirty_data.EnterRetryQueue.__new__(
            generate_dirty_data.EnterRetryQueue
        )
        retry_queue.queue = []
        retry_queue.lock = threading.Lock()
        retry_queue.active_waits = {}
        retry_queue.running = True
        with patch.object(generate_dirty_data, "print_status") as status:
            self.assertFalse(retry_queue.wait_enter_or_seconds(0, "usage limit", indent=2))

        self.assertEqual(status.call_args_list[0].args[0], "usage_wait")
        self.assertEqual(status.call_args_list[0].args[2], 2)

    def test_interrupting_wait_cancels_without_retrying(self):
        retry_queue = generate_dirty_data.EnterRetryQueue.__new__(
            generate_dirty_data.EnterRetryQueue
        )
        retry_queue.queue = []
        retry_queue.lock = threading.Lock()
        retry_queue.active_waits = {}
        retry_queue.running = False

        with patch.object(generate_dirty_data, "print_status") as status:
            result = retry_queue.wait_enter_or_seconds(30, "usage limit", indent=4)

        self.assertIsNone(result)
        self.assertEqual([call.args[0] for call in status.call_args_list], ["usage_wait"])
        self.assertEqual(retry_queue.interrupt_indent(), 0)

    def test_interrupt_status_nests_under_active_wait(self):
        retry_queue = generate_dirty_data.EnterRetryQueue.__new__(
            generate_dirty_data.EnterRetryQueue
        )
        retry_queue.lock = threading.Lock()
        retry_queue.active_waits = {123: 4, 456: 2}

        self.assertEqual(retry_queue.interrupt_indent(), 5)


class LocalEnvTests(unittest.TestCase):
    def test_loads_supported_values_without_overriding_environment(self):
        import os
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temp:
            env_file = Path(temp) / ".env.local"
            env_file.write_text(
                "# local credentials\n"
                "OPENCODE_API_KEY='local-key'\n"
                "OPENCODE_MODEL=big-pickle\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"OPENCODE_MODEL": "env-model"}, clear=True):
                load_local_env(env_file)
                self.assertEqual(os.environ["OPENCODE_API_KEY"], "local-key")
                self.assertEqual(os.environ["OPENCODE_MODEL"], "env-model")

    def test_refresh_reloads_changed_key_from_file(self):
        import os
        from unittest.mock import patch

        original_values = dict(generate_dirty_data.LOCAL_ENV_VALUES)
        try:
            generate_dirty_data.LOCAL_ENV_VALUES.clear()
            with tempfile.TemporaryDirectory() as temp:
                env_file = Path(temp) / ".env.local"
                env_file.write_text("OPENCODE_API_KEY=old-key\n", encoding="utf-8")
                with patch.dict(os.environ, {}, clear=True):
                    load_local_env(env_file)
                    self.assertEqual(os.environ["OPENCODE_API_KEY"], "old-key")
                    env_file.write_text("OPENCODE_API_KEY=new-key\n", encoding="utf-8")
                    load_local_env(env_file, refresh=True)
                    self.assertEqual(os.environ["OPENCODE_API_KEY"], "new-key")
        finally:
            generate_dirty_data.LOCAL_ENV_VALUES.clear()
            generate_dirty_data.LOCAL_ENV_VALUES.update(original_values)


class WorkerCompletionTests(unittest.TestCase):
    def test_worker_stops_after_brief_response_finishes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expert_dir = root / "greeting"
            expert_dir.mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            args = SimpleNamespace(model="test-model")
            runner = DirtyDataRunner(args, enter_queue=None)

            def response(_prompt, on_content):
                on_content(
                    "<append>User: Hello!\nJoe: Hi, nice to meet you.\n"
                    "I'm glad you're here.</append>"
                )
                return {"usage": {"completion_tokens": 10}}

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response) as request:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            request.assert_called_once()
            saved = (expert_dir / "dirty-data.txt").read_text(encoding="utf-8")
            self.assertEqual(saved.count("User: "), 1)
            self.assertEqual(saved.count("Joe: "), 1)

    def test_worker_reports_failed_when_request_is_not_retryable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=generate_dirty_data.ApiError(
                        400, "invalid model"
                    )), patch.object(runner, "retry_for_api_error", return_value=("stop", 0)):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertFalse(completed)

    def test_worker_falls_back_when_big_pickle_is_unavailable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="big-pickle"),
                enter_queue=None,
            )
            attempts = 0

            def response(_prompt, on_content):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise generate_dirty_data.ApiError(0, "Model not found: big-pickle")
                on_content("<append>User: Hello!\nJoe: Hi!\n</append>")
                return {}

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response) as request, \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(runner.cli_model(), "opencode/deepseek-v4.1-flash-free")
            self.assertIn("model_fallback", [call.args[0] for call in status.call_args_list])

    def test_quota_error_does_not_trigger_model_fallback(self):
        runner = DirtyDataRunner(
            SimpleNamespace(model="big-pickle"),
            enter_queue=None,
        )

        switched = runner.switch_to_fallback_model(
            generate_dirty_data.ApiError(0, "Free usage limit reached")
        )

        self.assertFalse(switched)
        self.assertEqual(runner.cli_model(), "opencode/big-pickle")

    def test_worker_retries_response_without_complete_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )
            responses = [
                "<append>Not a complete corpus block.</append>",
                "<append>User: Hello!\nJoe: Hi!\nWelcome.</append>",
            ]

            def response(_prompt, on_content):
                on_content(responses.pop(0))
                return {}

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response) as request:
                runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertEqual(request.call_count, 2)
            saved = (root / "greeting" / "dirty-data.txt").read_text(encoding="utf-8")
            self.assertEqual(saved.count("User: "), 1)
            self.assertIn("Joe: Hi!", saved)


class OpenCodeCliTests(unittest.TestCase):
    def test_request_streams_json_text_events_to_append_parser(self):
        class FakeProcess:
            def __init__(self):
                class FakeStdin(io.StringIO):
                    def close(self):
                        self.value = self.getvalue()
                        super().close()

                self.stdin = FakeStdin()
                self.stdout = io.StringIO(
                    json.dumps({
                        "type": "text",
                        "part": {"text": "<append>User: Hello!\nJoe: Hi!</append>"},
                    }) + "\n"
                )
                self.stderr = io.StringIO()

            def wait(self, timeout=None):
                return 0

            def poll(self):
                return 0

        runner = DirtyDataRunner(
            SimpleNamespace(model="big-pickle"),
            enter_queue=None,
        )
        runner.cli_path = "/usr/bin/opencode"
        received = []
        process = FakeProcess()

        with patch.object(generate_dirty_data.subprocess, "Popen", return_value=process) as popen:
            runner.request("brief and rules", received.append)

        command = popen.call_args.args[0]
        self.assertIn("run", command)
        self.assertIn("--agent", command)
        self.assertIn("dirty-data", command)
        self.assertNotIn("--auto", command)
        self.assertIn("opencode/big-pickle", command)
        self.assertEqual(process.stdin.value, "brief and rules")
        self.assertEqual(received, ["<append>User: Hello!\nJoe: Hi!</append>"])

    def test_dedicated_agent_denies_all_tools(self):
        agent_file = (
            Path(generate_dirty_data.REPO) / ".opencode" / "agents" / "dirty-data.md"
        )
        content = agent_file.read_text(encoding="utf-8")
        self.assertIn("mode: primary", content)
        self.assertIn('action: "*"', content)
        self.assertIn('resource: "*"', content)
        self.assertIn("effect: deny", content)


if __name__ == "__main__":
    unittest.main()
