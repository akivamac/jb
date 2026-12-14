import unittest

from training_cli import render_markdown_terminal


class MarkdownTerminalTests(unittest.TestCase):
    def test_bold_inline_code_and_list(self):
        rendered = render_markdown_terminal("# Title\n\n**Bold** and `code`\n\n- one\n- two")
        self.assertIn("Title", rendered)
        self.assertIn("Bold", rendered)
        self.assertIn("code", rendered)
        self.assertIn("• one", rendered)

    def test_closed_fence_does_not_consume_following_text(self):
        rendered = render_markdown_terminal("```python\nprint('hi')\n```\nAfter")
        self.assertIn("[python]", rendered)
        self.assertIn("    print('hi')", rendered)
        self.assertIn("After", rendered)


if __name__ == "__main__":
    unittest.main()
