import unittest

from console_progress import TrainingConsole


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


if __name__ == "__main__":
    unittest.main()
