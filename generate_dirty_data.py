#!/usr/bin/env python3
"""Generate expert candidate data through the official OpenCode CLI."""

import argparse
import json
import os
import re
import select
import shutil
import subprocess
import sys
import textwrap
import threading
import time

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platform
    fcntl = None
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from pathlib import Path
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib.request import urlopen


REPO = Path(__file__).resolve().parent
EXPERTS_DIR = REPO / "data" / "experts"
DEFAULT_MODEL = "opencode/big-pickle"
DEFAULT_FALLBACK_MODEL = "opencode/deepseek-v4.1-flash-free"
DEFAULT_TARGET_APPEND_LINES = 200
DEFAULT_HARD_APPEND_LINES = 260
MAX_INVALID_OUTPUT_ATTEMPTS = 3
MAX_API_ERROR_RETRIES = 5
NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")

_DIRTY_LOCKS = {}
_DIRTY_LOCKS_GUARD = threading.Lock()


def dirty_lock_for(path):
    """Return the shared lock for a resolved dirty-data output path."""
    key = Path(path).resolve()
    with _DIRTY_LOCKS_GUARD:
        lock = _DIRTY_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DIRTY_LOCKS[key] = lock
        return lock


def validate_expert_name(name, kind="expert"):
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise ValueError(f"invalid {kind} name: {name!r}")
    return name


def path_is_within(path, base):
    try:
        path = Path(path).resolve()
        base = Path(base).resolve()
        return path == base or base in path.parents
    except (OSError, ValueError):
        return False

USAGE_WAIT_SCHEDULE = [
    60,
    30 * 60,
    30 * 60,
] + [60 * 60] * 15 + [5 * 60 * 60] * 4

TRANSIENT_WAIT_SCHEDULE = [60, 5 * 60, 15 * 60, 30 * 60, 60 * 60]
LOCAL_ENV_FILE = REPO / ".env.local"
LOCAL_ENV_KEYS = {
    "OPENCODE_API_KEY",
    "OPENCODE_BASE_URL",
    "OPENCODE_MODEL",
    "OPENCODE_FALLBACK_MODEL",
    "OPENCODE_TRANSPORT",
}
LOCAL_ENV_VALUES = {}
STATUS_LABELS = {
    "api_error": "API error",
    "append_cutoff": "Append limit",
    "brief_discovery": "Briefs",
    "brief_selected": "Selected",
    "configuration_error": "Config error",
    "dry_run_complete": "Dry run",
    "invalid_output_retry": "Retrying",
    "internet_check": "Network",
    "internet_offline": "Offline",
    "internet_online": "Online",
    "no_internet": "Offline",
    "opencode_cli_ready": "CLI ready",
    "opening_request": "Starting",
    "model_fallback": "Model fallback",
    "retry_now": "Retrying",
    "retry_scheduled": "Retry",
    "run_complete": "Done",
    "saving_append": "Saved",
    "server_wait": "Server wait",
    "streaming": "Writing",
    "usage_wait": "Usage limit",
    "worker_complete": "Complete",
    "worker_ramping_down": "Workers",
    "worker_ramping_up": "Workers",
    "worker_stopped": "Stopped",
}
STATUS_ICONS = {
    "api_error": "❗",
    "append_cutoff": "✂️",
    "brief_discovery": "📋",
    "brief_selected": "📌",
    "configuration_error": "❌",
    "dry_run_complete": "🧪",
    "invalid_output_retry": "🔄",
    "internet_check": "🌐",
    "internet_offline": "❌",
    "internet_online": "✅",
    "no_internet": "❌",
    "opencode_cli_ready": "🤖",
    "opening_request": "🚀",
    "model_fallback": "🔀",
    "retry_now": "🔄",
    "retry_scheduled": "⏳",
    "run_complete": "✅",
    "run_incomplete": "⚠️",
    "saving_append": "💾",
    "server_wait": "⏳",
    "streaming": "✍️",
    "usage_wait": "⏳",
    "worker_complete": "✅",
    "worker_ramping_down": "⚙️",
    "worker_ramping_up": "⚙️",
    "worker_stopped": "❌",
}
STATUS_COLORS = {
    "api_error": "31",
    "configuration_error": "31",
    "no_internet": "31",
    "worker_stopped": "31",
    "dry_run_complete": "32",
    "run_complete": "32",
    "saving_append": "32",
    "worker_complete": "32",
    "append_cutoff": "33",
    "invalid_output_retry": "33",
    "retry_now": "33",
    "retry_scheduled": "33",
    "server_wait": "33",
    "usage_wait": "33",
    "worker_ramping_down": "33",
    "worker_ramping_up": "33",
    "model_fallback": "33",
    "internet_offline": "31",
    "internet_online": "32",
    "run_incomplete": "31",
}


class ApiError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def print_status(state, detail, indent=0):
    label = STATUS_LABELS.get(state, state.replace("_", " ").capitalize())
    icon = STATUS_ICONS.get(state, "ℹ️")
    timestamp = datetime.now().astimezone().strftime("%H:%M")
    is_terminal = sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
    use_color = is_terminal and not os.environ.get("NO_COLOR")
    indentation = "  " * indent
    prefix = f"{indentation}{timestamp}  "
    message = f"{icon} {label} | {detail}"
    if is_terminal:
        width = max(20, shutil.get_terminal_size((80, 24)).columns - 2)
        lines = textwrap.wrap(
            message,
            width=width,
            initial_indent=prefix,
            subsequent_indent=f"{indentation}  ",
            break_long_words=True,
            break_on_hyphens=False,
        )
    else:
        lines = [prefix + message]
    if use_color:
        color = STATUS_COLORS.get(state, "36")
        timestamp_prefix = f"{indentation}\033[2m{timestamp}\033[0m  "
        content_color = f"\033[1;{color}m"
        lines[0] = timestamp_prefix + content_color + lines[0][len(prefix):] + "\033[0m"
        for index in range(1, len(lines)):
            continuation = f"{indentation}  "
            lines[index] = (
                continuation + content_color
                + lines[index][len(continuation):] + "\033[0m"
            )
    print("\n".join(lines), flush=True)


def load_local_env(path=LOCAL_ENV_FILE, refresh=False):
    """Load supported settings from an ignored KEY=value file without overriding env."""
    if refresh:
        for key, previous_value in LOCAL_ENV_VALUES.items():
            if os.environ.get(key) == previous_value:
                os.environ.pop(key, None)
        LOCAL_ENV_VALUES.clear()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise ValueError(f"cannot read local secrets file {path}: {exc}") from exc

    for line_number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or key not in LOCAL_ENV_KEYS:
            raise ValueError(
                f"{path}:{line_number}: expected KEY=value for "
                f"{', '.join(sorted(LOCAL_ENV_KEYS))}"
            )
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if value and key not in os.environ:
            os.environ[key] = value
            LOCAL_ENV_VALUES[key] = value


def parse_resource_limit(value):
    if value is None:
        return None
    text = str(value).strip().lower()
    match = re.fullmatch(r"(?:([0-9]+(?:\.[0-9]+)?)\s*%?\s*(cpu|ram))?", text)
    if match and match.group(2):
        return float(match.group(1)), match.group(2)
    if text.isdigit():
        return float(text), "workers"
    raise argparse.ArgumentTypeError(
        f"invalid limit {value!r}; use N, 50% cpu, or 75% ram"
    )


def cpu_ram_snapshot():
    snapshot = {"cpu_pct": None, "ram_pct": None, "ram_total_gb": None,
                "ram_available_gb": None}
    try:
        mem = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                key, _, rest = line.partition(":")
                if rest:
                    mem[key] = int(rest.strip().split()[0])
        total_kb = mem.get("MemTotal", 0)
        available_kb = mem.get("MemAvailable", mem.get("MemFree", 0))
        if total_kb:
            snapshot["ram_total_gb"] = total_kb / 1024 / 1024
            snapshot["ram_available_gb"] = available_kb / 1024 / 1024
            snapshot["ram_pct"] = max(
                0.0, 100.0 * (total_kb - available_kb) / total_kb
            )
    except OSError:
        pass
    return snapshot


def probe_internet(indent=0):
    print_status("internet_check", "checking", indent)
    if shutil.which("ping"):
        try:
            result = subprocess.run(
                ["ping", "-c", "1", "-W", "3", "google.com"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            if result.returncode == 0:
                print_status("internet_online", "ping", indent + 1)
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        with urlopen("https://www.google.com/generate_204", timeout=5):
            print_status("internet_online", "HTTPS", indent + 1)
            return True
    except (TimeoutError, OSError):
        print_status("internet_offline", "no response", indent + 1)
        return False


class EnterRetryQueue:
    def __init__(self):
        self.queue = []
        self.lock = threading.Lock()
        self.running = True
        self.active_waits = {}
        self.thread = threading.Thread(target=self._read_stdin, daemon=True)
        self.thread.start()

    def _read_stdin(self):
        while self.running:
            try:
                ready, _, _ = select.select([sys.stdin], [], [], 0.25)
            except (OSError, ValueError):
                time.sleep(0.25)
                continue
            if ready:
                line = sys.stdin.readline()
                if line == "":
                    time.sleep(0.25)
                    continue
                with self.lock:
                    self.queue.append(line.strip())

    def commands(self):
        with self.lock:
            commands = list(self.queue)
            self.queue.clear()
        return commands

    def stop(self):
        self.running = False

    def interrupt_indent(self):
        with self.lock:
            return max(self.active_waits.values(), default=-1) + 1

    def wait_enter_or_seconds(self, seconds, reason, indent=0):
        thread_id = threading.get_ident()
        with self.lock:
            self.active_waits[thread_id] = indent
        try:
            end = time.monotonic() + seconds
            end_time = datetime.now(timezone.utc).timestamp() + seconds
            end_text = datetime.fromtimestamp(end_time).astimezone().strftime("%H:%M")
            print_status(
                "usage_wait" if "usage" in reason.lower() else "server_wait",
                f"{reason}; retry {end_text}. Press Enter to retry.",
                indent,
            )
            while self.running and time.monotonic() < end:
                commands = self.commands()
                if "" in commands:
                    print_status("retry_now", "retrying now", indent + 1)
                    return True
                time.sleep(0.1)
            if not self.running:
                return None
            print_status("retry_scheduled", "wait ended; retrying", indent + 1)
            return False
        finally:
            with self.lock:
                self.active_waits.pop(thread_id, None)


class AppendParser:
    def __init__(self, dirty_path, worker_name, target_lines=DEFAULT_TARGET_APPEND_LINES,
                 hard_lines=DEFAULT_HARD_APPEND_LINES):
        self.dirty_path = dirty_path
        self.worker_name = worker_name
        self.target_lines = target_lines
        self.hard_lines = hard_lines
        self.inside = False
        self.buffer = []
        self.pending_line = ""
        self.pending_tag = ""
        self.line_count = 0
        self.saved_lines = 0
        self.saved_blocks = 0
        self.discarded_blocks = 0
        self.dirty_lock = dirty_lock_for(dirty_path)
        self.outside_line_start = True

    def reset(self):
        """Clear in-progress append state (keeping cumulative saved stats)."""
        self.inside = False
        self.buffer = []
        self.pending_line = ""
        self.pending_tag = ""
        self.line_count = 0

    @staticmethod
    def complete_blocks(lines, final=True):
        blocks = []
        current = []
        state = "start"
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("User: ") and state in ("start", "continuation"):
                if state == "continuation" and current:
                    blocks.append(current)
                    current = []
                current = [stripped]
                state = "joe"
            elif stripped.startswith("Joe: ") and state == "joe":
                current.append(stripped)
                state = "continuation"
            elif state == "continuation":
                if not stripped:
                    blocks.append(current)
                    current = []
                    state = "start"
                else:
                    current.append(stripped)
            elif stripped:
                return blocks
        if final and state == "continuation" and current:
            blocks.append(current)
        return blocks

    def feed(self, text):
        combined = self.pending_tag + text
        self.pending_tag = ""
        while combined:
            positions = [
                (combined.find("<append>", 0), "<append>"),
                (combined.find("</append>", 0), "</append>"),
            ]
            matches = [(pos, tag) for pos, tag in positions if pos >= 0]
            if matches:
                pos, tag = min(matches, key=lambda item: item[0])
                before = combined[:pos]
                if before:
                    self._feed_content(before)
                if tag == "<append>":
                    # A new opening tag always starts a fresh append; discard
                    # any unclosed previous buffer instead of concatenating it.
                    self.inside = True
                    self.buffer = []
                    self.pending_line = ""
                    self.line_count = 0
                else:
                    if self.inside:
                        self._close_append(final=True)
                combined = combined[pos + len(tag):]
                continue

            partial = self._partial_tag_suffix(combined)
            if partial:
                safe = combined[:-len(partial)]
                if safe:
                    self._feed_content(safe)
                self.pending_tag = partial
                return
            self._feed_content(combined)
            return

    @staticmethod
    def _partial_tag_suffix(text):
        suffixes = ("<append>", "</append>", "<", "</", "<a", "</a")
        for length in range(min(len(text), 9), 0, -1):
            suffix = text[-length:]
            if any(tag.startswith(suffix) for tag in suffixes):
                return suffix
        return ""

    def _feed_content(self, text):
        if self.inside:
            self._append_text(text)
        elif text.strip():
            for line in text.splitlines(keepends=True):
                if self.outside_line_start:
                    print("      ", end="")
                print(line, end="", flush=True)
                self.outside_line_start = line.endswith(("\n", "\r"))

    def _append_text(self, text):
        parts = text.split("\n")
        if len(parts) == 1:
            self.pending_line += parts[0]
            return

        self.pending_line += parts[0]
        for index in range(1, len(parts)):
            self.line_count += 1
            self.buffer.append(self.pending_line.rstrip("\r\n"))
            self.pending_line = parts[index]
            if self.line_count == self.target_lines:
                print_status(
                    "streaming",
                    f"{self.worker_name} reached {self.target_lines} lines",
                )
            if self.line_count >= self.hard_lines:
                print_status(
                    "append_cutoff",
                    f"{self.worker_name} reached {self.hard_lines} lines",
                )
                raise AppendCutoff
        if parts and len(parts) == 1:
            self.pending_line += parts[0]

    def _append_blocks_atomic(self, blocks):
        text = "\n\n".join("\n".join(block) for block in blocks) + "\n\n"
        data = text.encode("utf-8")
        self.dirty_path.parent.mkdir(parents=True, exist_ok=True)
        with self.dirty_lock:
            fd = os.open(
                self.dirty_path,
                os.O_RDWR | os.O_CREAT | os.O_APPEND,
                0o644,
            )
            try:
                if fcntl is not None:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                size = os.fstat(fd).st_size
                if size and os.pread(fd, 1, size - 1) != b"\n":
                    data = b"\n" + data
                view = memoryview(data)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise OSError("short write appending dirty-data.txt")
                    view = view[written:]
                os.fsync(fd)
            finally:
                if fcntl is not None:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    except OSError:
                        pass
                os.close(fd)

    def _close_append(self, final=False):
        if final and self.pending_line:
            self.line_count += 1
            self.buffer.append(self.pending_line.rstrip("\r\n"))
        self.pending_line = ""
        lines = self.buffer
        blocks = self.complete_blocks(lines, final=final)
        discarded = len(lines) - sum(len(block) for block in blocks)
        if blocks:
            self._append_blocks_atomic(blocks)
            self.saved_blocks += len(blocks)
            self.saved_lines += sum(len(block) for block in blocks)
        if discarded:
            self.discarded_blocks += 1
        print_status(
            "saving_append",
            f"{self.worker_name}: {len(blocks)} blocks saved; "
            f"{discarded} incomplete lines skipped",
            3,
        )
        self.reset()

    def close_cutoff(self):
        if self.inside:
            self._close_append(final=False)


class AppendCutoff(Exception):
    pass


class DirtyDataRunner:
    def __init__(self, args, enter_queue):
        self.args = args
        self.enter_queue = enter_queue
        self.api_key = os.environ.get("OPENCODE_API_KEY", "").strip()
        self.model = args.model or os.environ.get("OPENCODE_MODEL", DEFAULT_MODEL)
        self.fallback_model = (
            getattr(args, "fallback_model", None)
            or os.environ.get("OPENCODE_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL)
        )
        self.transport = (
            getattr(args, "transport", None)
            or os.environ.get("OPENCODE_TRANSPORT", "").strip()
            or "opencode"
        )
        self.base_url = (
            getattr(args, "base_url", None)
            or os.environ.get("OPENCODE_BASE_URL", "").strip()
        ).rstrip("/")
        self.target_append_lines = getattr(args, "target_lines", DEFAULT_TARGET_APPEND_LINES)
        self.hard_append_lines = getattr(args, "hard_lines", DEFAULT_HARD_APPEND_LINES)
        self.cli_path = None
        self.usage_attempt = 0
        self.transient_attempt = 0

    def redact(self, text):
        return text.replace(self.api_key, "[REDACTED]") if self.api_key else text

    def refresh_credentials(self):
        load_local_env(refresh=True)
        self.api_key = os.environ.get("OPENCODE_API_KEY", "").strip()

    def resolve_cli(self):
        self.cli_path = shutil.which("opencode")
        if not self.cli_path:
            raise ApiError(
                0,
                "OpenCode CLI not found; install the official CLI and ensure `opencode` is on PATH",
            )
        print_status(
            "opencode_cli_ready",
            f"model={self.cli_model().replace('opencode/', '', 1)}",
        )
        return self.cli_path

    def cli_model(self):
        if "/" in self.model:
            return self.model
        return f"opencode/{self.model}"

    def switch_to_fallback_model(self, exc):
        unavailable = any(
            phrase in exc.detail.lower()
            for phrase in (
                "unknown model",
                "model not found",
                "model unavailable",
                "model is unavailable",
                "model not available",
                "unavailable model",
                "invalid model",
            )
        )
        fallback = self.fallback_model
        if not fallback:
            return False
        current = self.model if self.transport == "openai" else self.cli_model()
        fallback_cmp = fallback
        if self.transport != "openai" and "/" not in fallback_cmp:
            fallback_cmp = f"opencode/{fallback_cmp}"
        if not unavailable or current == fallback_cmp:
            return False
        previous = self.model
        self.model = fallback
        print_status(
            "model_fallback",
            f"{previous} unavailable; switching to {self.model}",
            4,
        )
        return True

    def request(self, prompt, on_content=None):
        if self.transport == "openai":
            return self.request_openai(prompt, on_content=on_content)
        return self.request_opencode(prompt, on_content=on_content)

    def request_openai(self, prompt, on_content=None):
        if not self.base_url:
            raise ApiError(0, "OPENCODE_BASE_URL is missing for openai transport")
        if not self.api_key:
            raise ApiError(0, "OPENCODE_API_KEY is missing for openai transport")
        url = self.base_url + "/chat/completions"
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            "temperature": 0.2,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib_request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=300) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        event = json.loads(chunk)
                    except ValueError:
                        continue
                    choices = event.get("choices") or []
                    if not choices:
                        # Some servers return error object
                        if isinstance(event.get("error"), dict):
                            msg = event["error"].get("message") or str(event["error"])
                            raise ApiError(resp.status, self.redact(msg))
                        continue
                    delta = (choices[0] or {}).get("delta") or {}
                    content = delta.get("content")
                    if content and on_content:
                        on_content(content)
            return {}
        except AppendCutoff:
            raise
        except urllib_error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ApiError(exc.code, self.redact(detail or str(exc))) from exc
        except urllib_error.URLError as exc:
            raise ApiError(0, f"OpenAI-compatible request failed: {exc}") from exc
        except OSError as exc:
            raise ApiError(0, f"OpenAI-compatible request failed: {exc}") from exc

    def request_opencode(self, prompt, on_content=None):
        if not self.cli_path:
            raise ApiError(0, "OpenCode CLI has not been resolved")
        command = [
            self.cli_path,
            "run",
            "--agent",
            "dirty-data",
            "--model",
            self.cli_model(),
            "--format",
            "json",
        ]
        try:
            process = subprocess.Popen(
                command,
                cwd=REPO,
                env=os.environ.copy(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            raise ApiError(0, f"Cannot start OpenCode CLI: {exc}") from exc

        stderr_tail = []

        def drain_stderr():
            if process.stderr is None:
                return
            for line in process.stderr:
                line = self.redact(line.rstrip())
                if line:
                    stderr_tail.append(line)
                    del stderr_tail[:-20]
                    print_status("opencode_cli", line)

        stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
        stderr_thread.start()
        try:
            if process.stdin is None or process.stdout is None:
                raise ApiError(0, "OpenCode CLI did not expose its input/output streams")
            process.stdin.write(prompt)
            process.stdin.close()
            cli_error = None
            for line in process.stdout:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    event = json.loads(stripped)
                except ValueError:
                    if on_content:
                        on_content(line)
                    continue
                if event.get("type") == "error":
                    error = event.get("error") or {}
                    cli_error = error.get("message", str(error)) if isinstance(error, dict) else str(error)
                    continue
                if event.get("type") == "text":
                    part = event.get("part") or {}
                    content = part.get("text") or event.get("text")
                    if content and on_content:
                        on_content(content)
            return_code = process.wait()
            stderr_thread.join(timeout=2)
            if cli_error or return_code:
                detail = cli_error or "\n".join(stderr_tail[-5:]) or \
                    f"OpenCode CLI exited with status {return_code}"
                raise ApiError(0, self.redact(detail))
            return {}
        except AppendCutoff:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            raise
        except OSError as exc:
            raise ApiError(0, f"OpenCode CLI I/O error: {exc}") from exc
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            stderr_thread.join(timeout=2)

    def retry_for_api_error(self, exc, expert, brief, indent=0):
        detail = self.redact(exc.detail)
        text = detail.lower()
        auth_error = any(
            word in text
            for word in ("unauthorized", "forbidden", "authentication", "api key",
                         "not connected", "expired", "invalid key")
        )
        print_status(
            "api_error",
            f"{expert} / {Path(brief).name} | "
            f"{exc.status or ('authentication' if auth_error else 'CLI')} | {detail}",
            indent,
        )
        usage = exc.status in (429, 402) or any(
            word in text for word in ("quota", "usage limit", "rate limit", "resource exhausted")
        )
        if usage:
            if self.usage_attempt < len(USAGE_WAIT_SCHEDULE):
                wait_seconds = USAGE_WAIT_SCHEDULE[self.usage_attempt]
            else:
                wait_seconds = 5 * 60 * 60
            self.usage_attempt += 1
            return "wait_usage", wait_seconds
        auth_error = any(
            word in text
            for word in ("unauthorized", "forbidden", "authentication", "api key",
                         "not connected", "expired", "invalid key")
        )
        if auth_error or exc.status in (401, 403):
            return "auth_wait", 60
        configuration_error = any(
            word in text
            for word in ("unknown model", "model not found", "invalid model", "unknown provider")
        )
        if configuration_error or exc.status in (400, 404):
            return "stop", 0
        transient = exc.status in (500, 502, 503, 529) or any(
            word in text
            for word in ("connection", "network", "timeout", "overloaded", "temporarily unavailable")
        )
        if transient:
            if self.transient_attempt < len(TRANSIENT_WAIT_SCHEDULE):
                wait_seconds = TRANSIENT_WAIT_SCHEDULE[self.transient_attempt]
            else:
                wait_seconds = 60 * 60
            self.transient_attempt += 1
            return "wait_server", wait_seconds
        return "stop", 0

    def generate_worker(self, brief_path, expert, cli_path):
        validate_expert_name(expert)
        expert_dir = (EXPERTS_DIR / expert).resolve()
        if not path_is_within(expert_dir, EXPERTS_DIR):
            raise ValueError(f"expert path escapes experts directory: {expert!r}")
        dirty_path = expert_dir / "dirty-data.txt"
        brief_text = brief_path.read_text(encoding="utf-8")
        parser = AppendParser(
            dirty_path,
            f"{expert}:{brief_path.name}",
            target_lines=self.target_append_lines,
            hard_lines=self.hard_append_lines,
        )
        attempts = 0
        invalid_attempts = 0
        api_retries = 0
        needs_retry = False
        while True:
            attempts += 1
            parser.reset()
            system_prompt = (
                f"You are creating candidates for the {expert} expert.\n\n"
                "Follow this training brief exactly:\n\n"
                f"{brief_text}\n\n"
                "Repository output rules (strict):\n"
                "- Output candidates only inside <append>...</append>.\n"
                "- Use exact corpus format: 'User: ...' then 'Joe: ...'.\n"
                "- Separate complete blocks with one blank line; no blank lines inside a block.\n"
                "- Start at the first `User:` line and end with the final `Joe:` line.\n"
                f"- Keep this append small: target <= {self.target_append_lines} lines; "
                f"hard stop before {self.hard_append_lines} lines (incomplete tail is discarded).\n"
                "- No extra prose, numbering, headings, or markdown fences inside append tags.\n"
                "- Never claim to write *_train.txt or create review verdicts.\n"
                "- If unsure, follow the brief literally; do not invent facts.\n"
                "- Finish the brief's deliverable for this batch, then end.\n"
            )
            model_label = self.model if self.transport == "openai" else self.cli_model().replace("opencode/", "", 1)
            mode_label = "openai API" if self.transport == "openai" else "dirty-data agent"
            print_status(
                "opening_request",
                f"{expert} / {brief_path.name} | {model_label} - {mode_label}",
                1,
            )
            user_instruction = (
                "The previous response contained no complete valid User/Joe block. "
                "Retry this brief and put the complete deliverable inside <append> tags."
                if needs_retry else
                "Complete this brief's deliverable now. Use another <append> block if "
                "needed, then end the response."
            )
            prompt = f"{system_prompt}\n\n{user_instruction}"
            try:
                print_status("streaming", f"{expert} / {brief_path.name}", 2)
                self.request(prompt, parser.feed)
                if parser.inside:
                    # An unclosed append is a truncated response; discard its
                    # buffered partial content instead of finalizing it.
                    parser.reset()
                if parser.saved_blocks == 0:
                    invalid_attempts += 1
                    if invalid_attempts >= MAX_INVALID_OUTPUT_ATTEMPTS:
                        print_status(
                            "worker_stopped",
                            f"{expert} / {brief_path.name} - no valid pair saved "
                            f"after {invalid_attempts} attempts; giving up",
                            3,
                        )
                        return False
                    needs_retry = True
                    print_status(
                        "invalid_output_retry",
                        f"{expert} / {brief_path.name} - attempt {attempts}; "
                        "no valid pair saved; retrying",
                        3,
                    )
                    continue
                print_status(
                    "worker_complete",
                    f"{expert} / {brief_path.name} - "
                    f"{parser.saved_blocks} blocks saved",
                    2,
                )
                return True
            except AppendCutoff:
                parser.close_cutoff()
                if parser.saved_blocks > 0:
                    print_status(
                        "worker_complete",
                        f"{expert} / {brief_path.name} - "
                        f"{parser.saved_blocks} blocks saved after append cutoff",
                        2,
                    )
                    return True
                print_status(
                    "worker_stopped",
                    f"{expert} / {brief_path.name} - append cutoff with no complete block",
                    3,
                )
                return False
            except ApiError as exc:
                parser.reset()
                if parser.saved_blocks > 0:
                    print_status(
                        "worker_complete",
                        f"{expert} / {brief_path.name} - "
                        f"{parser.saved_blocks} blocks saved before API error",
                        2,
                    )
                    return True
                api_retries += 1
                if api_retries > MAX_API_ERROR_RETRIES:
                    print_status(
                        "worker_stopped",
                        f"{expert} / {brief_path.name} - giving up after "
                        f"{MAX_API_ERROR_RETRIES} API error retries: {exc.detail}",
                        3,
                    )
                    return False
                detail = self.redact(exc.detail)
                if self.switch_to_fallback_model(exc):
                    print_status(
                        "api_error",
                        f"{expert} / {brief_path.name} - {detail}",
                        3,
                    )
                    continue
                action, wait_seconds = self.retry_for_api_error(
                    exc, expert, str(brief_path), indent=3
                )
                if action == "stop":
                    print_status(
                        "worker_stopped",
                        f"{expert} / {brief_path.name} - not retrying: {exc.detail}",
                        3,
                    )
                    return False
                if action == "auth_wait":
                    wait_seconds = 60
                probe_internet(indent=4)
                retry_now = self.enter_queue.wait_enter_or_seconds(
                    wait_seconds,
                    "usage limit" if action == "wait_usage" else
                    ("authentication error; update .env.local if the key changed"
                     if action == "auth_wait"
                     else "transient server error"),
                    indent=4,
                )
                if retry_now is None:
                    return False
                if action == "auth_wait":
                    try:
                        self.refresh_credentials()
                    except ValueError as reload_error:
                        print_status("configuration_error", str(reload_error), 4)
                        return False
                continue


def discover_targets(args):
    with (REPO / "data" / "experts.json").open("r", encoding="utf-8") as handle:
        registry = json.load(handle)

    known_experts = {item["name"] for item in registry["experts"]}
    enabled = {item["name"] for item in registry["experts"] if item.get("enabled")}
    selected_list = []
    for raw_name in args.expert:
        validate_expert_name(raw_name)
        if raw_name not in known_experts:
            raise ValueError(f"unknown expert: {raw_name}")
        if raw_name not in selected_list:
            selected_list.append(raw_name)
    selected_experts = set(selected_list)
    all_briefs = args.all_briefs
    targets = []

    def owner_experts(path):
        resolved = path.resolve()
        owners = []
        for name in sorted(known_experts):
            if not NAME_RE.fullmatch(name):
                continue
            base = (EXPERTS_DIR / name).resolve()
            if resolved == base or base in resolved.parents:
                owners.append(name)
        return owners

    if all_briefs:
        expert_names = sorted(selected_experts or enabled)
        for expert in expert_names:
            validate_expert_name(expert)
            expert_dir = (EXPERTS_DIR / expert).resolve()
            if not path_is_within(expert_dir, EXPERTS_DIR):
                raise ValueError(f"expert path escapes experts directory: {expert!r}")
            directory = expert_dir / "training_briefs"
            if not directory.is_dir():
                raise ValueError(f"missing brief directory: {EXPERTS_DIR / expert / 'training_briefs'}")
            for path in sorted(directory.iterdir()):
                if not path.is_file() or path.suffix.lower() not in (".txt", ".md"):
                    continue
                if not path_is_within(path, directory):
                    raise ValueError(f"brief path escapes brief directory: {path}")
                targets.append((expert, path.resolve()))
    for raw in args.brief:
        path = Path(raw)
        if not path.is_absolute():
            path = (REPO / path).resolve()
        else:
            path = path.resolve()
        if not path.is_file():
            raise ValueError(f"brief not found: {path}")
        owners = owner_experts(path)
        if len(selected_list) == 1:
            expert = selected_list[0]
            if owners and expert not in owners:
                raise ValueError(
                    f"brief path belongs to {owners[0]}, not {expert}: {path}"
                )
            if not owners:
                raise ValueError(
                    f"brief path must be inside data/experts/{expert}/: {path}"
                )
        elif len(owners) == 1:
            expert = owners[0]
            if selected_experts and expert not in selected_experts:
                raise ValueError(
                    f"brief path belongs to {expert}, not selected experts: {path}"
                )
        elif len(owners) > 1:
            raise ValueError(f"brief path matches multiple experts: {path}")
        else:
            raise ValueError(f"cannot determine expert from brief path: {path}")
        validate_expert_name(expert)
        if not path_is_within(path, EXPERTS_DIR / expert):
            raise ValueError(f"brief path escapes expert directory: {path}")
        targets.append((expert, path))

    unique = []
    seen = set()
    for expert, path in targets:
        key = (expert, path.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(key)
    if not unique:
        raise ValueError("no briefs selected")
    return unique


def estimate_workers(args):
    snapshot = cpu_ram_snapshot()
    cpu_limit = args.max_cpu_pct
    ram_limit = args.max_ram_pct
    requested = args.max_workers

    if isinstance(requested, tuple):
        value, kind = requested
        if kind == "cpu":
            cpu_limit = min(cpu_limit, value)
        elif kind == "ram":
            ram_limit = min(ram_limit, value)
        elif kind == "workers":
            return int(value)
    elif isinstance(requested, str) and requested.isdigit():
        return int(requested)

    usable = os.cpu_count() or 1
    cpu_workers = max(1, int(usable * cpu_limit / 100))
    ram_workers = 64
    if snapshot["ram_available_gb"]:
        ram_workers = max(
            1,
            int(snapshot["ram_available_gb"] * ram_limit / 100 / args.per_worker_ram_gb),
        )
    estimate = min(cpu_workers, ram_workers)
    return max(1, estimate)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", action="append", default=[], help="brief path; repeatable")
    parser.add_argument("--all-briefs", action="store_true")
    parser.add_argument("--expert", action="append", default=[], help="expert name; repeatable")
    parser.add_argument("--model", default=None,
                        help="model id (or set OPENCODE_MODEL); default: opencode/big-pickle")
    parser.add_argument("--fallback-model", default=None,
                        help="fallback model if primary unavailable (or OPENCODE_FALLBACK_MODEL)")
    parser.add_argument("--transport", default=None,
                        choices=["opencode", "openai"],
                        help="generator transport: opencode CLI (default) or openai-compatible HTTP")
    parser.add_argument("--base-url", default=None,
                        help="OpenAI-compatible base URL (e.g. https://host/v1) for --transport openai")
    parser.add_argument("--target-lines", type=int, default=DEFAULT_TARGET_APPEND_LINES,
                        help="target max lines per append (smaller is better for low-reasoning models)")
    parser.add_argument("--hard-lines", type=int, default=DEFAULT_HARD_APPEND_LINES,
                        help="hard stop line count per append")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-workers", default=None)
    parser.add_argument("--max-cpu-pct", type=float, default=85)
    parser.add_argument("--max-ram-pct", type=float, default=85)
    parser.add_argument("--per-worker-ram-gb", type=float, default=1.1)
    return parser


def main():
    args = build_parser().parse_args()
    try:
        load_local_env()
    except ValueError as exc:
        print_status("configuration_error", str(exc))
        return 2
    try:
        targets = discover_targets(args)
    except ValueError as exc:
        print_status("configuration_error", str(exc))
        return 2

    print_status("brief_discovery", f"{len(targets)} selected")
    for expert, brief in targets:
        print_status("brief_selected", f"{expert} / {brief.name}", 1)
    if args.dry_run:
        print_status("dry_run_complete", "no API requests or dirty-data writes made")
        return 0

    transport = (args.transport or os.environ.get("OPENCODE_TRANSPORT", "").strip() or "opencode")
    if transport == "openai":
        if not os.environ.get("OPENCODE_API_KEY", "").strip():
            print_status(
                "configuration_error",
                "OPENCODE_API_KEY is missing for openai transport; set it or use --transport opencode",
            )
            return 2
        if not (args.base_url or os.environ.get("OPENCODE_BASE_URL", "").strip()):
            print_status(
                "configuration_error",
                "OPENCODE_BASE_URL is missing; set --base-url or OPENCODE_BASE_URL for --transport openai",
            )
            return 2

    enter_queue = EnterRetryQueue()
    runner = DirtyDataRunner(args, enter_queue)
    cli_path = None
    if runner.transport == "opencode":
        try:
            cli_path = runner.resolve_cli()
        except ApiError as exc:
            print_status("worker_stopped", f"OpenCode CLI setup failed: {runner.redact(exc.detail)}")
            enter_queue.stop()
            return 2
    else:
        print_status("opencode_cli_ready", f"transport=openai model={runner.model} base={runner.base_url}")

    try:
        requested = parse_resource_limit(args.max_workers)
    except argparse.ArgumentTypeError as exc:
        print_status("configuration_error", str(exc))
        enter_queue.stop()
        return 2
    args.max_workers = requested
    worker_count = estimate_workers(args)
    print_status(
        "worker_ramping_up",
        f"{worker_count} active - CPU <={args.max_cpu_pct:g}% - "
        f"RAM <={args.max_ram_pct:g}%",
    )

    stop = threading.Event()

    def worker(target):
        if stop.is_set():
            return False
        expert, brief = target
        return runner.generate_worker(brief, expert, cli_path)

    executor_max = max(64, worker_count * 4)
    executor = ThreadPoolExecutor(max_workers=executor_max)
    futures = {executor.submit(worker, target): target for target in targets[:worker_count]}

    try:
        remaining = list(targets[worker_count:])
        completed_count = 0
        failed_count = 0
        while futures:
            commands = enter_queue.commands()
            for command in commands:
                if command in ("+", "add"):
                    worker_count += 1
                    print_status("worker_ramping_up", f"workers={worker_count}")
                elif command in ("-", "remove"):
                    worker_count = max(1, worker_count - 1)
                    print_status("worker_ramping_down", f"workers={worker_count}")
                elif command.startswith("max "):
                    try:
                        worker_count = max(1, int(command.split(maxsplit=1)[1]))
                        print_status("worker_ramping_up", f"workers={worker_count}")
                    except ValueError:
                        print_status("configuration_error", f"invalid command: {command}")
            if len(futures) < worker_count and remaining:
                target = remaining.pop(0)
                futures[executor.submit(worker, target)] = target

            done, _ = wait(list(futures), timeout=1, return_when=FIRST_COMPLETED)
            for future in done:
                target = futures.pop(future)
                try:
                    if future.result():
                        completed_count += 1
                    else:
                        failed_count += 1
                except Exception as exc:
                    failed_count += 1
                    expert, brief = target
                    print_status("worker_stopped", f"{expert} / {brief.name} - {exc}", 1)
                if remaining and len(futures) < worker_count:
                    target = remaining.pop(0)
                    futures[executor.submit(worker, target)] = target
        if failed_count:
            print_status(
                "run_incomplete",
                f"{completed_count}/{len(targets)} complete; {failed_count} failed",
            )
        else:
            print_status("run_complete", f"all {len(targets)} briefs complete")
    except KeyboardInterrupt:
        stop.set()
        print()
        print_status(
            "worker_stopped",
            "Ctrl+C received; stopping new work",
            enter_queue.interrupt_indent(),
        )
    finally:
        enter_queue.stop()
        executor.shutdown(wait=True, cancel_futures=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
