from training_cli import render_markdown_terminal


SAMPLE = """# Markdown demo

**Bold**, *italic*, and `inline code`.

```python
print("hello")
```
Text after the code block.
"""

print(render_markdown_terminal(SAMPLE))
