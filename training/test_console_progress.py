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

    def test_footer_reserves_and_restores_terminal_rows(self):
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
        self.assertIn("\033[1;8r\033[8;1H", output)
        self.assertIn("\033[9;1H", output)
        self.assertIn("\033[r", output)


if __name__ == "__main__":
    unittest.main()
