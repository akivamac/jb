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
    AppendCutoff,
    DirtyDataRunner,
    count_training_pairs,
    discover_targets,
    estimate_tokens,
    load_local_env,
    parse_block_quotas,
    parse_target_pairs,
    valid_dirty_block,
)


class AppendParserTests(unittest.TestCase):
    def test_suppresses_non_wrapper_text_and_saves_complete_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            output = io.StringIO()
            with patch("sys.stdout", output):
                parser.feed("I will start now\nShou")
                parser.feed("ld I keep generating blocks?\n")
            parser.feed("<append>User: Hello?\nJoe: Hi!\n\nUser: Bye?\nJoe: Bye!</append>")
            self.assertEqual(output.getvalue(), "")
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

    def test_token_budget_cutoff_saves_completed_blocks_and_discards_tail(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            block1 = "User: Q1?\nJoe: A1\n\n"
            block2 = "User: Q2?\nJoe: A2\n\n"
            block3 = "User: Q3?\nJoe: A3\n\n"
            budget = estimate_tokens("<append>" + block1 + block2)
            parser = AppendParser(dirty, "test", token_budget=budget)
            with patch.object(generate_dirty_data, "print_status") as status:
                with self.assertRaises(AppendCutoff):
                    parser.feed("<append>" + block1 + block2 + block3)
                parser.close_cutoff()
            self.assertEqual(parser.saved_blocks, 2)
            self.assertLessEqual(parser.estimated_output_tokens, budget)
            saved = dirty.read_text(encoding="utf-8")
            self.assertIn("User: Q1?\nJoe: A1", saved)
            self.assertIn("User: Q2?\nJoe: A2", saved)
            self.assertNotIn("Q3?", saved)
            self.assertIn(
                "append_cutoff", [call.args[0] for call in status.call_args_list]
            )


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

    def test_worker_stops_on_output_token_budget_and_saves_completed_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create greeting examples.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(
                    model="test-model",
                    max_total_tokens=3000,
                    max_prompt_tokens=1800,
                    max_output_tokens=12,
                ),
                enter_queue=None,
            )
            block1 = "User: Q1?\nJoe: A1\n\n"
            block2 = "User: Q2?\nJoe: A2\n\n"
            block3 = "User: Q3?\nJoe: A3\n\n"
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content("<append>" + block1 + block2 + block3)

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 1)
            saved = (root / "greeting" / "dirty-data.txt").read_text(encoding="utf-8")
            self.assertIn("User: Q1?\nJoe: A1", saved)
            self.assertIn("User: Q2?\nJoe: A2", saved)
            self.assertNotIn("Q3?", saved)

    def test_worker_clamps_oversized_brief_to_prompt_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Long brief detail. " * 1000, encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(
                    model="test-model",
                    max_total_tokens=3000,
                    max_prompt_tokens=400,
                    max_output_tokens=1200,
                ),
                enter_queue=None,
            )
            captured = {}

            def response(prompt, on_content):
                captured["prompt"] = prompt
                on_content("<append>User: Hello!\nJoe: Hi!\n\n</append>")

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertLessEqual(estimate_tokens(captured["prompt"]), 400)
            self.assertIn("brief truncated to fit token budget", captured["prompt"])
            self.assertIn(
                "prompt_clamped", [call.args[0] for call in status.call_args_list]
            )

    def test_worker_rejects_prompt_when_rules_exceed_prompt_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(
                    model="test-model",
                    max_total_tokens=3000,
                    max_prompt_tokens=100,
                    max_output_tokens=1200,
                ),
                enter_queue=None,
            )

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request") as request, \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            request.assert_not_called()
            self.assertIn(
                "configuration_error", [call.args[0] for call in status.call_args_list]
            )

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


    def test_worker_logs_request_timing_and_effective_saved_speed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )
            narration = "I will write one block now.\n"
            wrapped = "<append>User: Hello?\nJoe: Hi!</append>"

            def response(_prompt, on_content):
                on_content(narration)
                on_content(wrapped)

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status, \
                    patch.object(
                        generate_dirty_data.time,
                        "monotonic",
                        side_effect=[100.0, 102.4],
                    ):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            saved = (root / "greeting" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            received_tokens = estimate_tokens(narration + wrapped)
            saved_tokens = estimate_tokens(saved)
            expected_speed = saved_tokens / 2.4
            speed_calls = [
                call for call in status.call_args_list
                if call.args[0] == "speed"
            ]
            self.assertEqual(len(speed_calls), 1)
            detail = speed_calls[0].args[1]
            self.assertIn("greeting / brief.md - request 1: 2.4s", detail)
            self.assertIn(f"~{received_tokens} output tokens", detail)
            self.assertIn(f"(~{saved_tokens} saved, 1 pairs)", detail)
            self.assertIn(
                f"~{expected_speed:.1f} tok/s effective saved text", detail
            )

    def test_worker_logs_speed_after_append_cutoff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )

            def response(_prompt, on_content):
                on_content("<append>User: Q1?\nJoe: A1\n\n")
                raise AppendCutoff()

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status, \
                    patch.object(
                        generate_dirty_data.time,
                        "monotonic",
                        side_effect=[50.0, 51.5],
                    ):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            saved = (root / "greeting" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("User: Q1?\nJoe: A1", saved)
            saved_tokens = estimate_tokens(saved)
            speed_calls = [
                call for call in status.call_args_list
                if call.args[0] == "speed"
            ]
            self.assertEqual(len(speed_calls), 1)
            detail = speed_calls[0].args[1]
            self.assertIn("greeting / brief.md - request 1: 1.5s", detail)
            self.assertIn(f"(~{saved_tokens} saved, 1 pairs)", detail)
            self.assertIn(
                f"~{saved_tokens / 1.5:.1f} tok/s effective saved text", detail
            )
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("speed", states)


class QwenAutoCapTests(unittest.TestCase):
    def test_qwen_model_auto_cap_applies_case_insensitive(self):
        for model in ("lemonade/Qwen4-35B-A3B", "QWEN-35B", "opencode/qwen4"):
            with patch.dict("os.environ", {}, clear=True):
                runner = DirtyDataRunner(SimpleNamespace(model=model), enter_queue=None)
            self.assertTrue(runner.qwen_auto_cap_applied)
            self.assertEqual(
                runner.target_append_lines,
                generate_dirty_data.QWEN_TARGET_APPEND_LINES,
            )
            self.assertEqual(
                runner.hard_append_lines,
                generate_dirty_data.QWEN_HARD_APPEND_LINES,
            )
            self.assertEqual(
                runner.max_total_tokens,
                generate_dirty_data.QWEN_MAX_TOTAL_TOKENS,
            )
            self.assertEqual(
                runner.max_prompt_tokens,
                generate_dirty_data.QWEN_MAX_PROMPT_TOKENS,
            )
            self.assertEqual(
                runner.max_output_tokens,
                generate_dirty_data.QWEN_MAX_OUTPUT_TOKENS,
            )

    def test_non_qwen_model_keeps_normal_defaults(self):
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(
                SimpleNamespace(model="opencode/big-pickle"), enter_queue=None
            )
        self.assertFalse(runner.qwen_auto_cap_applied)
        self.assertEqual(
            runner.target_append_lines,
            generate_dirty_data.DEFAULT_TARGET_APPEND_LINES,
        )
        self.assertEqual(
            runner.hard_append_lines,
            generate_dirty_data.DEFAULT_HARD_APPEND_LINES,
        )
        self.assertEqual(
            runner.max_total_tokens,
            generate_dirty_data.DEFAULT_MAX_TOTAL_TOKENS,
        )
        self.assertEqual(
            runner.max_prompt_tokens,
            generate_dirty_data.DEFAULT_MAX_PROMPT_TOKENS,
        )
        self.assertEqual(
            runner.max_output_tokens,
            generate_dirty_data.DEFAULT_MAX_OUTPUT_TOKENS,
        )

    def test_explicit_cli_flags_override_qwen_auto_cap(self):
        args = SimpleNamespace(
            model="lemonade/Qwen4-35B-A3B",
            target_lines=10,
            hard_lines=15,
            max_total_tokens=7000,
            max_prompt_tokens=2500,
            max_output_tokens=3500,
        )
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(args, enter_queue=None)
        self.assertFalse(runner.qwen_auto_cap_applied)
        self.assertEqual(runner.target_append_lines, 10)
        self.assertEqual(runner.hard_append_lines, 15)
        self.assertEqual(runner.max_total_tokens, 7000)
        self.assertEqual(runner.max_prompt_tokens, 2500)
        self.assertEqual(runner.max_output_tokens, 3500)

    def test_partial_override_keeps_auto_cap_for_remaining_flags(self):
        args = SimpleNamespace(model="lemonade/Qwen4-35B-A3B", max_output_tokens=2000)
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(args, enter_queue=None)
        self.assertTrue(runner.qwen_auto_cap_applied)
        self.assertEqual(runner.target_append_lines, generate_dirty_data.QWEN_TARGET_APPEND_LINES)
        self.assertEqual(runner.max_total_tokens, generate_dirty_data.QWEN_MAX_TOTAL_TOKENS)
        self.assertEqual(runner.max_output_tokens, 2000)
        auto_list = runner.auto_cap_detail.split("(auto: ", 1)[1]
        self.assertNotIn("max-output-tokens", auto_list)
        self.assertIn("target/hard lines", auto_list)

    def test_environment_budget_overrides_qwen_auto_default(self):
        args = SimpleNamespace(model="lemonade/Qwen4-35B-A3B")
        with patch.dict(
            "os.environ", {"DIRTY_DATA_MAX_OUTPUT_TOKENS": "4500"}, clear=True
        ):
            runner = DirtyDataRunner(args, enter_queue=None)
        self.assertEqual(runner.max_output_tokens, 4500)
        auto_list = runner.auto_cap_detail.split("(auto: ", 1)[1]
        self.assertNotIn("max-output-tokens", auto_list)
        self.assertIn("max-total-tokens", auto_list)

    def test_parser_leaves_auto_cap_flags_unset_by_default(self):
        args = generate_dirty_data.build_parser().parse_args(
            ["--model", "lemonade/Qwen4-35B-A3B"]
        )
        self.assertIsNone(args.target_lines)
        self.assertIsNone(args.hard_lines)
        self.assertIsNone(args.max_total_tokens)
        self.assertIsNone(args.max_prompt_tokens)
        self.assertIsNone(args.max_output_tokens)
        explicit = generate_dirty_data.build_parser().parse_args(
            ["--target-lines", "12", "--hard-lines", "18",
             "--max-output-tokens", "900"]
        )
        self.assertEqual(explicit.target_lines, 12)
        self.assertEqual(explicit.hard_lines, 18)
        self.assertEqual(explicit.max_output_tokens, 900)

    def test_announce_auto_cap_prints_clear_status(self):
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(
                SimpleNamespace(model="lemonade/Qwen4-35B-A3B"), enter_queue=None
            )
        with patch.object(generate_dirty_data, "print_status") as status:
            generate_dirty_data.announce_auto_cap(runner)
        status.assert_called_once()
        state, detail = status.call_args.args
        self.assertEqual(state, "auto_cap")
        self.assertIn("target/hard lines 40/60", detail)
        self.assertIn("max tokens total=10000", detail)
        self.assertIn("prompt=4000", detail)
        self.assertIn("output=6000", detail)

    def test_announce_auto_cap_is_silent_when_no_auto_cap(self):
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(
                SimpleNamespace(model="opencode/big-pickle"), enter_queue=None
            )
        with patch.object(generate_dirty_data, "print_status") as status:
            generate_dirty_data.announce_auto_cap(runner)
        status.assert_not_called()


class ContextOverflowTests(unittest.TestCase):
    def test_detects_context_overflow_messages(self):
        detect = generate_dirty_data.is_context_overflow_error
        self.assertTrue(detect(
            "request (4140 tokens) exceeds the available context size (4096 tokens)"
        ))
        self.assertTrue(detect("context_length_exceeded"))
        self.assertTrue(detect("prompt is too long for this model"))
        self.assertTrue(detect("maximum context length exceeded"))
        self.assertTrue(detect("token limit exceeded"))
        self.assertTrue(detect("input exceeds available context"))
        self.assertFalse(detect("Free usage limit reached"))
        self.assertFalse(detect("rate limit exceeded"))
        self.assertFalse(detect("invalid model"))

    def test_shrink_context_request_reduces_to_floors_and_stops(self):
        limits = (1800, 1200, 50, 80)
        expected_first = (1350, 600, 25, 40)
        first = generate_dirty_data.shrink_context_request(*limits)
        self.assertEqual(first, expected_first)
        for _ in range(10):
            limits = generate_dirty_data.shrink_context_request(*limits)
        self.assertEqual(limits, (320, 128, 4, 8))
        self.assertEqual(generate_dirty_data.shrink_context_request(*limits), limits)

    def test_overflow_after_blocks_saved_is_success(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create greeting examples.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )

            def response(_prompt, on_content):
                on_content("<append>User: Hello?\nJoe: Hi!</append>")
                raise generate_dirty_data.ApiError(
                    400,
                    "request (4140 tokens) exceeds the available context "
                    "size (4096 tokens)",
                )

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response) as request, \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            request.assert_called_once()
            saved = (root / "greeting" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("User: Hello?\nJoe: Hi!", saved)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("context_overflow", states)
            self.assertIn("worker_complete", states)

    def test_overflow_salvages_complete_block_from_open_append(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create greeting examples.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )

            def response(_prompt, on_content):
                on_content("<append>User: Good?\nJoe: Yes!\n\nUser: Partial")
                raise generate_dirty_data.ApiError(
                    0, "context overflow: token limit exceeded"
                )

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            saved = (root / "greeting" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("User: Good?\nJoe: Yes!", saved)
            self.assertNotIn("Partial", saved)

    def test_overflow_without_saved_blocks_retries_with_reduced_limits(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Long brief detail. " * 500, encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(
                    model="test-model",
                    target_lines=50,
                    hard_lines=80,
                    max_total_tokens=3000,
                    max_prompt_tokens=1800,
                    max_output_tokens=1200,
                ),
                enter_queue=None,
            )
            prompts = []
            calls = []

            def response(prompt, on_content):
                calls.append(1)
                prompts.append(prompt)
                if len(calls) == 1:
                    raise generate_dirty_data.ApiError(
                        400,
                        "request (4140 tokens) exceeds the available context "
                        "size (4096 tokens)",
                    )
                on_content("<append>User: Hello?\nJoe: Hi!\n</append>")

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(
                        runner,
                        "retry_for_api_error",
                        side_effect=AssertionError("generic retry used"),
                    ), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 2)
            self.assertLess(
                estimate_tokens(prompts[1]), estimate_tokens(prompts[0])
            )
            self.assertLessEqual(estimate_tokens(prompts[1]), 1350)
            self.assertIn("target <= 25 lines", prompts[1])
            self.assertIn("before 40 lines", prompts[1])
            saved = (root / "greeting" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("User: Hello?\nJoe: Hi!", saved)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("context_overflow", states)
            self.assertIn("worker_complete", states)

    def test_overflow_at_minimum_limits_stops_instead_of_retrying_identically(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create greeting examples.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(
                    model="test-model",
                    target_lines=4,
                    hard_lines=8,
                    max_total_tokens=3000,
                    max_prompt_tokens=320,
                    max_output_tokens=128,
                ),
                enter_queue=None,
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                raise generate_dirty_data.ApiError(
                    400,
                    "request (4140 tokens) exceeds the available context "
                    "size (4096 tokens)",
                )

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(len(calls), 1)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("context_overflow", states)
            self.assertIn("worker_stopped", states)


class ParserSafetyTests(unittest.TestCase):
    def test_unclosed_append_is_discarded_on_parser_reset(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            parser.feed("<append>User: Truncated?\nJoe: partial")
            parser.reset()
            self.assertFalse(dirty.exists())
            self.assertEqual(parser.saved_blocks, 0)

    def test_worker_discards_unclosed_response_and_caps_invalid_retries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content("<append>User: Truncated?\nJoe: partial")

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(len(calls), generate_dirty_data.MAX_INVALID_OUTPUT_ATTEMPTS)
            self.assertFalse((root / "greeting" / "dirty-data.txt").exists())

    def test_worker_resets_parser_after_api_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"),
                enter_queue=None,
            )
            retry_queue = SimpleNamespace(
                wait_enter_or_seconds=lambda *a, **k: False
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                if len(calls) == 1:
                    on_content("<append>User: Old?\nJoe: partial")
                    raise generate_dirty_data.ApiError(503, "server error")
                on_content("<append>User: New?\nJoe: Newans\n</append>")

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(runner, "retry_for_api_error",
                                 return_value=("wait_server", 0)), \
                    patch.object(generate_dirty_data, "probe_internet"), \
                    patch.object(runner, "enter_queue", retry_queue):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            saved = (root / "greeting" / "dirty-data.txt").read_text(encoding="utf-8")
            self.assertNotIn("Old?", saved)
            self.assertIn("User: New?\nJoe: Newans", saved)

    def test_worker_does_not_retry_or_duplicate_after_cutoff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "greeting").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model", target_lines=2, hard_lines=4),
                enter_queue=None,
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content("<append>User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n")

            with patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response):
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 1)
            saved = (root / "greeting" / "dirty-data.txt").read_text(encoding="utf-8")
            self.assertIn("User: Q1?\nJoe: A1", saved)
            self.assertNotIn("Q2?", saved)

    def test_parsers_for_same_path_share_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            first = AppendParser(dirty, "one")
            second = AppendParser(dirty, "two")
            self.assertIs(first.dirty_lock, second.dirty_lock)

    def test_discover_targets_rejects_traversal_and_outside_brief(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            experts = root / "data" / "experts"
            briefs = experts / "tree" / "training_briefs"
            briefs.mkdir(parents=True)
            brief = briefs / "b.md"
            brief.write_text("brief", encoding="utf-8")
            (root / "data" / "experts.json").write_text(
                json.dumps({"experts": [{"name": "tree", "enabled": True}]}),
                encoding="utf-8",
            )
            outside = root / "outside.md"
            outside.write_text("brief", encoding="utf-8")

            with patch.object(generate_dirty_data, "REPO", root), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", experts):
                args = SimpleNamespace(expert=["../tree"], all_briefs=True, brief=[])
                with self.assertRaises(ValueError):
                    discover_targets(args)
                args = SimpleNamespace(expert=["tree"], all_briefs=False,
                                       brief=[str(outside)])
                with self.assertRaises(ValueError):
                    discover_targets(args)
                args = SimpleNamespace(expert=["tree"], all_briefs=True, brief=[])
                self.assertEqual(discover_targets(args), [("tree", brief.resolve())])


class DataSafetyTests(unittest.TestCase):
    def test_merge_validator_accepts_context_blocks_and_hash_continuations(self):
        import merge_dirty_data
        self.assertTrue(merge_dirty_data.valid_block(
            ["prev:", "Joe: old", "User: no", "train:", "User: q", "Joe: a"]
        ))
        self.assertTrue(merge_dirty_data.valid_block(
            ["User: q", "Joe: a", "# heading", "more"]
        ))
        self.assertFalse(merge_dirty_data.valid_block(
            ["User: q", "Joe: a", "train:", "User: q2", "Joe: a2"]
        ))
        self.assertFalse(merge_dirty_data.valid_block(["User: q", "Joe: "]))
        blocks = merge_dirty_data.parse_blocks(
            "# header\n\nUser: q\nJoe: a\n# continuation\n\nUser: q2\nJoe: a2\n"
        )
        self.assertEqual(blocks, [
            ["User: q", "Joe: a", "# continuation"],
            ["User: q2", "Joe: a2"],
        ])

    def test_merge_dirty_data_adds_separator_newline(self):
        import hashlib
        import merge_dirty_data
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            expert = base / "tree"
            expert.mkdir()
            dirty = expert / "dirty-data.txt"
            dirty.write_text("User: new?\nJoe: newans\n", encoding="utf-8")
            digest = hashlib.sha256(dirty.read_bytes()).hexdigest()
            (expert / "dirty-data.review.txt").write_text(
                f"Reviewer: agent\nSHA256: {digest}\n0:ACCEPT\n",
                encoding="utf-8",
            )
            train = expert / "tree_train.txt"
            train.write_text("User: old?\nJoe: oldans", encoding="utf-8")
            with patch.object(merge_dirty_data, "BASE", str(base)):
                merge_dirty_data.merge("tree")
            self.assertEqual(
                train.read_text(encoding="utf-8"),
                "User: old?\nJoe: oldans\nUser: new?\nJoe: newans\n\n",
            )

    def test_panel_review_reject_override_hash_binding_and_traversal(self):
        import training.panel_merge_review as review
        with tempfile.TemporaryDirectory() as temp:
            gen = Path(temp)
            chunks = gen / "prompts_mt"
            reviews = gen / "prompts_review_mt"
            chunks.mkdir()
            reviews.mkdir()
            base = gen / "experts"
            (base / "tree").mkdir(parents=True)
            (base / "tree" / "tree_train.txt").write_text("", encoding="utf-8")
            chunk = "tree_1"
            chunk_file = chunks / f"{chunk}.txt"
            chunk_file.write_text(
                "User: Q1\nJoe: A1\nUser: Q2\nJoe: A2\n\nUser: Q3\nJoe: A3\n",
                encoding="utf-8",
            )
            with patch.object(review, "CHUNK_DIR", str(chunks)), \
                    patch.object(review, "REVIEW_DIR", str(reviews)), \
                    patch.object(review, "BASE", str(base)):
                review.record_verdict(chunk, 0, "ACCEPT", "v1")
                review.record_verdict(chunk, 0, "ACCEPT", "v2")
                v1 = reviews / f"{chunk}_v1.txt"
                v1.write_text(v1.read_text(encoding="utf-8") + "0:REJECT: bad\n",
                              encoding="utf-8")
                accepted, rejects = review.read_verdict(str(v1))
                self.assertNotIn(0, accepted)
                self.assertGreaterEqual(rejects, 1)
                review.record_verdict(chunk, 0, "ACCEPT", "v1")
                result = review.merge_expert("tree")
                self.assertEqual(result["staged"], 1)
                staged = (base / "tree" / "dirty-data.txt").read_text(encoding="utf-8")
                self.assertIn("User: Q1\nJoe: A1\nUser: Q2\nJoe: A2", staged)
                self.assertNotIn("Q3", staged)
                chunk_file.write_text("User: INJECT\nJoe: BAD\n", encoding="utf-8")
                stale = review.merge_expert("tree")
                self.assertEqual(stale["staged"], 0)
                self.assertIn(chunk, stale["stale_chunks"])
                with self.assertRaises(ValueError):
                    review.chunk_path("../escape")
                self.assertIsNone(review.record_verdict("../escape", 0, "ACCEPT", "v1"))

    def test_merge_gen_uses_block_indices_for_multiturn_blocks(self):
        import merge_gen
        with tempfile.TemporaryDirectory() as temp:
            gen = Path(temp)
            chunks = gen / "prompts_mt"
            reviews = gen / "prompts_review_mt"
            chunks.mkdir()
            reviews.mkdir()
            base = gen / "experts"
            (base / "tree").mkdir(parents=True)
            (base / "tree" / "tree_train.txt").write_text("", encoding="utf-8")
            chunk = "tree_1"
            (chunks / f"{chunk}.txt").write_text(
                "User: Q1\nJoe: A1\nUser: Q2 followup\nJoe: A2\n\nUser: Q3\nJoe: A3\n",
                encoding="utf-8",
            )
            (reviews / f"{chunk}_v1.txt").write_text("0:ACCEPT\n1:REJECT\n",
                                                     encoding="utf-8")
            (reviews / f"{chunk}_v2.txt").write_text("0:ACCEPT\n1:REJECT\n",
                                                     encoding="utf-8")
            with patch.object(merge_gen, "GEN", str(gen)), \
                    patch.object(merge_gen, "BASE", str(base)):
                merge_gen.merge_for("tree")
            staged = (base / "tree" / "dirty-data.txt").read_text(encoding="utf-8")
            self.assertIn("User: Q1\nJoe: A1\nUser: Q2 followup\nJoe: A2", staged)
            self.assertNotIn("Q3", staged)

    def test_fix_data_stages_candidates_without_touching_train(self):
        import fix_data
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            train = base / "train.txt"
            train.write_text("User: old\nJoe: oldans\n", encoding="utf-8")
            convos = base / "conversations.txt"
            target = fix_data.format_and_append(
                [("User q?", "Joe a!")], str(train), str(convos)
            )
            self.assertEqual(train.read_text(encoding="utf-8"),
                             "User: old\nJoe: oldans\n")
            self.assertEqual(Path(target).parent, base)
            self.assertIn("User: User q?", Path(target).read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                fix_data.format_and_append(
                    [("q", "a")], str(train), str(convos),
                    candidate_path=str(train),
                )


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


class TargetPairCompletionTests(unittest.TestCase):
    def test_parses_target_pair_count_from_brief_and_cli_override(self):
        self.assertEqual(
            parse_target_pairs(
                "Create exactly 110 coding-expert training pairs about checking claims."
            ),
            110,
        )
        self.assertEqual(
            parse_target_pairs("Create exactly 12 complete User/Joe pairs."),
            12,
        )
        self.assertIsNone(parse_target_pairs("Create one greeting example."))
        args = generate_dirty_data.build_parser().parse_args(
            ["--target-pairs", "17"]
        )
        self.assertEqual(args.target_pairs, 17)
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model", target_pairs=17),
                enter_queue=None,
            )
            self.assertEqual(
                runner.resolve_target_pairs("Create exactly 110 complete pairs."),
                (17, "cli"),
            )
        with patch.dict(
            "os.environ", {"DIRTY_DATA_TARGET_PAIRS": "9"}, clear=True
        ):
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            self.assertEqual(
                runner.resolve_target_pairs("Create exactly 110 complete pairs."),
                (9, "env"),
            )
        with patch.dict("os.environ", {}, clear=True):
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            self.assertEqual(
                runner.resolve_target_pairs("Create exactly 5 complete pairs."),
                (5, "brief"),
            )

    def test_context_blocks_parse_and_count_only_train_pairs(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            with patch.object(generate_dirty_data, "print_status"):
                parser.feed(
                    "<append>prev:\n"
                    "User: Earlier claim?\n"
                    "Joe: It always works.\n"
                    "train:\n"
                    "User: New evidence says otherwise?\n"
                    "Joe: Corrected answer.\n"
                    "User: What should I check?\n"
                    "Joe: Check the docs and version.\n"
                    "</append>"
                )
            self.assertEqual(parser.saved_blocks, 1)
            self.assertEqual(parser.saved_pairs, 2)
            self.assertEqual(parser.saved_lines, 8)
            saved = dirty.read_text(encoding="utf-8")
            self.assertIn("prev:\nUser: Earlier claim?", saved)
            self.assertIn("train:\nUser: New evidence says otherwise?", saved)
            import merge_dirty_data
            blocks = merge_dirty_data.parse_blocks(saved)
            self.assertEqual(len(blocks), 1)
            self.assertTrue(merge_dirty_data.valid_block(blocks[0]))
            self.assertEqual(count_training_pairs(blocks[0]), 2)
            invalid = [
                "prev:", "User: old?", "Joe: oldanswer",
                "train:", "User: incomplete?",
            ]
            self.assertFalse(valid_dirty_block(invalid))

    def test_skipped_status_does_not_count_blank_separator_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            with patch.object(generate_dirty_data, "print_status") as status:
                parser.feed(
                    "<append>User: Complete?\nJoe: Yes!\n\n"
                    "User: Partial?\n\n</append>"
                )
            saving = [
                call.args for call in status.call_args_list
                if call.args[0] == "saving_append"
            ]
            self.assertEqual(saving[-1][1], "test: 1 blocks/1 pairs saved; "
                                            "1 incomplete lines skipped")
            with patch.object(generate_dirty_data, "print_status") as status:
                parser.feed("<append>User: Clean?\nJoe: Yes!\n\n</append>")
            saving = [
                call.args for call in status.call_args_list
                if call.args[0] == "saving_append"
            ]
            self.assertIn("0 incomplete lines skipped", saving[-1][1])

    def test_worker_completes_target_across_multiple_requests_with_cutoff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 3 complete pairs for testing.", encoding="utf-8"
            )
            runner = DirtyDataRunner(
                SimpleNamespace(
                    model="test-model", target_lines=4, hard_lines=6
                ),
                enter_queue=None,
            )
            responses = [
                "<append>User: Q1?\nJoe: A1\n\n"
                "User: Q2?\nJoe: A2\n\nUser: Q3?",
                "<append>User: Q3?\nJoe: A3\n</append>",
            ]
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 2)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertEqual(saved.count("User: "), 3)
            for q in ("Q1?", "Q2?", "Q3?"):
                self.assertIn(q, saved)
            details = [
                call.args[1] for call in status.call_args_list
                if call.args[0] == "target_progress"
            ]
            self.assertTrue(any("pairs 2/3" in d for d in details))
            self.assertTrue(any("pairs 3/3" in d for d in details))
            self.assertIn(
                "worker_complete",
                [call.args[0] for call in status.call_args_list],
            )

    def test_worker_reaches_target_and_drops_over_target_saved_pairs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 3 complete pairs.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            responses = [
                "<append>User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n</append>",
                "<append>User: Q3?\nJoe: A3\n\nUser: Q4?\nJoe: A4\n</append>",
            ]
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response):
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 2)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertEqual(saved.count("User: "), 3)
            self.assertIn("Q3?", saved)
            self.assertNotIn("Q4?", saved)

    def test_worker_context_block_counts_only_train_pairs_for_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 3 complete pairs.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            responses = [
                "<append>prev:\nUser: Old?\nJoe: Overconfident.\n"
                "train:\nUser: New?\nJoe: Corrected.\n"
                "User: Follow-up?\nJoe: Answer.\n</append>",
                "<append>User: Plain?\nJoe: Answer.\n</append>",
            ]
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response):
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 2)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("prev:\nUser: Old?", saved)
            self.assertEqual(saved.count("User: "), 4)

    def test_worker_stops_incomplete_when_rounds_make_no_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 5 complete pairs.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content("<append>Not a complete corpus block.</append>")

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(len(calls), generate_dirty_data.MAX_INVALID_OUTPUT_ATTEMPTS)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("target_incomplete", states)
            self.assertFalse((root / "coding" / "dirty-data.txt").exists())

    def test_worker_stops_incomplete_at_target_request_cap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 5 complete pairs.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content(
                    f"<append>User: Q{len(calls)}?\nJoe: A{len(calls)}.\n</append>"
                )

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(generate_dirty_data, "MAX_TARGET_REQUESTS", 2), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(len(calls), 2)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertEqual(saved.count("User: "), 2)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("target_incomplete", states)


class BlockQuotaEnforcementTests(unittest.TestCase):
    def test_parse_block_quotas_reads_digits_and_word_numbers(self):
        brief = (
            "Create exactly 110 complete pairs: about 55 training pairs in "
            "multi-turn blocks. Use 15 multi-turn blocks with at most 4 "
            "training pairs each. Include exactly two correction blocks."
        )
        self.assertEqual(
            parse_block_quotas(brief),
            {"multi_turn": 15, "correction": 2},
        )
        self.assertEqual(parse_block_quotas("Create one greeting example."), {})
        self.assertEqual(parse_block_quotas(""), {})

    def test_worker_continues_until_block_quotas_are_saved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 3 complete pairs. Use 1 multi-turn block "
                "with prev:/train: context.",
                encoding="utf-8",
            )
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            responses = [
                "<append>User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n\n"
                "User: Q3?\nJoe: A3\n</append>",
                "<append>prev:\nUser: Earlier question?\nJoe: It always works.\n"
                "train:\nUser: New evidence?\nJoe: Corrected answer.\n</append>",
            ]
            calls = []
            prompts = []

            def response(prompt, on_content):
                calls.append(1)
                prompts.append(prompt)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 2)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("prev:", saved)
            self.assertIn("train:", saved)
            self.assertIn("Still missing: multi-turn blocks", prompts[1])
            details = [
                call.args[1] for call in status.call_args_list
                if call.args[0] == "worker_complete"
            ]
            self.assertTrue(
                any("multi-turn blocks 1/1" in d for d in details)
            )

    def test_worker_reports_quota_shortfall_at_request_cap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 3 complete pairs. Use 1 multi-turn block "
                "with prev:/train: context.",
                encoding="utf-8",
            )
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            responses = [
                "<append>User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n\n"
                "User: Q3?\nJoe: A3\n</append>",
                "<append>User: Q4?\nJoe: A4\n\nUser: Q5?\nJoe: A5\n\n"
                "User: Q6?\nJoe: A6\n</append>",
            ]
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(generate_dirty_data, "MAX_TARGET_REQUESTS", 2), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(len(calls), 2)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("target_incomplete", states)
            warnings = [
                call.args[1] for call in status.call_args_list
                if call.args[0] == "quota_warning"
            ]
            self.assertTrue(
                any("requested 1 multi-turn block but saved 0" in d
                    for d in warnings)
            )
            incomplete = [
                call.args[1] for call in status.call_args_list
                if call.args[0] == "target_incomplete"
            ]
            self.assertTrue(
                any("multi-turn blocks 0/1" in d for d in incomplete)
            )


class QuotaResumePromptAndLineCapTests(unittest.TestCase):
    def test_parser_tracks_correction_and_multi_turn_blocks_separately(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            correction = (
                "<append>prev:\nUser: Old claim?\nJoe: Wrong answer.\n"
                "train:\nUser: Evidence?\nJoe: Corrected.\n"
                "User: Follow-up?\nJoe: More.\n</append>"
            )
            general = (
                "<append>prev:\nUser: Earlier?\nJoe: Context.\n"
                "train:\nUser: Q1?\nJoe: A1\nUser: Q2?\nJoe: A2\n"
                "User: Q3?\nJoe: A3\n</append>"
            )
            with patch.object(generate_dirty_data, "print_status"):
                parser.feed(correction)
                parser.feed(general)
            self.assertEqual(parser.saved_correction_blocks, 1)
            self.assertEqual(parser.saved_multi_turn_blocks, 2)
            self.assertEqual(parser.saved_context_blocks, 2)
            self.assertEqual(parser.saved_pairs, 5)

    def test_worker_resumes_existing_context_blocks_as_quota_baseline(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expert = root / "coding"
            expert.mkdir()
            dirty = expert / "dirty-data.txt"
            dirty.write_text(
                "prev:\nUser: Old 1?\nJoe: Wrong 1.\ntrain:\n"
                "User: Fix 1?\nJoe: Correct 1.\n"
                "User: Follow 1?\nJoe: More 1.\n\n"
                "prev:\nUser: Old 2?\nJoe: Context 2.\ntrain:\n"
                "User: Q1?\nJoe: A1\nUser: Q2?\nJoe: A2\n"
                "User: Q3?\nJoe: A3\nUser: Q4?\nJoe: A4\n\n"
                "User: Unrelated plain?\nJoe: Ignored baseline.\n",
                encoding="utf-8",
            )
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 10 complete pairs. Use 3 multi-turn blocks. "
                "Include exactly 1 correction block.",
                encoding="utf-8",
            )
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            prompts = []

            def response(prompt, on_content):
                prompts.append(prompt)
                on_content(
                    "<append>prev:\nUser: Old 3?\nJoe: Context 3.\n"
                    "train:\nUser: N1?\nJoe: B1\nUser: N2?\nJoe: B2\n"
                    "User: N3?\nJoe: B3\nUser: N4?\nJoe: B4\n</append>"
                )

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(prompts), 1)
            details = [
                call.args[1] for call in status.call_args_list
                if call.args[0] == "target_progress"
            ]
            self.assertTrue(
                any("correction blocks 1/1" in d and
                    "multi-turn blocks 2/3" in d for d in details)
            )
            self.assertIn("Still missing: multi-turn blocks (1 more needed)",
                          prompts[0])
            self.assertNotIn("correction blocks (", prompts[0])
            self.assertIn("general multi-turn block(s)", prompts[0])
            self.assertIn("1 general multi-turn block(s)", prompts[0])
            saved = dirty.read_text(encoding="utf-8")
            self.assertIn("Old 1?", saved)
            self.assertIn("N4?", saved)
            self.assertEqual(saved.count("prev:"), 3)

    def test_target_reached_but_quota_missing_requests_only_missing_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 3 complete pairs. Use 2 multi-turn blocks. "
                "Include exactly 1 correction block.",
                encoding="utf-8",
            )
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            prompts = []
            responses = [
                "<append>User: Q1?\nJoe: A1\n\nUser: Q2?\nJoe: A2\n\n"
                "User: Q3?\nJoe: A3\n</append>",
                "<append>prev:\nUser: Old?\nJoe: Wrong.\ntrain:\n"
                "User: Evidence?\nJoe: Corrected.\n"
                "User: Follow-up?\nJoe: More.\n\n"
                "prev:\nUser: Context?\nJoe: Prior.\ntrain:\n"
                "User: Next?\nJoe: Answer.\n</append>",
            ]

            def response(prompt, on_content):
                prompts.append(prompt)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status"):
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(prompts), 2)
            second = prompts[1]
            self.assertIn("Still missing: correction blocks", second)
            self.assertIn("multi-turn blocks (2 more needed)", second)
            self.assertIn("pair target is already reached (0 pairs still needed)",
                          second)
            self.assertNotIn("more pairs are still needed", second)
            self.assertNotIn("ordinary one-turn", second)
            self.assertIn("ONLY the missing blocks", second)
            self.assertIn(
                "1 correction block(s): each starts with a standalone prev:",
                second,
            )
            self.assertIn("exactly 2 complete User:/Joe: training pairs",
                          second)
            self.assertIn("1 general multi-turn block(s)", second)
            self.assertIn("1 training pair(s) each", second)
            self.assertIn("do not generate any pairs outside the required blocks",
                          second)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertEqual(saved.count("prev:"), 2)

    def test_small_remaining_pair_budget_limits_blocks_and_plain_pairs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 10 complete pairs. Use 2 multi-turn blocks.",
                encoding="utf-8",
            )
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            prompts = []
            responses = [
                "<append>" + "\n\n".join(
                    f"User: Q{i}?\nJoe: A{i}" for i in range(1, 8)
                ) + "</append>",
                "<append>prev:\nUser: Old 1?\nJoe: C1.\ntrain:\n"
                "User: N1?\nJoe: B1\n\n"
                "prev:\nUser: Old 2?\nJoe: C2.\ntrain:\n"
                "User: N2?\nJoe: B2\n\n"
                "User: Plain?\nJoe: Final.\n</append>",
            ]

            def response(prompt, on_content):
                prompts.append(prompt)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status"):
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            second = prompts[1]
            self.assertIn("1 training pair(s) each", second)
            self.assertIn("exactly 3 new pair(s) in total", second)
            self.assertIn("2 pair(s) inside the blocks above", second)
            self.assertIn("plus 1 ordinary one-turn User:/Joe: pair(s)", second)
            self.assertIn("Do not add any extra pairs beyond 3", second)
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            import merge_dirty_data
            blocks = merge_dirty_data.parse_blocks(saved)
            self.assertEqual(sum(count_training_pairs(block) for block in blocks), 10)
            self.assertEqual(saved.count("prev:"), 2)

    def test_line_cap_does_not_discard_multi_turn_block_mid_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test", target_lines=4, hard_lines=6)
            stream = (
                "<append>prev:\nUser: Old?\nJoe: Wrong.\ntrain:\n"
                "User: Q1?\nJoe: A1\nUser: Q2?\nJoe: A2\n"
                "User: Q3?\nJoe: A3\n\n"
                "User: Partial?\nJoe: Cut"
            )
            with patch.object(generate_dirty_data, "print_status"):
                with self.assertRaises(AppendCutoff):
                    parser.feed(stream)
                parser.close_cutoff()
            self.assertEqual(parser.saved_blocks, 1)
            self.assertEqual(parser.saved_correction_blocks, 0)
            self.assertEqual(parser.saved_multi_turn_blocks, 1)
            self.assertEqual(parser.saved_pairs, 3)
            saved = dirty.read_text(encoding="utf-8")
            self.assertIn("train:", saved)
            self.assertIn("User: Q3?\nJoe: A3", saved)
            self.assertNotIn("Partial?", saved)


class ProgressLedgerTests(unittest.TestCase):
    def _run_target(self, root, brief, count, responses, extra_args=None):
        args = SimpleNamespace(model="test-model")
        if extra_args:
            args.__dict__.update(extra_args)
        runner = DirtyDataRunner(args, enter_queue=None)
        prompts = []

        def response(prompt, on_content):
            prompts.append(prompt)
            on_content(responses.pop(0))

        with patch.dict("os.environ", {}, clear=True), \
                patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                patch.object(generate_dirty_data, "MAX_TARGET_REQUESTS", count), \
                patch.object(runner, "request", side_effect=response), \
                patch.object(generate_dirty_data, "print_status") as status:
            completed = runner.generate_worker(
                brief, "coding", "/usr/bin/opencode"
            )
        return completed, prompts, status

    @staticmethod
    def _plain_responses(questions):
        return [
            "<append>" + "\n\n".join(
                f"User: {question}\nJoe: Answer {question}"
                for question in questions
            ) + "</append>"
        ]

    def test_target_run_resumes_plain_pairs_from_ledger_after_interruption(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 6 complete pairs.", encoding="utf-8")
            first_responses = [
                "<append>User: Q1?\nJoe: A1\n</append>",
                "<append>User: Q2?\nJoe: A2\n</append>",
            ]
            completed, prompts, _ = self._run_target(
                root, brief, 2, first_responses
            )
            self.assertFalse(completed)
            dirty = root / "coding" / "dirty-data.txt"
            ledger_path = root / "coding" / "dirty-data.progress.json"
            self.assertTrue(ledger_path.is_file())
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            entry = ledger["briefs"]["brief.md"]
            self.assertEqual(entry["plain_pairs"], 2)
            self.assertEqual(entry["pairs"], 2)
            self.assertEqual(entry["offset"], dirty.stat().st_size)
            self.assertEqual(len(entry["sha256"]), 64)
            self.assertEqual(list((root / "coding").glob(".*.tmp.*")), [])

            completed, prompts, _ = self._run_target(
                root, brief, 1,
                self._plain_responses(["Q3?", "Q4?", "Q5?", "Q6?"]),
            )
            self.assertTrue(completed)
            self.assertEqual(len(prompts), 1)
            self.assertIn("You already have 2 valid pairs saved", prompts[0])
            self.assertIn("4 more pairs are still needed", prompts[0])
            self.assertIn("Generate ONLY 4 new", prompts[0])
            saved = dirty.read_text(encoding="utf-8")
            self.assertEqual(saved.count("User: "), 6)
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger["briefs"]["brief.md"]["plain_pairs"], 6)
            self.assertEqual(ledger["briefs"]["brief.md"]["pairs"], 6)

    def test_ledger_keeps_briefs_separate_and_ignores_other_appends(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief_a = root / "brief_a.md"
            brief_b = root / "brief_b.md"
            brief_a.write_text("Create exactly 6 complete pairs.", encoding="utf-8")
            brief_b.write_text("Create exactly 2 complete pairs.", encoding="utf-8")
            # Brief A initial target is 6; force an incomplete 2-pair attempt.
            completed, prompts, _ = self._run_target(
                root, brief_a, 2,
                [
                    "<append>User: A1?\nJoe: Ans1\n</append>",
                    "<append>User: A2?\nJoe: Ans2\n</append>",
                ],
            )
            self.assertFalse(completed)
            completed, prompts_b, _ = self._run_target(
                root, brief_b, 1, self._plain_responses(["B1?", "B2?"])
            )
            self.assertTrue(completed)
            self.assertIn("Generate ONLY 2 new", prompts_b[0])
            self.assertIn("0 saved so far", prompts_b[0])

            ledger = json.loads(
                (root / "coding" / "dirty-data.progress.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(ledger["briefs"]["brief_a.md"]["plain_pairs"], 2)
            self.assertEqual(ledger["briefs"]["brief_b.md"]["plain_pairs"], 2)

            # Brief B's append must not invalidate A's prefix or count toward A.
            completed, prompts_a, _ = self._run_target(
                root, brief_a, 1,
                self._plain_responses(["A3?", "A4?", "A5?", "A6?"]),
            )
            self.assertTrue(completed)
            self.assertIn("You already have 2 valid pairs saved", prompts_a[0])
            self.assertIn("4 more pairs are still needed", prompts_a[0])
            ledger = json.loads(
                (root / "coding" / "dirty-data.progress.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(ledger["briefs"]["brief_a.md"]["plain_pairs"], 6)
            self.assertEqual(ledger["briefs"]["brief_b.md"]["plain_pairs"], 2)

    def test_ledger_ignores_stale_dirty_data_prefix(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 4 complete pairs.", encoding="utf-8")
            completed, _, _ = self._run_target(
                root, brief, 1,
                self._plain_responses(["Q1?", "Q2?"]),
            )
            self.assertFalse(completed)
            dirty = root / "coding" / "dirty-data.txt"
            dirty.write_text(
                dirty.read_text(encoding="utf-8").replace("Q1?", "Z1?"),
                encoding="utf-8",
            )
            self.assertIsNone(generate_dirty_data.load_brief_progress(
                dirty, "brief.md"
            ))
            completed, prompts, _ = self._run_target(
                root, brief, 1,
                self._plain_responses(["Q3?", "Q4?", "Q5?", "Q6?"]),
            )
            self.assertTrue(completed)
            self.assertIn("0 saved so far", prompts[0])
            self.assertIn("Generate ONLY 4 new", prompts[0])

    def test_fresh_progress_resets_brief_ledger(self):
        args = generate_dirty_data.build_parser().parse_args(
            ["--fresh-progress"]
        )
        self.assertTrue(args.fresh_progress)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 2 complete pairs.", encoding="utf-8")
            completed, _, _ = self._run_target(
                root, brief, 1, self._plain_responses(["Q1?", "Q2?"])
            )
            self.assertTrue(completed)
            completed, prompts, status = self._run_target(
                root, brief, 1, self._plain_responses(["Q3?", "Q4?"]),
                extra_args={"fresh_progress": True},
            )
            self.assertTrue(completed)
            self.assertIn("0 saved so far", prompts[0])
            self.assertIn("Generate ONLY 2 new", prompts[0])
            self.assertIn(
                "reset saved progress ledger",
                "\n".join(
                    call.args[1] for call in status.call_args_list
                    if call.args[0] == "target_progress"
                ),
            )
            ledger = json.loads(
                (root / "coding" / "dirty-data.progress.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(ledger["briefs"]["brief.md"]["plain_pairs"], 2)

    def test_ledger_records_context_block_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 2 complete pairs. Use 1 multi-turn block. "
                "Include exactly 1 correction block.",
                encoding="utf-8",
            )
            response = (
                "<append>prev:\nUser: Old claim?\nJoe: Wrong.\n"
                "train:\nUser: Evidence?\nJoe: Corrected.\n"
                "User: Follow-up?\nJoe: More.\n</append>"
            )
            completed, _, _ = self._run_target(
                root, brief, 1, [response]
            )
            self.assertTrue(completed)
            ledger = json.loads(
                (root / "coding" / "dirty-data.progress.json").read_text(
                    encoding="utf-8"
                )
            )
            entry = ledger["briefs"]["brief.md"]
            self.assertEqual(entry["pairs"], 2)
            self.assertEqual(entry["plain_pairs"], 0)
            self.assertEqual(entry["context_blocks"], 1)
            self.assertEqual(entry["multi_turn_blocks"], 1)
            self.assertEqual(entry["correction_blocks"], 1)


class MainExitCodeTests(unittest.TestCase):
    def _run_main(self, results, extra_argv=None):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            brief = root / "brief.md"
            brief.write_text("Create exactly 2 complete pairs.", encoding="utf-8")
            pending = list(results)

            class FakeRunner:
                transport = "opencode"
                model = "test-model"
                qwen_auto_cap_applied = False

                def __init__(self, args, enter_queue):
                    pass

                def resolve_cli(self):
                    return "/usr/bin/opencode"

                def redact(self, text):
                    return text

                def generate_worker(self, brief_path, expert, cli_path):
                    return pending.pop(0)

            argv = ["generate_dirty_data.py", "--expert", "coding"]
            if extra_argv:
                argv.extend(extra_argv)
            with patch.object(generate_dirty_data.sys, "argv", argv), \
                    patch.object(generate_dirty_data, "load_local_env"), \
                    patch.object(
                        generate_dirty_data, "discover_targets",
                        return_value=[("coding", brief)],
                    ), \
                    patch.object(
                        generate_dirty_data, "DirtyDataRunner", FakeRunner
                    ), \
                    patch.object(
                        generate_dirty_data, "estimate_workers",
                        return_value=1,
                    ), \
                    patch.object(generate_dirty_data, "print_status") as status:
                code = generate_dirty_data.main()
            states = [call.args[0] for call in status.call_args_list]
            return code, states

    def test_main_returns_zero_only_when_all_briefs_complete(self):
        code, states = self._run_main([True])
        self.assertEqual(code, 0)
        self.assertIn("run_complete", states)

    def test_main_returns_nonzero_for_incomplete_or_failed_brief(self):
        code, states = self._run_main([False])
        self.assertEqual(code, 1)
        self.assertIn("run_incomplete", states)

    def test_main_dry_run_returns_zero(self):
        code, states = self._run_main([], extra_argv=["--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("dry_run_complete", states)

    def test_main_exit_codes_documented_in_help(self):
        help_text = generate_dirty_data.build_parser().format_help()
        self.assertIn("Exit status", help_text)
        self.assertIn("--fresh-progress", help_text)


class RobustGenerationSafetyTests(unittest.TestCase):
    def test_meta_narration_is_not_printed_or_saved_and_prior_block_survives(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            output = io.StringIO()
            meta = (
                "Should I keep generating correction and multi-turn blocks "
                "in this same compact shape for the rest of the batch?"
            )
            with patch("sys.stdout", output), \
                    patch.object(generate_dirty_data, "print_status"):
                parser.feed(meta + "\n")
                parser.feed(
                    "<append>User: Q1?\nJoe: A1\n" + meta + "\n\n"
                    "User: Q2?\nJoe: A2\n</append>"
                )
            self.assertNotIn(meta, output.getvalue())
            saved = dirty.read_text(encoding="utf-8")
            self.assertNotIn("Should I keep generating", saved)
            self.assertIn("User: Q1?\nJoe: A1", saved)
            self.assertIn("User: Q2?\nJoe: A2", saved)

    def test_chunk_split_meta_question_is_never_printed_or_saved(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            output = io.StringIO()
            with patch("sys.stdout", output), \
                    patch.object(generate_dirty_data, "print_status") as status:
                parser.feed("Shou")
                parser.feed("ld I keep generating blocks?\n")
                parser.feed(
                    "<append>User: Q1?\nJoe: A1\nShould I stop?\n\n"
                    "User: Q2?\nJoe: A2\n</append>"
                )
            self.assertEqual(output.getvalue(), "")
            saved = dirty.read_text(encoding="utf-8")
            self.assertNotIn("Should I", saved)
            self.assertIn("User: Q1?\nJoe: A1", saved)
            self.assertIn("User: Q2?\nJoe: A2", saved)
            for call in status.call_args_list:
                self.assertNotIn("Should I", str(call))

    def test_prompt_and_agent_forbid_questions_and_meta_narration(self):
        prompt, _ = generate_dirty_data.build_generation_prompt(
            "coding",
            "Create one pair.",
            40,
            60,
            "Generate one pair.",
        )
        self.assertIn("Never ask questions", prompt)
        self.assertIn("meta commentary", prompt)
        self.assertIn("Never duplicate", prompt)
        agent_file = (
            Path(generate_dirty_data.REPO) / ".opencode" / "agents" / "dirty-data.md"
        )
        content = agent_file.read_text(encoding="utf-8")
        self.assertIn("Never ask questions about what to do", content)
        self.assertIn("Never write greetings, explanations, plans", content)

    def test_plain_pairs_without_blank_lines_are_split_and_capped(self):
        with tempfile.TemporaryDirectory() as temp:
            dirty = Path(temp) / "dirty-data.txt"
            parser = AppendParser(dirty, "test")
            parser.max_saved_pairs_total = 3
            pairs = "\n".join(
                f"User: Q{i}?\nJoe: A{i}" for i in range(1, 11)
            )
            with patch.object(generate_dirty_data, "print_status") as status:
                parser.feed("<append>" + pairs + "\n</append>")
            self.assertEqual(parser.saved_blocks, 3)
            self.assertEqual(parser.saved_pairs, 3)
            saving = [
                call.args[1] for call in status.call_args_list
                if call.args[0] == "saving_append"
            ][-1]
            self.assertIn("3 blocks/3 pairs saved", saving)
            saved = dirty.read_text(encoding="utf-8")
            self.assertEqual(saved.count("User: "), 3)
            self.assertNotIn("Q4?", saved)

    def test_dedupes_existing_and_in_response_questions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expert = root / "coding"
            expert.mkdir()
            dirty = expert / "dirty-data.txt"
            dirty.write_text("User: Existing?\nJoe: Old answer.\n\n", encoding="utf-8")
            brief = root / "brief.md"
            brief.write_text("Create exactly 3 complete pairs.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            responses = [
                "<append>User: Existing?\nJoe: Duplicate existing.\n\n"
                "User: New one?\nJoe: Answer one.\n\n"
                "User: New one?\nJoe: Duplicate within.\n\n"
                "User: New two?\nJoe: Answer two.\n</append>",
                "<append>User: New three?\nJoe: Answer three.\n</append>",
            ]
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status"):
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(calls), 2)
            saved = dirty.read_text(encoding="utf-8")
            self.assertEqual(saved.count("User: Existing?"), 1)
            self.assertEqual(saved.count("User: New one?"), 1)
            self.assertIn("Answer one.", saved)
            self.assertNotIn("Duplicate within.", saved)
            self.assertIn("Answer two.", saved)
            self.assertIn("New three?", saved)

    def test_retry_uses_smaller_exact_batch_and_caps_dumped_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "coding").mkdir()
            brief = root / "brief.md"
            brief.write_text("Create exactly 6 complete pairs.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            prompts = []
            responses = [
                "<append>Not a valid block.</append>",
                "<append>" + "\n\n".join(
                    f"User: Q{i}?\nJoe: A{i}" for i in range(1, 7)
                ) + "</append>",
                "<append>" + "\n\n".join(
                    f"User: Q{i}?\nJoe: A{i}" for i in range(7, 10)
                ) + "</append>",
            ]

            def response(prompt, on_content):
                prompts.append(prompt)
                on_content(responses.pop(0))

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status"):
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertTrue(completed)
            self.assertEqual(len(prompts), 3)
            self.assertIn("Generate ONLY 3 new", prompts[1])
            self.assertNotIn("Generate ONLY 6 new", prompts[1])
            saved = (root / "coding" / "dirty-data.txt").read_text(
                encoding="utf-8"
            )
            self.assertEqual(saved.count("User: "), 6)
            self.assertNotIn("Q4?", saved)
            self.assertIn("Q7?", saved)
            self.assertIn("Q9?", saved)

    def test_quota_plan_does_not_overrun_multi_turn_when_correction_shortfall_exceeds_capacity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expert = root / "coding"
            expert.mkdir()
            dirty = expert / "dirty-data.txt"
            dirty.write_text(
                "prev:\nUser: Prior?\nJoe: General.\n"
                "train:\nUser: Follow?\nJoe: Answer.\n\n",
                encoding="utf-8",
            )
            brief = root / "brief.md"
            brief.write_text(
                "Create exactly 2 complete pairs. Use 2 multi-turn blocks. "
                "Include exactly 2 correction blocks.",
                encoding="utf-8",
            )
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            prompts = []

            def response(prompt, on_content):
                prompts.append(prompt)
                on_content(
                    "<append>prev:\nUser: Wrong claim?\nJoe: Wrong.\n"
                    "train:\nUser: Evidence?\nJoe: Corrected.\n"
                    "User: Follow up?\nJoe: Extra.\n</append>"
                )

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "coding", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(len(prompts), 1)
            self.assertIn("1 correction block(s)", prompts[0])
            self.assertNotIn("2 correction block(s)", prompts[0])
            saved = dirty.read_text(encoding="utf-8")
            self.assertEqual(saved.count("prev:"), 2)
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("quota_warning", states)
            self.assertIn("target_incomplete", states)

    def test_context_classification_rejects_malformed_and_counts_corrections_as_multi(self):
        correction = [
            "prev:", "User: Old?", "Joe: Wrong.",
            "train:", "User: Fix?", "Joe: Right.",
            "User: Follow?", "Joe: More.",
        ]
        general = [
            "prev:", "User: Prior?", "Joe: Context.",
            "train:", "User: Q1?", "Joe: A1",
            "User: Q2?", "Joe: A2",
            "User: Q3?", "Joe: A3",
            "User: Q4?", "Joe: A4",
        ]
        self.assertEqual(
            generate_dirty_data.classify_context_block(correction), "correction"
        )
        self.assertEqual(
            generate_dirty_data.classify_context_block(general), "multi_turn"
        )
        self.assertIsNone(generate_dirty_data.classify_context_block(
            ["prev:", "User: Old?", "Joe: Wrong."]
        ))
        self.assertIsNone(generate_dirty_data.classify_context_block(
            ["User: Plain?", "Joe: Answer."]
        ))

    def test_no_model_loaded_stops_with_bounded_retries_and_no_partial_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expert = root / "greeting"
            expert.mkdir()
            brief = root / "brief.md"
            brief.write_text("Create one greeting example.", encoding="utf-8")
            runner = DirtyDataRunner(
                SimpleNamespace(model="test-model"), enter_queue=None
            )
            retry_queue = SimpleNamespace(
                wait_enter_or_seconds=lambda *a, **k: False
            )
            calls = []

            def response(_prompt, on_content):
                calls.append(1)
                on_content("<append>User: Partial?\nJoe: Cut")
                raise generate_dirty_data.ApiError(0, "No model loaded")

            with patch.dict("os.environ", {}, clear=True), \
                    patch.object(generate_dirty_data, "EXPERTS_DIR", root), \
                    patch.object(runner, "request", side_effect=response), \
                    patch.object(generate_dirty_data, "probe_internet"), \
                    patch.object(runner, "enter_queue", retry_queue), \
                    patch.object(generate_dirty_data, "print_status") as status:
                completed = runner.generate_worker(
                    brief, "greeting", "/usr/bin/opencode"
                )

            self.assertFalse(completed)
            self.assertEqual(
                len(calls), generate_dirty_data.MAX_MODEL_LOAD_RETRIES + 1
            )
            states = [call.args[0] for call in status.call_args_list]
            self.assertIn("model_unavailable", states)
            self.assertIn("worker_stopped", states)
            self.assertFalse((expert / "dirty-data.txt").exists())


if __name__ == "__main__":
    unittest.main()
