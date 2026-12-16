import os
import shutil
import sys


class TrainingConsole:
    """A responsive single-line training status display.

    The status line is redrawn in place with carriage return/erase-line, and
    all log/sample lines are emitted through this console so the status is
    cleared before writing. This avoids scroll-region/cursor-save quirks that
    duplicate or interleave text in some terminals (notably Termux).
    """

    def __init__(self, stream=None):
        self.stream = stream or sys.stdout
        self.enabled = getattr(self.stream, "isatty", lambda: False)() and (
            os.environ.get("TERM") != "dumb"
        )
        self.last_detail = ""
        self._last_status = ""
        self._status_visible = False

    def _terminal_size(self):
        try:
            size = shutil.get_terminal_size()
            return max(20, size.columns), max(3, size.lines)
        except (AttributeError, OSError):
            return 80, 24

    def start(self):
        self._status_visible = False

    def clear_status(self):
        if self.enabled and self._status_visible:
            self.stream.write("\r\033[2K")
            self.stream.flush()
            self._status_visible = False

    def _redraw_status(self):
        if self.enabled and self._last_status:
            self.stream.write("\r\033[2K" + self._last_status)
            self.stream.flush()
            self._status_visible = True

    def write_line(self, text, file=None):
        """Emit a normal output line without corrupting the status line."""
        self.clear_status()
        print(text, file=file or self.stream, flush=True)
        self._redraw_status()

    def finish(self):
        self.clear_status()
        self._last_status = ""

    def format_sample(self, step, text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        user = None
        joe = None
        unlabeled = []

        for line in lines:
            if line.startswith("User:"):
                user = line[len("User:"):].strip().strip("\"")
            elif line.startswith("Joe:"):
                joe = line[len("Joe:"):].strip().strip("\"")
            else:
                unlabeled.append(line)

        if user is None:
            user = unlabeled[0] if unlabeled else ""
        if joe is None:
            rest = unlabeled[1:] if (unlabeled and user == unlabeled[0]) else unlabeled
            joe = rest[0].strip().strip("\"") if rest else ""

        result = [f"Sample at step {step}:",
                  f'    User: "{user}"',
                  f'    Joe: "{joe}"']
        return "\n".join(result)

    def print_sample(self, step, text):
        block = self.format_sample(step, text)
        self.clear_status()
        print(block, file=self.stream, flush=True)
        self._redraw_status()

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
        line = f"{prefix}{bar}{suffix} {detail}"
        self._last_status = line[:width]
        self._redraw_status()
