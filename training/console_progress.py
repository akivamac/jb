import os
import shutil
import sys


class TrainingConsole:
    """A responsive, pinned two-line training status display."""

    def __init__(self, stream=None):
        self.stream = stream or sys.stdout
        self.enabled = getattr(self.stream, "isatty", lambda: False)() and (
            os.environ.get("TERM") != "dumb"
        )
        self.last_detail = ""

    def format_sample(self, step, text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        user = None
        joe = None

        for line in lines:
            if line.startswith("User:"):
                user = line[len("User:"):].strip().strip("\"")
            elif line.startswith("Joe:"):
                joe = line[len("Joe:"):].strip().strip("\"")

        if user is None:
            user = lines[0] if lines else ""
        if joe is None:
            remaining = [line for line in lines if line != lines[0]]
            joe = remaining[0].strip().strip("\"") if remaining else ""

        result = [f"Sample at step {step}:",
                  f'    User: "{user}"',
                  f'    Joe: "{joe}"']
        return "\n".join(result)

    def print_sample(self, step, text):
        block = self.format_sample(step, text)
        print(block, file=self.stream, flush=True)

    def _terminal_width(self):
        try:
            return max(20, shutil.get_terminal_size().columns)
        except (AttributeError, OSError):
            return 80

    def update(self, step, total, loss=None, lr=None, steps_per_sec=None):
        pct = max(0.0, min(100.0, (step / total) * 100.0)) if total else 0.0
        details = []
        if loss is not None:
            details.append(f"Loss {loss:.4f}")
        if lr is not None:
            details.append(f"lr {lr:.2e}")
        if steps_per_sec is not None:
            details.append(f"{steps_per_sec:.2f} steps/s")
        detail = " • ".join(details)
        self.last_detail = detail

        if not self.enabled:
            return

        width = self._terminal_width()
        left = f"{step}/{total}"
        right = f"{pct:.0f}%"
        prefix = left + " "
        suffix = " " + right
        bar_width = max(8, width - len(prefix) - len(suffix))
        filled = int(round((pct / 100.0) * bar_width))
        bar = "[" + ("█" * filled) + ("░" * (bar_width - filled)) + "]"

        rows = max(2, shutil.get_terminal_size().lines)
        print(
            f"\033[s\033[{rows - 1};1H"
            f"\033[2K{prefix}{bar}{suffix}"
            f"\033[{rows};1H"
            f"\033[2K{detail}"
            "\033[u",
            end="",
            file=self.stream,
            flush=True,
        )
