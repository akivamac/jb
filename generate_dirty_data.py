#!/usr/bin/env python3
"""Generate expert candidate data through the official OpenCode CLI.

Exit status:
  0  all requested briefs completed successfully (or dry-run succeeded)
  1  one or more briefs failed, stopped early, or ended with an incomplete
     target/quota (or the run was interrupted)
  2  configuration or setup error
"""

import argparse
import hashlib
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
# Conservative estimate for a 4096-token context window: prompt + generated
# output stay within 3000 estimated tokens, leaving headroom for CLI/agent
# system instructions and framing.
DEFAULT_MAX_TOTAL_TOKENS = 3000
DEFAULT_MAX_PROMPT_TOKENS = 1800
DEFAULT_MAX_OUTPUT_TOKENS = 1200
# Empirically tuned for Qwen models with a 65536-token context window
# (e.g. lemonade/Qwen4-35B-A3B). Tests saved up to 71 valid pairs per run
# while actual context use (including CLI overhead and reasoning) stayed
# around 35k tokens, leaving about 30k tokens of headroom.
QWEN_TARGET_APPEND_LINES = 40
QWEN_HARD_APPEND_LINES = 60
QWEN_MAX_TOTAL_TOKENS = 10000
QWEN_MAX_PROMPT_TOKENS = 4000
QWEN_MAX_OUTPUT_TOKENS = 6000
ENV_MAX_TOTAL_TOKENS = "DIRTY_DATA_MAX_TOTAL_TOKENS"
ENV_MAX_PROMPT_TOKENS = "DIRTY_DATA_MAX_PROMPT_TOKENS"
ENV_MAX_OUTPUT_TOKENS = "DIRTY_DATA_MAX_OUTPUT_TOKENS"
ENV_TARGET_PAIRS = "DIRTY_DATA_TARGET_PAIRS"
ENV_FRESH_PROGRESS = "DIRTY_DATA_FRESH_PROGRESS"
PROGRESS_FILENAME = "dirty-data.progress.json"
PROGRESS_VERSION = 1
PROMPT_TRUNCATION_MARKER = "\n[... brief truncated to fit token budget ...]\n"
MAX_INVALID_OUTPUT_ATTEMPTS = 3
MAX_API_ERROR_RETRIES = 5
MAX_CONTEXT_OVERFLOW_RETRIES = 8
MAX_MODEL_LOAD_RETRIES = 2
MODEL_LOAD_WAIT_SECONDS = 30
MAX_TARGET_REQUESTS = 24
MAX_TARGET_ZERO_PROGRESS_ROUNDS = 3
MIN_CONTEXT_PROMPT_TOKENS = 320
MIN_CONTEXT_OUTPUT_TOKENS = 128
MIN_CONTEXT_TARGET_LINES = 4
MIN_CONTEXT_HARD_LINES = 8
CONTEXT_OVERFLOW_RE = re.compile(
    r"(?:context|prompt|input|token)[\w -]{0,24}"
    r"(?:limit|length|size|window|overflow)"
    r"|exceeds?\s+(?:the\s+)?available\s+context"
    r"|too many tokens"
    r"|prompt is too long"
    r"|input is too long"
    r"|context_length_exceeded",
    re.IGNORECASE,
)
MODEL_NOT_LOADED_RE = re.compile(
    r"\bno\s+model\s+(?:is\s+)?loaded\b"
    r"|\bmodel\s+(?:is\s+)?not\s+loaded\b"
    r"|\bmodel\s+isn't\s+loaded\b"
    r"|\bload\s+(?:a|the)\s+model\b",
    re.IGNORECASE,
)
META_NARRATION_RE = re.compile(
    r"\b(?:should|could|would|shall|may|can)\s+i\b[^?\n]{0,180}"
    r"\b(?:continue|keep|generate|produce|write|emit|add|stop|use|batch|"
    r"blocks?|pairs?|format|shape|response)\b"
    r"|\b(?:do|would)\s+you\s+(?:want|like)\b[^?\n]{0,180}"
    r"\b(?:continue|more|keep|generate|me to)\b"
    r"|\b(?:keep|continue)\s+(?:generating|producing|writing|emitting)\b"
    r"|\b(?:rest|remainder)\s+of\s+(?:the|this)\s+(?:batch|run|response)\b"
    r"|\b(?:let me know|tell me if)\b[^?\n]{0,120}"
    r"\b(?:continue|more|adjust|change|stop)\b"
    r"|\bI(?:'ll| will| can| am going to)\s+(?:now\s+)?"
    r"(?:generate|produce|write|emit|continue)\b",
    re.IGNORECASE,
)
OUTSIDE_QUESTION_RE = re.compile(
    r"^\s*(?:[*_#>`-]+|\d+[.)])?\s*"
    r"(?:should|could|would|shall|may|can|do|does|is|are|did)\s+"
    r"(?:i|we|you|this|that|the)\b.*\?\s*$",
    re.IGNORECASE,
)
META_QUESTION_RE = re.compile(
    r"\b(?:should|could|would|shall|may|can)\s+i\b[^?\n]{0,180}\?"
    r"|\b(?:do|would)\s+you\s+(?:want|like)\b[^?\n]{0,180}\?",
    re.IGNORECASE,
)
NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
TARGET_PAIRS_RE = re.compile(
    r"\bcreate\s+exactly\s+(\d+)\s+"
    r"(?:[A-Za-z0-9_/-]+\s+){0,3}pairs?\b",
    re.IGNORECASE,
)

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
    "auto_cap": "Auto cap",
    "brief_discovery": "Briefs",
    "brief_selected": "Selected",
    "configuration_error": "Config error",
    "context_overflow": "Context overflow",
    "dry_run_complete": "Dry run",
    "invalid_output_retry": "Retrying",
    "internet_check": "Network",
    "internet_offline": "Offline",
    "internet_online": "Online",
    "no_internet": "Offline",
    "opencode_cli_ready": "CLI ready",
    "opening_request": "Starting",
    "prompt_clamped": "Prompt clamped",
    "quota_warning": "Quota",
    "model_fallback": "Model fallback",
    "model_unavailable": "Model unavailable",
    "retry_now": "Retrying",
    "retry_scheduled": "Retry",
    "run_complete": "Done",
    "saving_append": "Saved",
    "server_wait": "Server wait",
    "speed": "Speed",
    "streaming": "Writing",
    "target_incomplete": "Target incomplete",
    "target_progress": "Target",
    "usage_wait": "Usage limit",
    "worker_complete": "Complete",
    "worker_ramping_down": "Workers",
    "worker_ramping_up": "Workers",
    "worker_stopped": "Stopped",
}
STATUS_ICONS = {
    "api_error": "❗",
    "append_cutoff": "✂️",
    "auto_cap": "🔒",
    "brief_discovery": "📋",
    "brief_selected": "📌",
    "configuration_error": "❌",
    "context_overflow": "⚠️",
    "dry_run_complete": "🧪",
    "invalid_output_retry": "🔄",
    "internet_check": "🌐",
    "internet_offline": "❌",
    "internet_online": "✅",
    "no_internet": "❌",
    "opencode_cli_ready": "🤖",
    "opening_request": "🚀",
    "prompt_clamped": "✂️",
    "quota_warning": "⚠️",
    "model_fallback": "🔀",
    "model_unavailable": "🔌",
    "retry_now": "🔄",
    "retry_scheduled": "⏳",
    "run_complete": "✅",
    "run_incomplete": "⚠️",
    "saving_append": "💾",
    "server_wait": "⏳",
    "speed": "⚡",
    "streaming": "✍️",
    "target_incomplete": "⚠️",
    "target_progress": "📊",
    "usage_wait": "⏳",
    "worker_complete": "✅",
    "worker_ramping_down": "⚙️",
    "worker_ramping_up": "⚙️",
    "worker_stopped": "❌",
}
STATUS_COLORS = {
    "api_error": "31",
    "auto_cap": "33",
    "configuration_error": "31",
    "context_overflow": "33",
    "no_internet": "31",
    "worker_stopped": "31",
    "dry_run_complete": "32",
    "run_complete": "32",
    "prompt_clamped": "33",
    "quota_warning": "33",
    "saving_append": "32",
    "target_incomplete": "31",
    "target_progress": "36",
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
    "model_unavailable": "33",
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


def estimate_tokens(text):
    """Return a lightweight conservative token estimate (ceil(chars / 4))."""
    if not text:
        return 0
    return (len(text) + 3) // 4


def positive_int(value):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(
            f"expected a positive integer, got {value!r}"
        )
    if number <= 0:
        raise argparse.ArgumentTypeError(
            f"expected a positive integer, got {value!r}"
        )
    return number


def parse_target_pairs(brief_text):
    """Parse a requested pair count such as 'Create exactly 110 complete pairs'."""
    if not brief_text:
        return None
    match = TARGET_PAIRS_RE.search(str(brief_text))
    if not match:
        return None
    count = int(match.group(1))
    return count if count > 0 else None


QUOTA_LABELS = {
    "correction": "correction blocks",
    "multi_turn": "multi-turn blocks",
}

QUOTA_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
}

QUOTA_PATTERNS = {
    "correction": r"\b(\d+|[a-z]+)\s+correction\s+blocks?\b",
    "multi_turn": r"\b(\d+|[a-z]+)\s+multi-turn\s+blocks?\b",
}


def parse_block_quotas(brief_text):
    """Parse requested correction/multi-turn block counts from a brief.

    Handles digits ('Use 15 multi-turn blocks') and spelled-out numbers
    ('Include exactly two correction blocks'). Returns a dict such as
    {'correction': 2, 'multi_turn': 15}; empty when the brief requests none.
    """
    quotas = {}
    text = str(brief_text or "")
    for key, pattern in QUOTA_PATTERNS.items():
        for match in re.finditer(pattern, text, re.IGNORECASE):
            token = match.group(1).lower()
            count = int(token) if token.isdigit() else QUOTA_NUMBER_WORDS.get(token)
            if count:
                quotas[key] = count
                break
    return quotas


def default_env_int(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return positive_int(raw)
    except argparse.ArgumentTypeError:
        return default


def is_qwen_model(model):
    """Return True when a model id contains qwen, case-insensitively."""
    return "qwen" in str(model or "").lower()


def budget_setting_with_source(args, attr, env_name, default):
    value = getattr(args, attr, None)
    if value is not None:
        return int(value), "cli"
    raw = os.environ.get(env_name, "").strip()
    if raw:
        try:
            return int(positive_int(raw)), "env"
        except argparse.ArgumentTypeError:
            pass
    return int(default), "default"


def budget_setting(args, attr, env_name, default):
    return budget_setting_with_source(args, attr, env_name, default)[0]


def is_context_overflow_error(detail):
    """Return True when an error message indicates a context/token overflow."""
    if not detail:
        return False
    return bool(CONTEXT_OVERFLOW_RE.search(str(detail))) or (
        "overflow" in str(detail).lower() and "context" in str(detail).lower()
    )


def shrink_context_request(prompt_budget, output_limit, target_lines, hard_lines):
    """Return reduced request limits after a context-overflow error."""
    def shrink(current, numerator, denominator, floor):
        current = int(current)
        if current <= floor:
            return current
        return max(floor, (current * numerator) // denominator)

    new_prompt = shrink(prompt_budget, 3, 4, MIN_CONTEXT_PROMPT_TOKENS)
    new_output = shrink(output_limit, 1, 2, MIN_CONTEXT_OUTPUT_TOKENS)
    new_target = shrink(target_lines, 1, 2, MIN_CONTEXT_TARGET_LINES)
    new_hard = shrink(hard_lines, 1, 2, MIN_CONTEXT_HARD_LINES)
    if new_hard < new_target + 2 and new_hard == int(hard_lines):
        # Low-line edge case: do not raise the limit above the user's value.
        pass
    else:
        new_hard = max(new_hard, new_target + 2)
    return new_prompt, new_output, new_target, new_hard


def truncate_text_to_chars(text, max_chars, marker=PROMPT_TRUNCATION_MARKER):
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    if len(marker) >= max_chars:
        return text[:max_chars]
    keep = max_chars - len(marker)
    return text[:keep].rstrip() + marker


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


def _block_context_markers(block):
    return [
        (index, line.lower())
        for index, line in enumerate(block)
        if line.lower().startswith(("prev:", "train:"))
    ]


def _valid_dialogue(lines, allow_start_joe=False, require_complete=True):
    """Validate dialogue turns using the same rules as merge_dirty_data.py."""
    if not lines:
        return False
    state = "start"
    turns = 0
    for line in lines:
        if line.lower().startswith(("prev:", "train:")):
            return False
        if line.startswith("User:"):
            if not line.startswith("User: ") or not line[6:].strip():
                return False
            if state not in ("start", "continuation"):
                return False
            state = "joe"
            turns += 1
        elif line.startswith("Joe:"):
            if not line.startswith("Joe: ") or not line[5:].strip():
                return False
            if state == "start" and allow_start_joe:
                state = "continuation"
                turns += 1
            elif state == "joe":
                state = "continuation"
                turns += 1
            else:
                return False
        elif state == "continuation":
            continue
        else:
            return False
    if require_complete:
        return state == "continuation" and turns >= 1
    return state in ("joe", "continuation") and turns >= 1


def valid_dirty_block(block):
    """Accept plain blocks and context-only prev:/train: blocks."""
    if not block:
        return False
    markers = _block_context_markers(block)
    if markers:
        if any(line not in ("prev:", "train:") for _, line in markers):
            return False
        if len(markers) != 2 or markers[0][1] != "prev:" or markers[1][1] != "train:":
            return False
        prev_index, train_index = markers[0][0], markers[1][0]
        if prev_index != 0:
            return False
        prev_lines = block[prev_index + 1:train_index]
        train_lines = block[train_index + 1:]
        if not prev_lines or not train_lines:
            return False
        if not _valid_dialogue(prev_lines, allow_start_joe=True, require_complete=False):
            return False
        return _valid_dialogue(train_lines, allow_start_joe=False, require_complete=True)
    return _valid_dialogue(block, allow_start_joe=False, require_complete=True)


def count_training_pairs(block):
    """Count User/Joe pairs that count toward the target (train: only if present)."""
    markers = _block_context_markers(block)
    if markers:
        if len(markers) != 2 or markers[1][1] != "train:":
            return 0
        target_lines = block[markers[1][0] + 1:]
    else:
        target_lines = block
    return sum(1 for line in target_lines if line.startswith("User: "))


def classify_context_block(block):
    """Classify a prev:/train: block using structural rules from briefs.

    Correction briefs define a correction block as a prev: context exchange
    followed by exactly two training pairs under train:. General multi-turn
    blocks use a different train pair count (typically 1, 3, or 4). Returns
    'correction', 'multi_turn', or None for malformed/non-context blocks.
    """
    if not block or block[0].strip().lower() != "prev:":
        return None
    markers = _block_context_markers(block)
    if (len(markers) != 2 or markers[0][0] != 0 or
            markers[0][1] != "prev:" or markers[1][1] != "train:"):
        return None
    if not valid_dirty_block(block):
        return None
    pairs = count_training_pairs(block)
    if pairs <= 0:
        return None
    if pairs == 2:
        return "correction"
    return "multi_turn"


def normalize_question_text(text):
    """Normalize whitespace in a User question for duplicate detection."""
    return re.sub(r"\s+", " ", str(text or "").strip())


def block_question_keys(block):
    """Return normalized training-question keys contained in one block."""
    markers = _block_context_markers(block)
    if markers and len(markers) == 2 and markers[1][1] == "train:":
        target_lines = block[markers[1][0] + 1:]
    else:
        target_lines = block
    return [
        normalize_question_text(line[6:])
        for line in target_lines
        if line.startswith("User: ") and line[6:].strip()
    ]


def trim_context_block(block, max_pairs):
    """Trim trailing train: pairs from a general context block."""
    if not block or max_pairs <= 0:
        return None
    markers = _block_context_markers(block)
    if len(markers) != 2 or markers[1][1] != "train:":
        return None
    train_index = markers[1][0]
    train_lines = block[train_index + 1:]
    pairs = []
    current = []
    for line in train_lines:
        if line.startswith("User: ") and current:
            pairs.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        pairs.append(current)
    if len(pairs) < max_pairs:
        return block
    kept = pairs[:max_pairs]
    if not kept:
        return None
    trimmed = list(block[:train_index + 1]) + [
        line for pair in kept for line in pair
    ]
    return trimmed if valid_dirty_block(trimmed) else None


def split_and_validate_blocks(lines, final=True):
    """Split an append stream into valid blocks, skipping malformed ones.

    Context blocks stay intact (one prev:/train: block may contain several
    train pairs). Plain consecutive User:/Joe: pairs without blank separators
    are split into one block per pair so a giant run cannot become a single
    uncapped block.
    """
    blocks = []
    current = []

    def flush(require_complete):
        nonlocal current
        if not current:
            return
        if valid_dirty_block(current):
            blocks.append(current)
        elif require_complete:
            pass
        current = []

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            flush(True)
            continue
        if line_is_meta_noise(stripped):
            flush(True)
            continue
        if current:
            current_is_context = current[0].strip().lower() == "prev:"
            starts_prev = stripped.lower() == "prev:"
            starts_user = stripped.startswith("User: ")
            has_dialogue = any(
                line.startswith(("User: ", "Joe: "))
                for line in current
            )
            if starts_prev or (
                not current_is_context and starts_user and has_dialogue
            ) or (
                not current_is_context and starts_user and
                not any(
                    line.startswith(("User: ", "Joe: ", "prev:", "train:"))
                    for line in current
                )
            ):
                flush(True)
        current.append(stripped)
    if current:
        # Preserve a trailing block only if it is actually complete/valid;
        # an incomplete tail (even on a cutoff) is still discarded.
        if valid_dirty_block(current):
            blocks.append(current)
    return blocks


def load_existing_blocks(dirty_path):
    """Return all valid blocks already saved in dirty-data.txt."""
    try:
        text = Path(dirty_path).read_text(encoding="utf-8")
    except OSError:
        return []
    return split_and_validate_blocks(text.splitlines(), final=True)


def load_existing_context_blocks(dirty_path):
    """Return valid prev:/train: blocks already saved in dirty-data.txt.

    Unrelated plain blocks and malformed blocks are ignored so a resumed target
    run only uses existing context blocks as quota baseline.
    """
    return [
        block for block in load_existing_blocks(dirty_path)
        if block and block[0].strip().lower() == "prev:"
    ]


def load_existing_question_keys(dirty_path):
    """Return normalized User questions from all valid existing blocks."""
    keys = set()
    for block in load_existing_blocks(dirty_path):
        keys.update(block_question_keys(block))
    return keys


def progress_ledger_path(dirty_path):
    """Return the per-expert sidecar progress ledger path."""
    return Path(dirty_path).parent / PROGRESS_FILENAME


def _empty_progress_ledger():
    return {"version": PROGRESS_VERSION, "briefs": {}}


def load_progress_ledger(dirty_path):
    path = progress_ledger_path(dirty_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty_progress_ledger()
    if not isinstance(data, dict):
        return _empty_progress_ledger()
    briefs = data.get("briefs")
    if not isinstance(briefs, dict):
        briefs = {}
    return {"version": PROGRESS_VERSION, "briefs": briefs}


def save_progress_ledger(dirty_path, ledger):
    """Atomically replace the sidecar ledger using a same-directory temp file."""
    path = progress_ledger_path(dirty_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(ledger, indent=2, sort_keys=True) + "\n"
    tmp = path.with_name(
        f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    )
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def _progress_count(entry, key):
    if not isinstance(entry, dict):
        return 0
    try:
        value = int(entry.get(key, 0))
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def _dirty_prefix_matches(dirty_path, offset, digest):
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        return False
    if not isinstance(digest, str) or not digest:
        return False
    try:
        with open(dirty_path, "rb") as handle:
            prefix = handle.read(offset)
    except OSError:
        prefix = b""
    if len(prefix) != offset:
        return False
    return hashlib.sha256(prefix).hexdigest() == digest


def load_brief_progress(dirty_path, brief_name):
    """Return a valid ledger entry for brief_name, or None if stale/absent."""
    ledger = load_progress_ledger(dirty_path)
    entry = ledger["briefs"].get(brief_name)
    if not isinstance(entry, dict):
        return None
    stored_name = entry.get("brief")
    if stored_name not in (None, brief_name):
        return None
    if not _dirty_prefix_matches(
        dirty_path, entry.get("offset"), entry.get("sha256")
    ):
        return None
    return entry


def reset_brief_progress(dirty_path, brief_name):
    """Remove one brief's ledger entry; returns True if an entry existed."""
    with dirty_lock_for(dirty_path):
        ledger = load_progress_ledger(dirty_path)
        existed = brief_name in ledger["briefs"]
        if existed:
            del ledger["briefs"][brief_name]
            save_progress_ledger(dirty_path, ledger)
        return existed


def update_brief_progress(dirty_path, brief_name, counts):
    """Atomically update one brief's counts and current dirty-data snapshot."""
    try:
        with open(dirty_path, "rb") as handle:
            data = handle.read()
    except OSError:
        data = b""
    entry = {
        "brief": brief_name,
        "offset": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "pairs": max(0, int(counts.get("pairs", 0))),
        "plain_pairs": max(0, int(counts.get("plain_pairs", 0))),
        "context_blocks": max(0, int(counts.get("context_blocks", 0))),
        "multi_turn_blocks": max(0, int(counts.get("multi_turn_blocks", 0))),
        "correction_blocks": max(0, int(counts.get("correction_blocks", 0))),
        "updated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z"),
    }
    with dirty_lock_for(dirty_path):
        ledger = load_progress_ledger(dirty_path)
        ledger["version"] = PROGRESS_VERSION
        ledger["briefs"][brief_name] = entry
        save_progress_ledger(dirty_path, ledger)
    return entry


def line_is_meta_noise(line):
    text = str(line or "").strip()
    if not text:
        return False
    if text.startswith(("User: ", "Joe: ", "prev:", "train:")):
        return False
    return bool(
        META_NARRATION_RE.search(text)
        or OUTSIDE_QUESTION_RE.fullmatch(text)
        or META_QUESTION_RE.search(text)
    )


def is_outside_noise_line(line):
    """Return True for stray meta narration/questions or unwrapped pairs."""
    text = str(line or "").strip()
    if not text:
        return False
    if line_is_meta_noise(text):
        return True
    if re.match(
        r"^(?:should|could|would|shall|may|can)\s+i\b",
        text,
        re.IGNORECASE,
    ):
        return True
    return text.startswith(("User: ", "Joe: ", "prev:", "train:"))


class AppendParser:
    def __init__(self, dirty_path, worker_name, target_lines=DEFAULT_TARGET_APPEND_LINES,
                 hard_lines=DEFAULT_HARD_APPEND_LINES, token_budget=None):
        self.dirty_path = dirty_path
        self.worker_name = worker_name
        self.target_lines = target_lines
        self.hard_lines = hard_lines
        self.token_budget = token_budget
        self.inside = False
        self.buffer = []
        self.pending_line = ""
        self.pending_tag = ""
        self.line_count = 0
        self.output_chars = 0
        self.saved_lines = 0
        self.saved_chars = 0
        self.saved_blocks = 0
        self.saved_pairs = 0
        self.saved_context_blocks = 0
        self.saved_correction_blocks = 0
        self.saved_multi_turn_blocks = 0
        self.saved_plain_blocks = 0
        self.saved_plain_pairs = 0
        self.baseline_correction_blocks = 0
        self.baseline_multi_turn_blocks = 0
        self.baseline_pairs = 0
        self.discarded_blocks = 0
        self.skipped_blocks = 0
        self.dirty_lock = dirty_lock_for(dirty_path)
        self.outside_line_start = True
        self.current_block_is_context = False
        self.current_block_lines = 0
        self.seen_question_keys = load_existing_question_keys(dirty_path)
        # Optional runner-enforced caps (all absolute totals, None = unlimited).
        self.max_saved_pairs_total = None
        self.max_total_multi_turn_blocks = None
        self.max_total_correction_blocks = None
        self.max_total_general_context_blocks = None
        self.max_general_context_pairs = None
        self.allow_plain_blocks = True
        self.on_blocks_saved = None

    @property
    def estimated_output_tokens(self):
        if not self.output_chars:
            return 0
        return (self.output_chars + 3) // 4

    def seed_existing_context_blocks(self, dirty_path=None):
        """Count existing prev:/train: blocks as resume baseline."""
        blocks = load_existing_context_blocks(dirty_path or self.dirty_path)
        self.baseline_correction_blocks = sum(
            1 for block in blocks if classify_context_block(block) == "correction"
        )
        self.baseline_multi_turn_blocks = len(blocks)
        self.baseline_pairs = sum(count_training_pairs(block) for block in blocks)
        self.seen_question_keys.update(
            load_existing_question_keys(dirty_path or self.dirty_path)
        )
        return (
            self.baseline_correction_blocks,
            self.baseline_multi_turn_blocks,
            self.baseline_pairs,
        )

    def reset(self):
        """Clear in-progress append state (keeping cumulative saved stats)."""
        self.inside = False
        self.buffer = []
        self.pending_line = ""
        self.pending_tag = ""
        self.line_count = 0
        self.output_chars = 0
        self.current_block_is_context = False
        self.current_block_lines = 0

    @staticmethod
    def complete_blocks(lines, final=True):
        return split_and_validate_blocks(list(lines), final=final)

    def feed(self, text):
        if not text:
            return
        if self.token_budget is not None:
            max_chars = max(0, int(self.token_budget) * 4)
            remaining_chars = max_chars - self.output_chars
            if remaining_chars <= 0:
                print_status(
                    "append_cutoff",
                    f"{self.worker_name} reached {self.token_budget} token budget",
                )
                raise AppendCutoff
            if len(text) > remaining_chars:
                allowed = text[:remaining_chars]
                self.output_chars += len(allowed)
                self._feed_text(allowed)
                print_status(
                    "append_cutoff",
                    f"{self.worker_name} reached {self.token_budget} token budget",
                )
                raise AppendCutoff
            self.output_chars += len(text)
        self._feed_text(text)

    def _feed_text(self, text):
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
                    self.current_block_is_context = False
                    self.current_block_lines = 0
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
            return
        # Never echo raw model output outside <append> wrappers: narration,
        # questions, plans, and chunk-split meta text must stay out of logs.
        return

    def _append_text(self, text):
        parts = text.split("\n")
        if len(parts) == 1:
            self.pending_line += parts[0]
            return

        self.pending_line += parts[0]
        for index in range(1, len(parts)):
            self.line_count += 1
            line = self.pending_line.rstrip("\r\n")
            self.buffer.append(line)
            self.pending_line = parts[index]
            stripped = line.strip()
            if stripped:
                if self.current_block_lines == 0:
                    self.current_block_is_context = (
                        stripped.lower() == "prev:"
                    )
                self.current_block_lines += 1
            else:
                self.current_block_is_context = False
                self.current_block_lines = 0
            if self.line_count == self.target_lines:
                print_status(
                    "streaming",
                    f"{self.worker_name} reached {self.target_lines} lines",
                )
            if self.line_count >= self.hard_lines:
                # Never slice a prev:/train: context block mid-stream; stop at
                # the blank separator that completes the block instead.
                at_block_boundary = not stripped
                if at_block_boundary or not self.current_block_is_context:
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
        return len(text)

    def _close_append(self, final=False):
        if final and self.pending_line:
            self.line_count += 1
            self.buffer.append(self.pending_line.rstrip("\r\n"))
        self.pending_line = ""
        lines = self.buffer
        all_blocks = self.complete_blocks(lines, final=final)
        nonblank_line_count = sum(1 for line in lines if line.strip())
        valid_line_count = sum(len(block) for block in all_blocks)
        incomplete_lines = max(0, nonblank_line_count - valid_line_count)
        accepted = []
        accepted_pairs = 0
        accepted_context = 0
        accepted_correction = 0
        accepted_general = 0
        accepted_plain_blocks = 0
        accepted_plain_pairs = 0
        local_seen = set()
        skipped = 0

        for block in all_blocks:
            if any(line_is_meta_noise(line) for line in block):
                skipped += 1
                continue
            is_context = block[0].strip().lower() == "prev:"
            cls = classify_context_block(block) if is_context else None
            pairs = count_training_pairs(block)
            if not is_context and not self.allow_plain_blocks:
                skipped += 1
                continue
            if is_context:
                total_multi = (
                    self.baseline_multi_turn_blocks
                    + self.saved_multi_turn_blocks
                    + accepted_context
                )
                if (self.max_total_multi_turn_blocks is not None and
                        total_multi + 1 > self.max_total_multi_turn_blocks):
                    skipped += 1
                    continue
                if cls == "correction":
                    total_correction = (
                        self.baseline_correction_blocks
                        + self.saved_correction_blocks
                        + accepted_correction
                    )
                    if (self.max_total_correction_blocks is not None and
                            total_correction + 1 >
                            self.max_total_correction_blocks):
                        skipped += 1
                        continue
                else:
                    total_general = (
                        (self.baseline_multi_turn_blocks -
                         self.baseline_correction_blocks)
                        + (self.saved_multi_turn_blocks -
                           self.saved_correction_blocks)
                        + accepted_general
                    )
                    if (self.max_total_general_context_blocks is not None and
                            total_general + 1 >
                            self.max_total_general_context_blocks):
                        skipped += 1
                        continue

            if self.max_saved_pairs_total is not None:
                available_pairs = max(
                    0,
                    self.max_saved_pairs_total
                    - self.saved_pairs
                    - accepted_pairs,
                )
            else:
                available_pairs = None

            if is_context:
                if cls == "correction":
                    if pairs != 2:
                        skipped += 1
                        continue
                    if available_pairs is not None and pairs > available_pairs:
                        skipped += 1
                        continue
                else:
                    max_block_pairs = 4
                    if self.max_general_context_pairs is not None:
                        max_block_pairs = min(
                            max_block_pairs, self.max_general_context_pairs
                        )
                    desired_pairs = min(pairs, max_block_pairs)
                    if available_pairs is not None:
                        desired_pairs = min(desired_pairs, available_pairs)
                    if desired_pairs == 2:
                        desired_pairs = 1
                    if desired_pairs < 1:
                        skipped += 1
                        continue
                    if desired_pairs < pairs:
                        trimmed = trim_context_block(block, desired_pairs)
                        if trimmed is None or classify_context_block(
                            trimmed
                        ) != "multi_turn":
                            skipped += 1
                            continue
                        block = trimmed
                        pairs = desired_pairs
            else:
                if pairs < 1:
                    skipped += 1
                    continue
                if available_pairs is not None and pairs > available_pairs:
                    skipped += 1
                    continue

            keys = block_question_keys(block)
            if (not keys or len(keys) != len(set(keys)) or
                    any(key in self.seen_question_keys or key in local_seen
                        for key in keys)):
                skipped += 1
                continue

            accepted.append(block)
            accepted_pairs += pairs
            local_seen.update(keys)
            if is_context:
                accepted_context += 1
                if cls == "correction":
                    accepted_correction += 1
                else:
                    accepted_general += 1
            else:
                accepted_plain_blocks += 1
                accepted_plain_pairs += pairs

        saved_line_count = sum(len(block) for block in accepted)
        if accepted:
            self.saved_chars += self._append_blocks_atomic(accepted)
            self.saved_blocks += len(accepted)
            self.saved_lines += saved_line_count
            self.saved_pairs += accepted_pairs
            self.saved_context_blocks += accepted_context
            self.saved_multi_turn_blocks += accepted_context
            self.saved_correction_blocks += accepted_correction
            self.saved_plain_blocks += accepted_plain_blocks
            self.saved_plain_pairs += accepted_plain_pairs
            self.seen_question_keys.update(local_seen)
            if self.on_blocks_saved is not None:
                try:
                    self.on_blocks_saved()
                except Exception as exc:  # pragma: no cover - sidecar best effort
                    print_status(
                        "target_progress",
                        f"{self.worker_name}: progress ledger update failed: {exc}",
                        3,
                    )
        if incomplete_lines:
            self.discarded_blocks += 1
        self.skipped_blocks += skipped
        detail = (
            f"{self.worker_name}: {len(accepted)} blocks/{accepted_pairs} pairs saved; "
            f"{incomplete_lines} incomplete lines skipped"
        )
        if skipped:
            detail += f"; {skipped} duplicate/surplus blocks skipped"
        print_status("saving_append", detail, 3)
        self.reset()

    def close_cutoff(self):
        if self.inside:
            self._close_append(final=False)


class AppendCutoff(Exception):
    pass


def build_generation_prompt(expert, brief_text, target_append_lines,
                            hard_append_lines, user_instruction,
                            max_prompt_tokens=None):
    def compose(active_brief):
        system_prompt = (
            f"You are creating candidates for the {expert} expert.\n\n"
            "Follow this training brief exactly:\n\n"
            f"{active_brief}\n\n"
            "Repository output rules (strict):\n"
            "- Output candidates only inside <append>...</append>.\n"
            "- Never ask questions, request confirmation, or write plans, progress notes, "
            "self-review, or meta commentary about generating blocks. Follow the brief "
            "and decide without asking the user.\n"
            "- No prose, greeting, explanation, numbering, heading, or markdown fence "
            "outside or inside append tags.\n"
            "- Use exact corpus format: 'User: ...' then 'Joe: ...'.\n"
            "- Separate complete blocks with one blank line; no blank lines inside a block.\n"
            "- Start at the first `User:` line and end with the final `Joe:` line.\n"
            f"- Keep this append small: target <= {target_append_lines} lines; "
            f"hard stop before {hard_append_lines} lines (incomplete tail is discarded).\n"
            "- Emit only complete requested blocks, never partial blocks or extra blocks/pairs "
            "beyond the stated budget. Never duplicate existing or already generated questions/pairs.\n"
            "- Never claim to write *_train.txt or create review verdicts.\n"
            "- If unsure, follow the brief literally; do not invent facts.\n"
            "- Finish the requested batch completely, then end.\n"
        )
        return f"{system_prompt}\n\n{user_instruction}"

    prompt = compose(brief_text)
    if max_prompt_tokens is None:
        return prompt, False
    max_chars = max(0, int(max_prompt_tokens) * 4)
    if len(prompt) <= max_chars:
        return prompt, False
    overhead = compose("")
    allowance = max_chars - len(overhead)
    active_brief = truncate_text_to_chars(brief_text, allowance)
    return compose(active_brief), True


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
        qwen = is_qwen_model(self.model)
        target_value = getattr(args, "target_lines", None)
        hard_value = getattr(args, "hard_lines", None)
        self.target_append_lines = (
            int(target_value)
            if target_value is not None
            else (QWEN_TARGET_APPEND_LINES if qwen else DEFAULT_TARGET_APPEND_LINES)
        )
        self.hard_append_lines = (
            int(hard_value)
            if hard_value is not None
            else (QWEN_HARD_APPEND_LINES if qwen else DEFAULT_HARD_APPEND_LINES)
        )
        total_default = QWEN_MAX_TOTAL_TOKENS if qwen else DEFAULT_MAX_TOTAL_TOKENS
        prompt_default = QWEN_MAX_PROMPT_TOKENS if qwen else DEFAULT_MAX_PROMPT_TOKENS
        output_default = QWEN_MAX_OUTPUT_TOKENS if qwen else DEFAULT_MAX_OUTPUT_TOKENS
        self.max_total_tokens, total_source = budget_setting_with_source(
            args, "max_total_tokens", ENV_MAX_TOTAL_TOKENS, total_default
        )
        self.max_prompt_tokens, prompt_source = budget_setting_with_source(
            args, "max_prompt_tokens", ENV_MAX_PROMPT_TOKENS, prompt_default
        )
        self.max_output_tokens, output_source = budget_setting_with_source(
            args, "max_output_tokens", ENV_MAX_OUTPUT_TOKENS, output_default
        )
        auto_fields = []
        if qwen:
            if target_value is None:
                auto_fields.append("target/hard lines")
            if total_source == "default":
                auto_fields.append("max-total-tokens")
            if prompt_source == "default":
                auto_fields.append("max-prompt-tokens")
            if output_source == "default":
                auto_fields.append("max-output-tokens")
        self.qwen_auto_cap_applied = bool(auto_fields)
        self.auto_cap_detail = (
            f"{self.model} - target/hard lines "
            f"{self.target_append_lines}/{self.hard_append_lines}; "
            f"max tokens total={self.max_total_tokens}, "
            f"prompt={self.max_prompt_tokens}, "
            f"output={self.max_output_tokens} "
            f"(auto: {', '.join(auto_fields)})"
        )
        target_value = getattr(args, "target_pairs", None)
        if target_value is not None:
            self.target_pairs_override = positive_int(target_value)
            self.target_pairs_source = "cli"
        else:
            raw_target = os.environ.get(ENV_TARGET_PAIRS, "").strip()
            self.target_pairs_override = None
            self.target_pairs_source = "default"
            if raw_target:
                try:
                    self.target_pairs_override = positive_int(raw_target)
                    self.target_pairs_source = "env"
                except argparse.ArgumentTypeError:
                    pass
        self.fresh_progress = bool(
            getattr(args, "fresh_progress", False)
        ) or os.environ.get(ENV_FRESH_PROGRESS, "").strip().lower() in (
            "1", "true", "yes", "on",
        )
        self.cli_path = None
        self.usage_attempt = 0
        self.transient_attempt = 0
        self.model_load_attempt = 0

    def resolve_target_pairs(self, brief_text):
        if self.target_pairs_override is not None:
            return self.target_pairs_override, self.target_pairs_source
        parsed = parse_target_pairs(brief_text)
        if parsed is not None:
            return parsed, "brief"
        return None, "none"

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
                    if not line_is_meta_noise(line):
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
        if MODEL_NOT_LOADED_RE.search(text):
            self.model_load_attempt += 1
            if self.model_load_attempt <= MAX_MODEL_LOAD_RETRIES:
                print_status(
                    "model_unavailable",
                    f"{expert} / {Path(brief).name} - no model loaded; bounded retry "
                    f"{self.model_load_attempt}/{MAX_MODEL_LOAD_RETRIES}",
                    indent,
                )
                return "wait_model", MODEL_LOAD_WAIT_SECONDS
            print_status(
                "model_unavailable",
                f"{expert} / {Path(brief).name} - no model loaded; retry cap "
                f"{MAX_MODEL_LOAD_RETRIES} reached",
                indent,
            )
            return "stop", 0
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
        target_pairs, target_source = self.resolve_target_pairs(brief_text)
        quotas = parse_block_quotas(brief_text)
        progress_enabled = bool(quotas or target_pairs is not None)
        brief_key = brief_path.name
        ledger_base = {}
        resume_plain_pairs = 0
        if progress_enabled:
            if self.fresh_progress:
                if reset_brief_progress(dirty_path, brief_key):
                    print_status(
                        "target_progress",
                        f"{expert} / {brief_path.name} - reset saved progress ledger",
                        2,
                    )
            else:
                ledger_entry = load_brief_progress(dirty_path, brief_key)
                if ledger_entry is not None:
                    ledger_base = ledger_entry
                    resume_plain_pairs = _progress_count(
                        ledger_entry, "plain_pairs"
                    )
        parser = AppendParser(
            dirty_path,
            f"{expert}:{brief_path.name}",
            target_lines=self.target_append_lines,
            hard_lines=self.hard_append_lines,
        )
        if progress_enabled:
            def sync_progress():
                update_brief_progress(
                    dirty_path,
                    brief_key,
                    {
                        "pairs": (
                            _progress_count(ledger_base, "pairs")
                            + parser.saved_pairs
                        ),
                        "plain_pairs": (
                            resume_plain_pairs + parser.saved_plain_pairs
                        ),
                        "context_blocks": (
                            _progress_count(ledger_base, "context_blocks")
                            + parser.saved_context_blocks
                        ),
                        "multi_turn_blocks": (
                            _progress_count(ledger_base, "multi_turn_blocks")
                            + parser.saved_multi_turn_blocks
                        ),
                        "correction_blocks": (
                            _progress_count(ledger_base, "correction_blocks")
                            + parser.saved_correction_blocks
                        ),
                    },
                )

            parser.on_blocks_saved = sync_progress
        if quotas or target_pairs is not None:
            existing_correction, existing_multi, existing_pairs = (
                parser.seed_existing_context_blocks()
            )
            if existing_multi:
                print_status(
                    "target_progress",
                    f"{expert} / {brief_path.name} - resuming with "
                    f"{existing_correction} correction / {existing_multi} "
                    f"multi-turn existing blocks ({existing_pairs} train pairs)",
                    2,
                )
            if resume_plain_pairs:
                print_status(
                    "target_progress",
                    f"{expert} / {brief_path.name} - resuming with "
                    f"{resume_plain_pairs} prior plain pair(s) from progress ledger",
                    2,
                )
        if target_pairs is not None:
            print_status(
                "target_progress",
                f"{expert} / {brief_path.name} - target {target_pairs} pairs ({target_source})",
                2,
            )
        attempts = 0
        invalid_attempts = 0
        api_retries = 0
        context_retries = 0
        target_requests = 0
        zero_progress_rounds = 0
        needs_retry = False
        retry_level = 0
        prompt_budget = min(self.max_total_tokens, self.max_prompt_tokens)
        output_limit = self.max_output_tokens
        target_lines = self.target_append_lines
        hard_lines = self.hard_append_lines

        def pairs_total():
            return (
                parser.saved_pairs
                + parser.baseline_pairs
                + resume_plain_pairs
            )

        def quota_saved_for(key):
            if key == "correction":
                return (parser.baseline_correction_blocks +
                        parser.saved_correction_blocks)
            return (parser.baseline_multi_turn_blocks +
                    parser.saved_multi_turn_blocks)

        def quota_missing_counts():
            correction_missing = (
                max(0, quotas["correction"] - quota_saved_for("correction"))
                if "correction" in quotas else 0
            )
            multi_missing = (
                max(0, quotas["multi_turn"] - quota_saved_for("multi_turn"))
                if "multi_turn" in quotas else 0
            )
            return correction_missing, multi_missing

        def missing_quota_counts():
            """Plan missing block counts without double-counting corrections.

            Correction blocks are included among multi-turn blocks per the
            briefs, so they consume one multi-turn slot each as well. Never
            plan more total context blocks than the remaining multi-turn quota.
            """
            correction_missing, multi_missing = quota_missing_counts()
            if "multi_turn" in quotas:
                total_new = multi_missing
                if "correction" in quotas:
                    correction_plan = min(correction_missing, total_new)
                    general_missing = max(0, total_new - correction_plan)
                else:
                    correction_plan = 0
                    general_missing = total_new
            elif "correction" in quotas:
                correction_plan = correction_missing
                general_missing = 0
            else:
                correction_plan = 0
                general_missing = 0
            return correction_plan, general_missing, multi_missing

        def build_plan(retry_level_value):
            """Compute one request's exact block and pair budget."""
            correction_missing, multi_missing = quota_missing_counts()
            correction_plan, general_blocks, _ = missing_quota_counts()
            quotas_missing = bool(quotas) and not quotas_satisfied()
            remaining = (
                max(0, target_pairs - pairs_total())
                if target_pairs is not None else None
            )
            if target_pairs is None and not quotas_missing:
                return None
            corr_pairs = correction_plan * 2
            gen_plan = []
            plain_budget = 0
            target_reached = False
            under_min = False
            if quotas_missing:
                if target_pairs is None:
                    gen_plan = [4] * general_blocks
                    pair_budget = corr_pairs + sum(gen_plan)
                else:
                    min_cost = corr_pairs + general_blocks
                    if remaining <= 0:
                        gen_plan = [1] * general_blocks
                        pair_budget = corr_pairs + general_blocks
                        target_reached = True
                    elif remaining < min_cost:
                        gen_plan = [1] * general_blocks
                        pair_budget = min_cost
                        under_min = True
                    else:
                        max_cost = corr_pairs + general_blocks * 4
                        if remaining >= max_cost:
                            gen_plan = [4] * general_blocks
                            plain_budget = remaining - max_cost
                        else:
                            gen_plan = [1] * general_blocks
                            leftover = remaining - min_cost
                            for index in range(len(gen_plan)):
                                if leftover >= 2:
                                    gen_plan[index] = 3
                                    leftover -= 2
                            for index in range(len(gen_plan)):
                                if gen_plan[index] == 3 and leftover >= 1:
                                    gen_plan[index] = 4
                                    leftover -= 1
                            plain_budget = leftover
                        pair_budget = corr_pairs + sum(gen_plan) + plain_budget
            else:
                correction_plan = 0
                general_blocks = 0
                corr_pairs = 0
                gen_plan = []
                if target_pairs is None:
                    return None
                plain_budget = remaining
                pair_budget = remaining
                target_reached = remaining == 0

            if (retry_level_value > 0 and pair_budget > 1 and
                    not target_reached and not under_min):
                scaled = max(
                    1, pair_budget // (2 ** min(retry_level_value, 2))
                )
                if scaled < pair_budget:
                    pair_budget = scaled
                    if correction_plan:
                        max_corr = max(1, pair_budget // 2)
                        if pair_budget < 2:
                            max_corr = 1
                            pair_budget = 2
                        correction_plan = min(correction_plan, max_corr)
                        corr_pairs = correction_plan * 2
                    leftover = max(0, pair_budget - corr_pairs)
                    if general_blocks:
                        general_blocks = min(general_blocks, leftover)
                        gen_plan = [1] * general_blocks
                        leftover -= general_blocks
                        for index in range(len(gen_plan)):
                            if leftover >= 2:
                                gen_plan[index] = 3
                                leftover -= 2
                        for index in range(len(gen_plan)):
                            if gen_plan[index] == 3 and leftover >= 1:
                                gen_plan[index] = 4
                                leftover -= 1
                        plain_budget = leftover
                    else:
                        plain_budget = leftover
                    pair_budget = corr_pairs + sum(gen_plan) + plain_budget

            context_blocks = correction_plan + general_blocks
            return {
                "correction_missing": correction_missing,
                "multi_missing": multi_missing,
                "correction_plan": correction_plan,
                "general_blocks": general_blocks,
                "gen_plan": gen_plan,
                "plain_budget": plain_budget,
                "pair_budget": pair_budget,
                "remaining": remaining,
                "target_reached": target_reached,
                "under_min": under_min,
                "quotas_missing": quotas_missing,
                "context_blocks": context_blocks,
                "max_general_pairs": max(gen_plan) if gen_plan else None,
            }

        def stop_worker(detail, indent=3):
            if quotas:
                detail = f"{detail}; {quota_status_text()}"
            shortfalls = [
                (key, quota_saved_for(key), requested)
                for key, requested in quotas.items()
                if quota_saved_for(key) < requested
            ]
            if shortfalls:
                def label_for(key, count):
                    text = QUOTA_LABELS[key]
                    return text[:-1] if count == 1 else text

                warning = "; ".join(
                    f"requested {requested} {label_for(key, requested)} "
                    f"but saved {saved}"
                    for key, saved, requested in shortfalls
                )
                print_status(
                    "quota_warning",
                    f"{expert} / {brief_path.name} - {warning}; "
                    "consider rerunning or adjusting the brief",
                    indent,
                )
            if target_pairs is not None:
                print_status("target_incomplete", detail, indent)
            else:
                print_status("worker_stopped", detail, indent)
            return False

        def quota_status_text():
            """Saved/requested counts for every block quota in a compact form."""
            parts = []
            for key in ("correction", "multi_turn"):
                requested = quotas.get(key)
                if requested is not None:
                    parts.append(
                        f"{QUOTA_LABELS[key]} "
                        f"{quota_saved_for(key)}/{requested}"
                    )
            return ", ".join(parts)

        def quotas_satisfied():
            return all(
                quota_saved_for(key) >= requested
                for key, requested in quotas.items()
            )

        def worker_complete_detail(suffix=""):
            detail = (
                f"{expert} / {brief_path.name} - "
                f"{parser.saved_blocks} blocks saved "
                f"({pairs_total()}/{target_pairs} pairs reached{suffix}"
            )
            if quotas:
                detail += f"; {quota_status_text()}"
            return detail + ")"

        def report_target_progress(extra=""):
            suffix = f" {extra}" if extra else ""
            print_status(
                "target_progress",
                f"{expert} / {brief_path.name} - pairs "
                f"{pairs_total()}/{target_pairs} "
                f"(request {target_requests}/{MAX_TARGET_REQUESTS}){suffix}",
                2,
            )

        def build_quota_instruction(plan):
            """Describe missing quota block shapes and exact batch budget."""
            correction_missing = plan["correction_missing"]
            multi_missing = plan["multi_missing"]
            correction_plan = plan["correction_plan"]
            general_missing = plan["general_blocks"]
            gen_plan = plan["gen_plan"]
            plain = plan["plain_budget"]
            remaining = plan["remaining"]
            correction_pairs = correction_plan * 2
            min_cost = correction_pairs + general_missing
            missing_parts = []
            if correction_missing:
                missing_parts.append(
                    f"{QUOTA_LABELS['correction']} "
                    f"({correction_missing} more needed)"
                )
            if multi_missing:
                missing_parts.append(
                    f"{QUOTA_LABELS['multi_turn']} "
                    f"({multi_missing} more needed)"
                )

            plan_parts = []
            if correction_plan:
                plan_parts.append(
                    f"{correction_plan} correction block(s): each starts "
                    "with a standalone prev: line containing an earlier "
                    "wrong/overconfident claim exchange as context only, then "
                    "a standalone train: line with exactly 2 complete "
                    "User:/Joe: training pairs (the correction and one "
                    "follow-up)"
                )
            if general_missing:
                total_gen_pairs = sum(gen_plan)
                per_min = min(gen_plan)
                per_max = max(gen_plan)
                if per_min == per_max:
                    pair_detail = f"{per_min} training pair(s) each"
                else:
                    pair_detail = (
                        f"{total_gen_pairs} training pairs total across them"
                    )
                plan_parts.append(
                    f"{general_missing} general multi-turn block(s): each "
                    "starts with a standalone prev: line containing prior "
                    "conversation context, then a standalone train: line with "
                    f"complete User:/Joe: training pairs ({pair_detail}, at "
                    "most 4 per block; use 1, 3, or 4 training pairs per "
                    "general multi-turn block, since exactly 2 train pairs is "
                    "the correction-block shape)"
                )

            text = (
                " Still missing: " + ", ".join(missing_parts) + "."
                " Generate ONLY the missing blocks described here: "
                + "; ".join(plan_parts) + "."
                " Complete every prev:/train: block fully before stopping; "
                "do not cut a block mid-stream. Never duplicate existing or "
                "already generated questions/pairs."
            )
            if plan["quotas_missing"] and not plan_parts:
                return text
            if remaining is None:
                return text
            if plan["target_reached"]:
                text += (
                    " The pair target is already reached (0 pairs still "
                    "needed): do not generate any pairs outside the required "
                    "blocks, and keep each block at the minimum training-pair "
                    "count shown to minimize overshoot."
                )
                return text
            if plan["under_min"]:
                if min_cost:
                    text += (
                        f" The remaining pair budget is only {remaining} "
                        f"pair(s), below the {min_cost} minimum pair(s) "
                        "required by those block shapes; include ONLY those "
                        "blocks, do not generate any pairs outside them, and "
                        "keep overshoot as small as possible."
                    )
                else:
                    text += (
                        f" The remaining pair budget is {remaining} pair(s); "
                        "do not generate any pairs outside the required blocks."
                    )
                return text
            batch_pairs = plan["pair_budget"]
            total_quota_pairs = correction_pairs + sum(gen_plan)
            text += (
                f" This batch must contain exactly {batch_pairs} new pair(s) in "
                f"total: {total_quota_pairs} pair(s) inside the blocks above"
            )
            if plain:
                text += (
                    f", plus {plain} ordinary one-turn User:/Joe: pair(s) "
                    "outside the blocks (only for pairs still missing). Do not "
                    f"add any extra pairs beyond {batch_pairs}."
                )
            else:
                text += (
                    ". Do not include any pairs outside those required blocks "
                    "or exceed the remaining pair budget."
                )
            return text

        if quotas:
            print_status(
                "target_progress",
                f"{expert} / {brief_path.name} - block quotas: "
                f"{quota_status_text()} (enforced)",
                2,
            )
        if target_pairs is not None and pairs_total() >= target_pairs and \
                quotas_satisfied():
            print_status("worker_complete", worker_complete_detail(), 2)
            return True

        while True:
            if (target_pairs is not None or quotas) and \
                    target_requests >= MAX_TARGET_REQUESTS:
                cap_detail = (
                    f"{expert} / {brief_path.name} - request cap "
                    f"{MAX_TARGET_REQUESTS} reached"
                )
                if target_pairs is not None:
                    cap_detail += f" at pairs {pairs_total()}/{target_pairs}"
                return stop_worker(cap_detail)
            attempts += 1
            parser.reset()
            saved_blocks_before = parser.saved_blocks
            saved_pairs_before = parser.saved_pairs
            remaining_pairs = (
                max(0, target_pairs - pairs_total())
                if target_pairs is not None else None
            )
            plan = build_plan(retry_level)
            if (plan is not None and plan["quotas_missing"] and
                    plan["correction_missing"] and "multi_turn" in quotas and
                    "correction" in quotas and
                    quota_saved_for("multi_turn") >= quotas["multi_turn"]):
                return stop_worker(
                    f"{expert} / {brief_path.name} - cannot add correction "
                    "blocks without exceeding the multi-turn block quota"
                )

            parser.max_saved_pairs_total = None
            parser.max_total_multi_turn_blocks = None
            parser.max_total_correction_blocks = None
            parser.max_total_general_context_blocks = None
            parser.max_general_context_pairs = None
            parser.allow_plain_blocks = True
            if plan is not None:
                parser.max_saved_pairs_total = (
                    parser.saved_pairs + plan["pair_budget"]
                )
                if quotas:
                    current_multi = (
                        parser.baseline_multi_turn_blocks
                        + parser.saved_multi_turn_blocks
                    )
                    if "multi_turn" in quotas:
                        quota_cap_multi = max(
                            quotas["multi_turn"],
                            parser.baseline_multi_turn_blocks,
                        )
                        plan_cap_multi = current_multi + plan["context_blocks"]
                        parser.max_total_multi_turn_blocks = min(
                            quota_cap_multi, plan_cap_multi
                        )
                    if "correction" in quotas:
                        current_corr = (
                            parser.baseline_correction_blocks
                            + parser.saved_correction_blocks
                        )
                        quota_cap_corr = max(
                            quotas["correction"],
                            parser.baseline_correction_blocks,
                        )
                        plan_cap_corr = current_corr + plan["correction_plan"]
                        parser.max_total_correction_blocks = min(
                            quota_cap_corr, plan_cap_corr
                        )
                    if ("multi_turn" in quotas and
                            "correction" in quotas):
                        current_general = (
                            (parser.baseline_multi_turn_blocks -
                             parser.baseline_correction_blocks)
                            + (parser.saved_multi_turn_blocks -
                               parser.saved_correction_blocks)
                        )
                        parser.max_total_general_context_blocks = (
                            current_general + plan["general_blocks"]
                        )
                    if plan["context_blocks"] == 0:
                        if "correction" in quotas:
                            parser.max_total_correction_blocks = (
                                parser.baseline_correction_blocks
                                + parser.saved_correction_blocks
                            )
                        if "multi_turn" in quotas:
                            parser.max_total_multi_turn_blocks = current_multi
                    if plan["max_general_pairs"] is not None:
                        parser.max_general_context_pairs = (
                            plan["max_general_pairs"]
                        )
                    if target_pairs is None:
                        parser.allow_plain_blocks = plan["plain_budget"] > 0
                    else:
                        parser.allow_plain_blocks = (
                            plan["pair_budget"] > 0
                            and not plan["target_reached"]
                            and not plan["under_min"]
                        )
            retry_prefix = (
                "The previous response contained no complete valid User/Joe "
                "block. Do not ask questions or narrate; retry and put only "
                "complete requested blocks inside <append> tags. "
            ) if needs_retry else ""
            if needs_retry and retry_level > 0:
                retry_prefix += (
                    "Use the exact smaller batch budget specified below; do not "
                    "dump a full fresh batch. "
                )
            if target_pairs is not None:
                if remaining_pairs > 0:
                    if pairs_total() > 0:
                        base_instruction = (
                            f"You already have {pairs_total()} valid pairs saved "
                            f"toward the requested {target_pairs}; "
                            f"{remaining_pairs} more pairs are still needed."
                        )
                    else:
                        base_instruction = (
                            f"You need exactly {remaining_pairs} new pairs toward "
                            f"the requested {target_pairs} (0 saved so far)."
                        )
                else:
                    base_instruction = (
                        f"You already have {pairs_total()} valid pairs saved "
                        f"toward the requested {target_pairs}; the pair target "
                        "is already reached (0 pairs still needed)."
                    )
            else:
                base_instruction = (
                    "Complete this brief's deliverable now. Use another "
                    "<append> block if needed, then end the response."
                )
            if quotas and not quotas_satisfied():
                user_instruction = (
                    retry_prefix
                    + base_instruction
                    + build_quota_instruction(plan)
                )
            elif target_pairs is not None:
                batch_pairs = (
                    plan["pair_budget"] if plan is not None else remaining_pairs
                )
                if remaining_pairs > 0:
                    if batch_pairs != remaining_pairs:
                        user_instruction = (
                            retry_prefix + base_instruction
                            + f" Generate ONLY {batch_pairs} new, "
                            "non-duplicate complete pair(s) in this retry batch "
                            f"(of {remaining_pairs} still needed), staying "
                            "within the line limit. Do not exceed "
                            f"{batch_pairs} pairs."
                        )
                    else:
                        user_instruction = (
                            retry_prefix + base_instruction
                            + f" Generate ONLY {remaining_pairs} new, "
                            "non-duplicate complete pair(s) for the remaining "
                            "count, staying within the line limit."
                        )
                else:
                    user_instruction = (
                        retry_prefix + base_instruction
                        + " Do not generate any additional pairs; finish "
                        "the response now."
                    )
            else:
                user_instruction = retry_prefix + base_instruction
            parser.target_lines = target_lines
            parser.hard_lines = hard_lines
            prompt, clamped_prompt = build_generation_prompt(
                expert,
                brief_text,
                target_lines,
                hard_lines,
                user_instruction,
                max_prompt_tokens=prompt_budget,
            )
            prompt_tokens = estimate_tokens(prompt)
            if prompt_tokens > prompt_budget:
                print_status(
                    "configuration_error",
                    f"{expert} / {brief_path.name} - prompt rules need "
                    f"{prompt_tokens} tokens, exceeding the {prompt_budget} "
                    "token prompt budget",
                    3,
                )
                return False
            if clamped_prompt:
                print_status(
                    "prompt_clamped",
                    f"{expert} / {brief_path.name} - brief trimmed to fit "
                    f"{prompt_budget} token prompt budget",
                    2,
                )
            effective_output_limit = output_limit
            if retry_level > 0:
                effective_output_limit = max(
                    MIN_CONTEXT_OUTPUT_TOKENS,
                    output_limit // (2 ** min(retry_level, 2)),
                )
            output_budget = min(
                effective_output_limit,
                self.max_total_tokens - prompt_tokens,
            )
            if output_budget <= 0:
                print_status(
                    "configuration_error",
                    f"{expert} / {brief_path.name} - no output token budget left "
                    f"after {prompt_tokens} prompt tokens",
                    3,
                )
                return False
            parser.token_budget = output_budget
            model_label = self.model if self.transport == "openai" else self.cli_model().replace("opencode/", "", 1)
            mode_label = "openai API" if self.transport == "openai" else "dirty-data agent"
            print_status(
                "opening_request",
                f"{expert} / {brief_path.name} | {model_label} - {mode_label}",
                1,
            )
            target_requests += 1
            request_started = None
            request_elapsed = 0.0
            received_chars = 0
            saved_chars_before = parser.saved_chars
            request_round = target_requests

            def on_content(text):
                nonlocal received_chars
                received_chars += len(text)
                parser.feed(text)

            try:
                print_status("streaming", f"{expert} / {brief_path.name}", 2)
                request_started = time.monotonic()
                try:
                    self.request(prompt, on_content)
                finally:
                    request_elapsed = max(0.0, time.monotonic() - request_started)
                if parser.inside:
                    # An unclosed append is a truncated response; discard its
                    # buffered partial content instead of finalizing it.
                    parser.reset()
                round_pairs = parser.saved_pairs - saved_pairs_before
                if target_pairs is None:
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
                        retry_level += 1
                        print_status(
                            "invalid_output_retry",
                            f"{expert} / {brief_path.name} - attempt {attempts}; "
                            "no valid pair saved; retrying",
                            3,
                        )
                        continue
                    if not quotas_satisfied():
                        needs_retry = False
                        retry_level = 0
                        continue
                    print_status(
                        "worker_complete",
                        f"{expert} / {brief_path.name} - "
                        f"{parser.saved_blocks} blocks saved",
                        2,
                    )
                    return True

                report_target_progress(f"(+{round_pairs} this round)")
                if round_pairs > 0:
                    zero_progress_rounds = 0
                    invalid_attempts = 0
                    if pairs_total() >= target_pairs and quotas_satisfied():
                        print_status(
                            "worker_complete",
                            worker_complete_detail(),
                            2,
                        )
                        return True
                    needs_retry = False
                    retry_level = 0
                    continue
                zero_progress_rounds += 1
                invalid_attempts += 1
                if (invalid_attempts >= MAX_INVALID_OUTPUT_ATTEMPTS or
                        zero_progress_rounds >= MAX_TARGET_ZERO_PROGRESS_ROUNDS):
                    return stop_worker(
                        f"{expert} / {brief_path.name} - no new valid pair saved "
                        f"after {zero_progress_rounds} zero-progress rounds; "
                        f"incomplete at pairs {pairs_total()}/{target_pairs}"
                    )
                needs_retry = True
                retry_level += 1
                print_status(
                    "invalid_output_retry",
                    f"{expert} / {brief_path.name} - attempt {attempts}; "
                    "no valid pair saved; retrying",
                    3,
                )
                continue
            except AppendCutoff:
                parser.close_cutoff()
                round_pairs = parser.saved_pairs - saved_pairs_before
                if target_pairs is None:
                    if parser.saved_blocks > 0 and quotas_satisfied():
                        print_status(
                            "worker_complete",
                            f"{expert} / {brief_path.name} - "
                            f"{parser.saved_blocks} blocks saved after append cutoff",
                            2,
                        )
                        return True
                    if parser.saved_blocks > 0:
                        needs_retry = False
                        retry_level = 0
                        continue
                    print_status(
                        "worker_stopped",
                        f"{expert} / {brief_path.name} - append cutoff with no complete block",
                        3,
                    )
                    return False
                report_target_progress(f"(+{round_pairs} after append cutoff)")
                if round_pairs > 0:
                    zero_progress_rounds = 0
                    invalid_attempts = 0
                    if pairs_total() >= target_pairs and quotas_satisfied():
                        print_status(
                            "worker_complete",
                            worker_complete_detail(" after append cutoff"),
                            2,
                        )
                        return True
                    needs_retry = False
                    retry_level = 0
                    continue
                zero_progress_rounds += 1
                invalid_attempts += 1
                if (invalid_attempts >= MAX_INVALID_OUTPUT_ATTEMPTS or
                        zero_progress_rounds >= MAX_TARGET_ZERO_PROGRESS_ROUNDS):
                    return stop_worker(
                        f"{expert} / {brief_path.name} - append cutoff saved no new "
                        f"pair after {zero_progress_rounds} zero-progress rounds; "
                        f"incomplete at pairs {pairs_total()}/{target_pairs}"
                    )
                needs_retry = True
                retry_level += 1
                print_status(
                    "invalid_output_retry",
                    f"{expert} / {brief_path.name} - attempt {attempts}; "
                    "append cutoff saved no complete block; retrying",
                    3,
                )
                continue
            except ApiError as exc:
                detail = self.redact(exc.detail)
                if is_context_overflow_error(detail):
                    parser.close_cutoff()
                    round_pairs = parser.saved_pairs - saved_pairs_before
                    if target_pairs is None:
                        if parser.saved_blocks > 0 and quotas_satisfied():
                            print_status(
                                "context_overflow",
                                f"{expert} / {brief_path.name} - {detail}; keeping "
                                f"{parser.saved_blocks} saved blocks",
                                3,
                            )
                            print_status(
                                "worker_complete",
                                f"{expert} / {brief_path.name} - "
                                f"{parser.saved_blocks} blocks saved after context overflow",
                                2,
                            )
                            return True
                        parser.reset()
                        if context_retries >= MAX_CONTEXT_OVERFLOW_RETRIES:
                            print_status(
                                "context_overflow",
                                f"{expert} / {brief_path.name} - {detail}; "
                                f"retry cap {MAX_CONTEXT_OVERFLOW_RETRIES} reached",
                                3,
                            )
                            print_status(
                                "worker_stopped",
                                f"{expert} / {brief_path.name} - giving up after "
                                f"{MAX_CONTEXT_OVERFLOW_RETRIES} context overflow "
                                f"retries: {detail}",
                                3,
                            )
                            return False
                        new_prompt, new_output, new_target, new_hard = (
                            shrink_context_request(
                                prompt_budget,
                                output_limit,
                                target_lines,
                                hard_lines,
                            )
                        )
                        if (new_prompt, new_output, new_target, new_hard) == (
                            prompt_budget,
                            output_limit,
                            target_lines,
                            hard_lines,
                        ):
                            print_status(
                                "context_overflow",
                                f"{expert} / {brief_path.name} - {detail}; "
                                "request limits already at minimum",
                                3,
                            )
                            print_status(
                                "worker_stopped",
                                f"{expert} / {brief_path.name} - context overflow "
                                "and request limits are already at minimum: "
                                f"{detail}",
                                3,
                            )
                            return False
                        context_retries += 1
                        prompt_budget = new_prompt
                        output_limit = new_output
                        target_lines = new_target
                        hard_lines = new_hard
                        print_status(
                            "context_overflow",
                            f"{expert} / {brief_path.name} - {detail}; retrying with "
                            f"prompt<={prompt_budget} tokens, "
                            f"output<={output_limit} tokens, "
                            f"lines {target_lines}/{hard_lines}",
                            3,
                        )
                        continue

                    parser.reset()
                    if round_pairs > 0:
                        zero_progress_rounds = 0
                        invalid_attempts = 0
                        report_target_progress(
                            f"(+{round_pairs} kept after context overflow)"
                        )
                        print_status(
                            "context_overflow",
                            f"{expert} / {brief_path.name} - {detail}; keeping "
                            f"{pairs_total()} saved pairs",
                            3,
                        )
                        if pairs_total() >= target_pairs and quotas_satisfied():
                            print_status(
                                "worker_complete",
                                worker_complete_detail(" after context overflow"),
                                2,
                            )
                            return True
                    else:
                        report_target_progress("(+0 after context overflow)")
                    if context_retries >= MAX_CONTEXT_OVERFLOW_RETRIES:
                        return stop_worker(
                            f"{expert} / {brief_path.name} - {detail}; context "
                            f"overflow retry cap {MAX_CONTEXT_OVERFLOW_RETRIES} "
                            f"reached at pairs {pairs_total()}/{target_pairs}"
                        )
                    new_prompt, new_output, new_target, new_hard = (
                        shrink_context_request(
                            prompt_budget,
                            output_limit,
                            target_lines,
                            hard_lines,
                        )
                    )
                    if (new_prompt, new_output, new_target, new_hard) == (
                        prompt_budget,
                        output_limit,
                        target_lines,
                        hard_lines,
                    ):
                        return stop_worker(
                            f"{expert} / {brief_path.name} - context overflow "
                            "and request limits are already at minimum at pairs "
                            f"{pairs_total()}/{target_pairs}: {detail}"
                        )
                    context_retries += 1
                    prompt_budget = new_prompt
                    output_limit = new_output
                    target_lines = new_target
                    hard_lines = new_hard
                    needs_retry = False
                    retry_level = 0
                    print_status(
                        "context_overflow",
                        f"{expert} / {brief_path.name} - {detail}; retrying with "
                        f"prompt<={prompt_budget} tokens, "
                        f"output<={output_limit} tokens, "
                        f"lines {target_lines}/{hard_lines}",
                        3,
                    )
                    continue

                parser.reset()
                round_pairs = parser.saved_pairs - saved_pairs_before
                if target_pairs is None:
                    if parser.saved_blocks > 0 and quotas_satisfied():
                        print_status(
                            "worker_complete",
                            f"{expert} / {brief_path.name} - "
                            f"{parser.saved_blocks} blocks saved before API error",
                            2,
                        )
                        return True
                else:
                    if round_pairs > 0:
                        zero_progress_rounds = 0
                        invalid_attempts = 0
                        retry_level = 0
                        report_target_progress(
                            f"(+{round_pairs} kept before API error)"
                        )
                        if pairs_total() >= target_pairs and quotas_satisfied():
                            print_status(
                                "worker_complete",
                                worker_complete_detail(" before API error"),
                                2,
                            )
                            return True
                    else:
                        report_target_progress("(+0 before API error)")
                api_retries += 1
                if api_retries > MAX_API_ERROR_RETRIES:
                    detail_msg = (
                        f"{expert} / {brief_path.name} - giving up after "
                        f"{MAX_API_ERROR_RETRIES} API error retries: {exc.detail}"
                    )
                    if target_pairs is not None:
                        detail_msg += (
                            f" (pairs {pairs_total()}/{target_pairs})"
                        )
                    return stop_worker(detail_msg)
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
                    detail_msg = (
                        f"{expert} / {brief_path.name} - not retrying: {exc.detail}"
                    )
                    if target_pairs is not None:
                        detail_msg += (
                            f" (pairs {pairs_total()}/{target_pairs})"
                        )
                    return stop_worker(detail_msg)
                if action == "auth_wait":
                    wait_seconds = 60
                probe_internet(indent=4)
                retry_now = self.enter_queue.wait_enter_or_seconds(
                    wait_seconds,
                    "usage limit" if action == "wait_usage" else
                    ("authentication error; update .env.local if the key changed"
                     if action == "auth_wait" else
                     ("model not loaded; waiting for backend"
                      if action == "wait_model"
                      else "transient server error")),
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
            finally:
                received_tokens = (
                    (received_chars + 3) // 4 if received_chars else 0
                )
                saved_chars = max(0, parser.saved_chars - saved_chars_before)
                saved_tokens = (saved_chars + 3) // 4 if saved_chars else 0
                round_pairs = max(
                    0, parser.saved_pairs - saved_pairs_before
                )
                speed = saved_tokens / request_elapsed if request_elapsed > 0 else 0.0
                print_status(
                    "speed",
                    f"{expert} / {brief_path.name} - request {request_round}: "
                    f"{request_elapsed:.1f}s, ~{received_tokens} output tokens "
                    f"(~{saved_tokens} saved, {round_pairs} pairs), "
                    f"~{speed:.1f} tok/s effective saved text",
                    2,
                )

def announce_auto_cap(runner):
    if runner.qwen_auto_cap_applied:
        print_status("auto_cap", runner.auto_cap_detail)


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
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Exit status: 0 = all requested briefs completed (or dry-run); "
            "1 = incomplete target/quota, stopped/failed brief, or interrupted "
            "run; 2 = configuration/setup error."
        ),
    )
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
    parser.add_argument("--target-lines", type=int, default=None,
                        help="target max lines per append (default: "
                             f"{DEFAULT_TARGET_APPEND_LINES}, or "
                             f"{QWEN_TARGET_APPEND_LINES} for Qwen models)")
    parser.add_argument("--hard-lines", type=int, default=None,
                        help="hard stop line count per append (default: "
                             f"{DEFAULT_HARD_APPEND_LINES}, or "
                             f"{QWEN_HARD_APPEND_LINES} for Qwen models)")
    parser.add_argument(
        "--max-total-tokens",
        type=positive_int,
        default=None,
        help="estimated prompt+output token budget "
             f"(env {ENV_MAX_TOTAL_TOKENS}; default: {DEFAULT_MAX_TOTAL_TOKENS}, "
             f"Qwen auto-cap: {QWEN_MAX_TOTAL_TOKENS})",
    )
    parser.add_argument(
        "--max-prompt-tokens",
        type=positive_int,
        default=None,
        help="max estimated prompt tokens; oversized briefs are trimmed "
             f"(env {ENV_MAX_PROMPT_TOKENS}; default: {DEFAULT_MAX_PROMPT_TOKENS}, "
             f"Qwen auto-cap: {QWEN_MAX_PROMPT_TOKENS})",
    )
    parser.add_argument(
        "--max-output-tokens",
        type=positive_int,
        default=None,
        help="max estimated generated output tokens per request; streaming "
             f"stops cleanly when reached (env {ENV_MAX_OUTPUT_TOKENS}; "
             f"default: {DEFAULT_MAX_OUTPUT_TOKENS}, "
             f"Qwen auto-cap: {QWEN_MAX_OUTPUT_TOKENS})",
    )
    parser.add_argument(
        "--target-pairs",
        type=positive_int,
        default=None,
        help="requested complete pair count per brief; overrides the brief's "
             f"'Create exactly N complete pairs' target (env {ENV_TARGET_PAIRS})",
    )
    parser.add_argument(
        "--fresh-progress",
        action="store_true",
        help="ignore and reset saved per-brief progress ledger entries "
             f"({PROGRESS_FILENAME}) for selected briefs before running "
             f"(env {ENV_FRESH_PROGRESS}=1)",
    )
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
    announce_auto_cap(runner)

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
    interrupted = False
    completed_count = 0
    failed_count = 0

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
        interrupted = True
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
    if failed_count or interrupted:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
