import io
import os
import unittest
from unittest.mock import patch

from training.console_progress import TrainingConsole


class FakeTerminal(io.StringIO):
    def isatty(self):
        return True


class TrainingConsoleTests(unittest.TestCase):
    def test_format_sample_with_dialogue(self):
        console = TrainingConsole()
        formatted = console.format_sample(
            25,
            'User: "hi"\nJoe: "Hello there!"',
        )
        self.assertEqual(
            formatted,
            'Sample at step 25:\n'
            '    User: "hi"\n'
            '    Joe: "Hello there!"',
        )

    def test_format_sample_fallback(self):
        console = TrainingConsole()
        formatted = console.format_sample(3, "hello\nworld")
        self.assertIn('Sample at step 3:', formatted)
        self.assertIn('    User: "hello"', formatted)
        self.assertIn('    Joe: "world"', formatted)

    def test_format_sample_only_joe_does_not_leak_label_to_user(self):
        console = TrainingConsole()
        formatted = console.format_sample(84, "Joe: Happy birthday! Hope your day is")
        self.assertIn('    User: ""', formatted)
        self.assertIn('    Joe: "Happy birthday! Hope your day is"', formatted)

    def test_status_uses_inline_erase_without_scroll_regions(self):
        terminal = FakeTerminal()
        console = TrainingConsole(terminal)
        with patch.dict(os.environ, {"TERM": "xterm"}), patch(
            "training.console_progress.shutil.get_terminal_size",
            return_value=os.terminal_size((40, 10)),
        ):
            console.start()
            console.update(5, 10, loss=0.5, lr=0.001)
            console.finish()

        output = terminal.getvalue()
        self.assertIn("\r\033[2K", output)
        self.assertIn("5/10", output)
        self.assertIn("50%", output)
        self.assertNotIn("\033[1;8r", output)
        self.assertNotIn("\033[s", output)
        self.assertTrue(output.endswith("\r\033[2K"))

    def test_lines_and_samples_clear_and_redraw_status(self):
        terminal = FakeTerminal()
        console = TrainingConsole(terminal)
        with patch.dict(os.environ, {"TERM": "xterm"}), patch(
            "training.console_progress.shutil.get_terminal_size",
            return_value=os.terminal_size((60, 10)),
        ):
            console.start()
            console.update(5, 10, loss=0.5, lr=0.001)
            terminal.seek(0)
            terminal.truncate(0)
            console.print_sample(5, "User: hi\nJoe: hello")
            output = terminal.getvalue()
            self.assertIn("Sample at step 5:", output)
            self.assertIn('User: "hi"', output)
            self.assertIn("\r\033[2K", output)
            self.assertIn("5/10", output.split("Sample at step 5:", 1)[1].split("Joe:", 1)[1])
        console.finish()


if __name__ == "__main__":
    unittest.main()
