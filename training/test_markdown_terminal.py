import curses
import unittest

from training_cli import render_markdown_terminal, wrap_styled_terminal_line


class MarkdownTerminalTests(unittest.TestCase):
    def test_bold_inline_code_and_list(self):
        rendered = render_markdown_terminal(
            "# Title\n\n**Bold**, *italic*, and `code`\n\n- one\n- two"
        )
        self.assertIn("Title", rendered)
        self.assertIn("Bold", rendered)
        self.assertIn("code", rendered)
        self.assertIn("• one", rendered)
        self.assertIn("\033[1mBold\033[0m", rendered)
        self.assertIn("\033[3mitalic\033[0m", rendered)
        self.assertIn("\033[36mcode\033[0m", rendered)

        segments = [
            segment
            for row in wrap_styled_terminal_line(rendered, 120)
            for segment in row
        ]
        self.assertTrue(any("Bold" in text and attr & curses.A_BOLD for text, attr in segments))
        self.assertTrue(any("italic" in text and attr & curses.A_UNDERLINE for text, attr in segments))

    def test_closed_fence_does_not_consume_following_text(self):
        rendered = render_markdown_terminal("```python\nprint('hi')\n```\nAfter")
        self.assertIn("[python]", rendered)
        self.assertIn("print('hi')", rendered)
        self.assertIn("After", rendered)


if __name__ == "__main__":
    unittest.main()
