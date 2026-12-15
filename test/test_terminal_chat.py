import contextlib
import io
import json
import unittest
from unittest.mock import patch

import terminal_chat


class FakeResponse:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def __iter__(self):
        for event in self.events:
            yield ("data: " + json.dumps(event) + "\n\n").encode()


class TerminalChatTests(unittest.TestCase):
    def test_thinking_indicator_alternates_the_selected_shapes(self):
        thinking, logo = terminal_chat.ThinkingIndicator.FRAMES
        self.assertEqual(thinking.splitlines(), [
            "     .:.",
            "    :::::",
            "     .:.",
            "     .°:°.",
        ])
        self.assertEqual(logo.splitlines(), [
            "   •°•",
            " :: ::",
            "  •.•",
        ])

    def test_sse_reply_is_rendered_as_markdown(self):
        response = FakeResponse([
            {"char": "**Hello**"},
            {"done": True, "reply": "**Hello**"},
        ])
        output = io.StringIO()
        with patch("terminal_chat.urlopen", return_value=response):
            with contextlib.redirect_stdout(output):
                reply = terminal_chat.send_message("Hi", [])

        self.assertEqual(reply, "**Hello**")
        self.assertIn("\033[1mHello\033[0m", output.getvalue())

    def test_ctrl_c_during_reply_exits_cleanly(self):
        output = io.StringIO()
        with patch("builtins.input", return_value="Hi"), patch(
            "terminal_chat.send_message", side_effect=KeyboardInterrupt
        ), contextlib.redirect_stdout(output):
            terminal_chat.main()

        self.assertIn("Goodbye!", output.getvalue())


if __name__ == "__main__":
    unittest.main()
