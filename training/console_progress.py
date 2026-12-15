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
        self._rows = None

    def _terminal_size(self):
        try:
            size = shutil.get_terminal_size()
            return max(20, size.columns), max(3, size.lines)
        except (AttributeError, OSError):
            return 80, 24

    def _prepare_terminal(self):
        _width, rows = self._terminal_size()
        if rows != self._rows:
            self.stream.write(f"\033[1;{rows - 2}r\033[{rows - 2};1H")
            self.stream.flush()
            self._rows = rows
        return rows

    def start(self):
        if self.enabled:
            self._prepare_terminal()

    def finish(self):
        if self.enabled and self._rows is not None:
            rows = self._rows
            self.stream.write(
                f"\033[r\033[{rows - 1};1H\033[2K"
                f"\033[{rows};1H\033[2K\033[{rows - 2};1H"
            )
            self.stream.flush()
            self._rows = None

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
            first = lines[0] if lines else ""
            remaining = [line for line in lines if line != first]
            joe = remaining[0].strip().strip("\"") if remaining else ""

        result = [f"Sample at step {step}:",
                  f'    User: "{user}"',
                  f'    Joe: "{joe}"']
        return "\n".join(result)

    def print_sample(self, step, text):
        block = self.format_sample(step, text)
        print(block, file=self.stream, flush=True)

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

        width, _ = self._terminal_size()
        left = f"{step}/{total}"
        right = f"{pct:.0f}%"
        prefix = left + " "
        suffix = " " + right
        bar_width = max(4, width - len(prefix) - len(suffix) - 2)
        filled = int(round((pct / 100.0) * bar_width))
        bar = "[" + ("█" * filled) + ("░" * (bar_width - filled)) + "]"

        rows = self._prepare_terminal()
        detail = detail[:width]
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
