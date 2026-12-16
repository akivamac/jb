#!/usr/bin/env python3
"""Review cleaned expert candidate data through the OpenCode CLI.

This script runs the review stage only. It reads dirty-data.txt, asks a
tool-less review agent to return per-block verdicts bound to the current
SHA-256, validates the response, and writes dirty-data.review.txt (or
dirty-data.review_v2.txt with --require-v2). It never writes *_train.txt.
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
import tempfile
import textwrap
import threading
import time

from datetime import datetime, timezone
from pathlib import Path
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib.request import urlopen


REPO = Path(__file__).resolve().parent
EXPERTS_DIR = REPO / "data" / "experts"
REVIEW_PROMPT_PATH = EXPERTS_DIR / "DATA_REVIEW_PROMPT.md"
REVIEW_FILENAME = "dirty-data.review.txt"
REVIEW_V2_FILENAME = "dirty-data.review_v2.txt"
REVIEW_AGENT = "dirty-data-review"
DEFAULT_MODEL = "opencode/big-pickle"
DEFAULT_FALLBACK_MODEL = "opencode/deepseek-v4.1-flash-free"
MAX_INVALID_OUTPUT_ATTEMPTS = 3
MAX_API_ERROR_RETRIES = 5
CLI_TIMEOUT_SECONDS = 30 * 60
DEFAULT_MAX_BLOCKS_PER_REQUEST = 40
DEFAULT_CHUNK_WORKERS = 2
CHECKPOINT_VERSION = 1
TRANSIENT_HTTP_STATUSES = (408, 500, 502, 503, 504, 529)
TRANSIENT_HTTP_STATUS_RE = re.compile(
    r"\bhttp(?:\s+status)?\s*[:(]?\s*(408|500|502|503|504|529)\b"
)
TRANSIENT_ERROR_PHRASES = (
    "connection",
    "network",
    "timeout",
    "timed out",
    "overloaded",
    "temporarily unavailable",
    "service unavailable",
    "bad gateway",
    "gateway timeout",
    "internal server error",
    "backend unavailable",
    "backend error",
    "model unavailable",
    "model is unavailable",
    "model not available",
    "unavailable model",
    "econnreset",
    "econnrefused",
    "connection reset",
    "connection refused",
    "broken pipe",
    "remote disconnected",
    "socket hang up",
    "fetch failed",
)
CHECKPOINT_DIR = Path(
    os.environ.get("JB_REVIEW_CHECKPOINT_DIR", "").strip()
    or "/data/data/com.termux/files/usr/tmp/opencode/review-checkpoints"
)
NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
VERDICT_LINE_RE = re.compile(r"^(\d+):(ACCEPT|REJECT)(?::(.*))?$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

USAGE_WAIT_SCHEDULE = [
    60,
    30 * 60,
    30 * 60,
] + [60 * 60] * 15 + [5 * 60 * 60] * 4

TRANSIENT_WAIT_SCHEDULE = [2, 5, 10, 20, 30]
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
    "brief_discovery": "Briefs",
    "brief_selected": "Selected",
    "configuration_error": "Config error",
    "dry_run_complete": "Dry run",
    "hash_mismatch": "SHA mismatch",
    "internet_check": "Network",
    "internet_offline": "Offline",
    "internet_online": "Online",
    "no_internet": "Offline",
    "invalid_output_retry": "Retrying",
    "model_fallback": "Model fallback",
    "opencode_cli": "CLI",
    "opencode_cli_ready": "CLI ready",
    "opening_request": "Starting",
    "retry_now": "Retrying",
    "retry_scheduled": "Retry",
    "review_complete": "Reviewed",
    "review_failed": "Review failed",
    "review_ready": "Review ready",
    "review_selected": "Review",
    "run_complete": "Done",
    "run_incomplete": "Incomplete",
    "server_wait": "Server wait",
    "streaming": "Writing",
    "usage_wait": "Usage limit",
    "verdict_rejected": "Verdict rejected",
    "worker_stopped": "Stopped",
}
STATUS_ICONS = {
    "api_error": "❗",
    "brief_discovery": "📋",
    "brief_selected": "📌",
    "configuration_error": "❌",
    "dry_run_complete": "🧪",
    "hash_mismatch": "🔒",
    "internet_check": "🌐",
    "internet_offline": "❌",
    "internet_online": "✅",
    "no_internet": "❌",
    "invalid_output_retry": "🔄",
    "model_fallback": "🔀",
    "opencode_cli": "🤖",
    "opencode_cli_ready": "🤖",
    "opening_request": "🚀",
    "retry_now": "🔄",
    "retry_scheduled": "⏳",
    "review_complete": "✅",
    "review_failed": "❌",
    "review_ready": "📝",
    "review_selected": "🔍",
    "run_complete": "✅",
    "run_incomplete": "⚠️",
    "server_wait": "⏳",
    "streaming": "✍️",
    "usage_wait": "⏳",
    "verdict_rejected": "⛔",
    "worker_stopped": "❌",
}
STATUS_COLORS = {
    "api_error": "31",
    "configuration_error": "31",
    "hash_mismatch": "31",
    "no_internet": "31",
    "review_failed": "31",
    "run_incomplete": "31",
    "verdict_rejected": "31",
    "worker_stopped": "31",
    "dry_run_complete": "32",
    "internet_online": "32",
    "review_complete": "32",
    "review_ready": "32",
    "run_complete": "32",
    "invalid_output_retry": "33",
    "model_fallback": "33",
    "retry_now": "33",
    "retry_scheduled": "33",
    "server_wait": "33",
    "usage_wait": "33",
    "internet_offline": "31",
}


class ApiError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class ReviewError(ValueError):
    """Base error for invalid review output."""


class ReviewFormatError(ReviewError):
    """Review output does not match the exact review-file format."""


class ReviewHashMismatch(ReviewError):
    """Review output is bound to a different dirty-data.txt SHA-256."""


# Short aliases used by callers/tests.
HashMismatchError = ReviewHashMismatch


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


def parse_blocks(text):
    """Split corpus text into blocks exactly like merge_dirty_data.parse_blocks."""
    blocks, current = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if current:
                blocks.append(current)
                current = []
        elif line.startswith("#") and not current:
            # Comment/header lines outside a block are ignored. A '#' line
            # after a block has started is content (e.g. an answer continuation).
            continue
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def file_sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def read_candidate_state(path):
    """Read exact candidate bytes, SHA-256, decoded text, and merge blocks."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReviewError(f"cannot read candidate file {path}: {exc}") from exc
    digest = hashlib.sha256(raw).hexdigest()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReviewError(f"{path} is not valid UTF-8 ({exc})") from exc
    blocks = parse_blocks(text)
    return {
        "path": path,
        "bytes": raw,
        "text": text,
        "digest": digest,
        "blocks": blocks,
        "block_count": len(blocks),
    }


# Alias with a descriptive name.
compute_candidate_state = read_candidate_state


def block_sha256(block):
    """Return the SHA-256 of a merge-loader block's exact stripped-lines text."""
    text = block if isinstance(block, str) else "\n".join(block)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_block_chunks(blocks, max_blocks):
    """Split blocks into contiguous subsets carrying their global indices."""
    if isinstance(max_blocks, bool) or not isinstance(max_blocks, int) or max_blocks < 1:
        raise ValueError("max_blocks must be a positive integer")
    chunks = []
    for start in range(0, len(blocks), max_blocks):
        subset = list(enumerate(blocks[start:start + max_blocks], start=start))
        chunks.append({
            "start": start,
            "end": start + len(subset) - 1,
            "indices": tuple(index for index, _block in subset),
            "blocks": subset,
        })
    return chunks


def _checkpoint_prefix(expert, output_name, digest, max_blocks):
    return f"{expert}.{output_name}.{digest}.{max_blocks}."


def checkpoint_file_path(expert, output_name, digest, max_blocks, chunk_number):
    name = _checkpoint_prefix(expert, output_name, digest, max_blocks)
    return Path(CHECKPOINT_DIR) / f"{name}chunk-{chunk_number:03d}.json"


def save_chunk_checkpoint(expert, output_name, digest, max_blocks, chunk_number,
                          chunk, parsed):
    """Atomically persist one completed chunk verdict for resume after interruption."""
    path = checkpoint_file_path(
        expert, output_name, digest, max_blocks, chunk_number
    )
    payload = {
        "version": CHECKPOINT_VERSION,
        "expert": expert,
        "output_name": output_name,
        "digest": digest,
        "max_blocks": max_blocks,
        "chunk_number": chunk_number,
        "indices": list(chunk["indices"]),
        "reviewer": parsed["reviewer"],
        "sha256": parsed["sha256"],
        "verdicts": {str(index): verdict
                     for index, verdict in parsed["verdicts"].items()},
        "reasons": {str(index): reason
                    for index, reason in parsed["reasons"].items()},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return path


def load_chunk_checkpoint(expert, output_name, digest, max_blocks, chunk_number,
                          chunk):
    """Load and validate a checkpoint, returning None when absent/invalid."""
    path = checkpoint_file_path(
        expert, output_name, digest, max_blocks, chunk_number
    )
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("checkpoint is not an object")
        if data.get("version") != CHECKPOINT_VERSION:
            raise ValueError("unsupported checkpoint version")
        if (data.get("expert") != expert
                or data.get("output_name") != output_name
                or data.get("digest") != digest
                or data.get("max_blocks") != max_blocks
                or data.get("chunk_number") != chunk_number):
            raise ValueError("checkpoint metadata mismatch")
        indices = list(chunk["indices"])
        if data.get("indices") != indices:
            raise ValueError("checkpoint indices mismatch")
        reviewer = data.get("reviewer")
        stated_digest = data.get("sha256")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError("malformed checkpoint reviewer")
        if not isinstance(stated_digest, str):
            raise ValueError("malformed checkpoint SHA256")
        verdicts_raw = data.get("verdicts")
        reasons_raw = data.get("reasons")
        if reasons_raw is None:
            reasons_raw = {}
        if not isinstance(verdicts_raw, dict) or not isinstance(reasons_raw, dict):
            raise ValueError("malformed checkpoint verdicts")
        expected_keys = {str(index) for index in indices}
        if set(verdicts_raw) != expected_keys:
            raise ValueError("checkpoint verdict indices mismatch")
        if set(reasons_raw) - expected_keys:
            raise ValueError("checkpoint reason indices mismatch")
        lines = [
            f"Reviewer: {reviewer}",
            f"SHA256: {stated_digest}",
        ]
        for index in indices:
            key = str(index)
            verdict = verdicts_raw.get(key)
            if verdict not in ("ACCEPT", "REJECT"):
                raise ValueError("malformed checkpoint verdict")
            if verdict == "REJECT":
                reason = reasons_raw.get(key, "")
                if not isinstance(reason, str):
                    raise ValueError("malformed checkpoint reason")
                if "\n" in reason or "\r" in reason:
                    raise ValueError("malformed checkpoint reason")
                lines.append(
                    f"{index}:REJECT" + (f":{reason}" if reason.strip() else "")
                )
            else:
                lines.append(f"{index}:ACCEPT")
        return parse_chunk_review_text(
            "\n".join(lines) + "\n", digest, chunk["indices"]
        )
    except (OSError, ValueError, ReviewError, ReviewHashMismatch):
        try:
            path.unlink()
        except OSError:
            pass
        return None


def clear_review_checkpoints(expert, output_name):
    """Remove all temporary checkpoint files for one review output."""
    directory = Path(CHECKPOINT_DIR)
    if not directory.is_dir():
        return
    for path in directory.glob(f"{expert}.{output_name}.*.json"):
        try:
            path.unlink()
        except OSError:
            pass
    try:
        directory.rmdir()
    except OSError:
        pass


def review_filename(require_v2=False):
    return REVIEW_V2_FILENAME if require_v2 else REVIEW_FILENAME


def review_path_for(expert, require_v2=False):
    validate_expert_name(expert)
    return EXPERTS_DIR / expert / review_filename(require_v2)


def _fenced_blocks(text):
    """Return fenced code block contents, handling ``` and ~~~ fences."""
    blocks = []
    current = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in text.splitlines():
        stripped = line.strip()
        match = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
        if match:
            token = match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = token[0]
                fence_len = len(token)
                current = []
                continue
            if token[0] == fence_char and len(token) >= fence_len:
                blocks.append("\n".join(current))
                in_fence = False
                current = []
                continue
        if in_fence:
            current.append(line)
    return blocks


def extract_review_text(response):
    """Extract the exact review-file contents from an agent response."""
    if not isinstance(response, str):
        raise ReviewFormatError("review response must be text")
    blocks = _fenced_blocks(response)
    for block in reversed(blocks):
        if re.search(r"(?m)^\s*Reviewer:", block) and re.search(r"(?m)^\s*SHA256:", block):
            return block.strip("\n")
    # Accept a bare review file when no fenced block wrapper was emitted.
    lines = response.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip().startswith("Reviewer:"):
            start = index
            break
    if start is not None:
        candidate = "\n".join(lines[start:]).strip("\n")
        if re.search(r"(?m)^\s*SHA256:", candidate):
            return candidate
    raise ReviewFormatError("response did not contain a review-file text block")


# Common alias.
extract_review_block = extract_review_text


def parse_review_text(text, expected_digest, block_count):
    """Validate exact review contents against the candidate digest/block count."""
    if not isinstance(text, str):
        raise ReviewFormatError("review contents must be text")
    if not isinstance(expected_digest, str) or not HEX64_RE.fullmatch(expected_digest):
        raise ReviewFormatError("expected SHA-256 must be 64 lowercase hex characters")
    if not isinstance(block_count, int) or block_count < 0:
        raise ReviewFormatError("block_count must be a non-negative integer")

    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.strip() for line in raw_lines]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    if not lines:
        raise ReviewFormatError("review contents are empty")

    reviewer = None
    stated_digest = None
    verdicts = {}
    reasons = {}
    seen_verdict = False

    for line in lines:
        if not line:
            raise ReviewFormatError("blank lines are not allowed inside review contents")
        if line.startswith("Reviewer:"):
            if seen_verdict:
                raise ReviewFormatError("Reviewer: must precede verdict lines")
            if reviewer is not None:
                raise ReviewFormatError("duplicate Reviewer: line")
            reviewer = line.partition(":")[2].strip()
            if not reviewer:
                raise ReviewFormatError("missing Reviewer: <name>")
            continue
        if line.startswith("SHA256:"):
            if seen_verdict:
                raise ReviewFormatError("SHA256: must precede verdict lines")
            if reviewer is None:
                raise ReviewFormatError("SHA256: must follow Reviewer:")
            if stated_digest is not None:
                raise ReviewFormatError("duplicate SHA256: line")
            stated_digest = line.partition(":")[2].strip()
            if not HEX64_RE.fullmatch(stated_digest):
                raise ReviewFormatError(
                    "SHA256 must be 64 lowercase hex characters"
                )
            continue
        match = VERDICT_LINE_RE.fullmatch(line)
        if not match:
            raise ReviewFormatError(f"unexpected line in review contents: {line!r}")
        seen_verdict = True
        index = int(match.group(1))
        verdict = match.group(2)
        reason = match.group(3)
        if index in verdicts:
            raise ReviewFormatError(f"duplicate verdict for block {index}")
        if index < 0 or index >= block_count:
            raise ReviewFormatError(
                f"verdict index {index} is outside 0-{block_count - 1}"
            )
        if index != len(verdicts):
            raise ReviewFormatError(
                "verdict lines must be in index order starting at 0"
            )
        verdicts[index] = verdict
        if reason is not None:
            reason = reason.strip()
            if reason:
                reasons[index] = reason
            elif verdict == "REJECT":
                reasons[index] = ""

    if reviewer is None:
        raise ReviewFormatError("missing Reviewer: <name>")
    if stated_digest is None:
        raise ReviewFormatError("missing SHA256: <digest>")
    if stated_digest != expected_digest:
        raise ReviewHashMismatch(
            f"SHA256 {stated_digest} does not match current dirty-data.txt "
            f"{expected_digest}; review is stale"
        )
    if set(verdicts) != set(range(block_count)):
        missing = sorted(set(range(block_count)) - set(verdicts))
        raise ReviewFormatError(
            f"need exactly one verdict per block; missing indices {missing}"
        )

    canonical_lines = [f"Reviewer: {reviewer}", f"SHA256: {stated_digest}"]
    for index in range(block_count):
        verdict = verdicts[index]
        if verdict == "REJECT":
            reason = reasons.get(index, "")
            canonical_lines.append(
                f"{index}:REJECT" + (f":{reason}" if reason else "")
            )
        else:
            canonical_lines.append(f"{index}:ACCEPT")
    canonical = "\n".join(canonical_lines) + "\n"
    return {
        "reviewer": reviewer,
        "sha256": stated_digest,
        "verdicts": verdicts,
        "reasons": reasons,
        "block_count": block_count,
        "text": canonical,
    }


parse_review = parse_review_text


def parse_chunk_review_text(text, expected_digest, expected_indices,
                            expected_reviewer=None):
    """Validate one chunk response and return its subset verdicts."""
    if not isinstance(text, str):
        raise ReviewFormatError("review contents must be text")
    if not isinstance(expected_digest, str) or not HEX64_RE.fullmatch(expected_digest):
        raise ReviewFormatError("expected SHA-256 must be 64 lowercase hex characters")
    expected_indices = tuple(expected_indices)
    if not expected_indices or len(set(expected_indices)) != len(expected_indices):
        raise ReviewFormatError("expected_indices must be non-empty and unique")

    lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    if not lines:
        raise ReviewFormatError("review contents are empty")

    reviewer = None
    stated_digest = None
    verdicts = {}
    reasons = {}
    seen_verdict = False
    expected_set = set(expected_indices)

    for line in lines:
        if not line:
            raise ReviewFormatError("blank lines are not allowed inside review contents")
        if line.startswith("Reviewer:"):
            if seen_verdict:
                raise ReviewFormatError("Reviewer: must precede verdict lines")
            if reviewer is not None:
                raise ReviewFormatError("duplicate Reviewer: line")
            reviewer = line.partition(":")[2].strip()
            if not reviewer:
                raise ReviewFormatError("missing Reviewer: <name>")
            continue
        if line.startswith("SHA256:"):
            if seen_verdict:
                raise ReviewFormatError("SHA256: must precede verdict lines")
            if reviewer is None:
                raise ReviewFormatError("SHA256: must follow Reviewer:")
            if stated_digest is not None:
                raise ReviewFormatError("duplicate SHA256: line")
            stated_digest = line.partition(":")[2].strip()
            if not HEX64_RE.fullmatch(stated_digest):
                raise ReviewFormatError("SHA256 must be 64 lowercase hex characters")
            continue
        match = VERDICT_LINE_RE.fullmatch(line)
        if not match:
            raise ReviewFormatError(f"unexpected line in review contents: {line!r}")
        seen_verdict = True
        index = int(match.group(1))
        verdict = match.group(2)
        reason = match.group(3)
        if index in verdicts:
            raise ReviewFormatError(f"duplicate verdict for block {index}")
        if index not in expected_set:
            raise ReviewFormatError(f"unexpected verdict for block {index}")
        if index != expected_indices[len(verdicts)]:
            raise ReviewFormatError(
                "verdict lines must be in ascending supplied-index order"
            )
        verdicts[index] = verdict
        if reason is not None:
            reason = reason.strip()
            if reason:
                reasons[index] = reason
            elif verdict == "REJECT":
                reasons[index] = ""

    if reviewer is None:
        raise ReviewFormatError("missing Reviewer: <name>")
    if stated_digest is None:
        raise ReviewFormatError("missing SHA256: <digest>")
    if stated_digest != expected_digest:
        raise ReviewHashMismatch(
            f"SHA256 {stated_digest} does not match current dirty-data.txt "
            f"{expected_digest}; review is stale"
        )
    if expected_reviewer is not None and reviewer != expected_reviewer:
        raise ReviewFormatError(
            f"chunk reviewer {reviewer!r} does not match {expected_reviewer!r}"
        )
    missing = [index for index in expected_indices if index not in verdicts]
    if missing:
        raise ReviewFormatError(
            f"need exactly one verdict per supplied block; missing indices {missing}"
        )
    return {
        "reviewer": reviewer,
        "sha256": stated_digest,
        "verdicts": verdicts,
        "reasons": reasons,
        "indices": expected_indices,
    }


def combine_chunk_reviews(chunk_results, expected_digest, block_count):
    """Verify exact global coverage and build one canonical review file."""
    if not chunk_results:
        raise ReviewFormatError("no chunk review results to combine")
    reviewer = chunk_results[0]["reviewer"]
    verdicts = {}
    reasons = {}
    for result in chunk_results:
        if result["sha256"] != expected_digest:
            raise ReviewHashMismatch(
                f"chunk SHA256 {result['sha256']} does not match current "
                f"dirty-data.txt {expected_digest}; review is stale"
            )
        if result["reviewer"] != reviewer:
            raise ReviewFormatError(
                f"inconsistent chunk reviewers: {reviewer!r} vs {result['reviewer']!r}"
            )
        for index, verdict in result["verdicts"].items():
            if index in verdicts:
                raise ReviewFormatError(f"duplicate verdict for block {index}")
            if index < 0 or index >= block_count:
                raise ReviewFormatError(
                    f"verdict index {index} is outside 0-{block_count - 1}"
                )
            verdicts[index] = verdict
            if index in result["reasons"]:
                reasons[index] = result["reasons"][index]
    missing = sorted(set(range(block_count)) - set(verdicts))
    if missing:
        raise ReviewFormatError(
            f"need exactly one verdict per block; missing indices {missing}"
        )
    lines = [f"Reviewer: {reviewer}", f"SHA256: {expected_digest}"]
    for index in range(block_count):
        verdict = verdicts[index]
        if verdict == "REJECT":
            reason = reasons.get(index, "")
            lines.append(f"{index}:REJECT" + (f":{reason}" if reason else ""))
        else:
            lines.append(f"{index}:ACCEPT")
    return parse_review_text("\n".join(lines) + "\n", expected_digest, block_count)


def load_reviewer_name(path):
    """Best-effort extraction of an existing review file's Reviewer value."""
    try:
        with open(path, encoding="utf-8") as handle:
            for raw in handle:
                line = raw.strip()
                if line.startswith("Reviewer:"):
                    return line.partition(":")[2].strip() or None
    except OSError:
        return None
    return None


def write_review_file(path, text):
    """Atomically write review contents, refusing any training-data filename."""
    path = Path(path)
    if path.name.endswith("_train.txt") or path.name == "train.txt":
        raise ValueError(f"refusing to write training data from review script: {path}")
    if not isinstance(text, str) or not text.endswith("\n"):
        raise ValueError("review file contents must end with a newline")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _read_optional(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return ""


def build_review_prompt(expert, brief_paths, candidate_text, digest, block_count,
                        require_v2=False, primary_reviewer=None):
    mode = "independent second review" if require_v2 else "primary review"
    output_name = review_filename(require_v2)
    brief_lines = []
    brief_texts = []
    for raw_path in brief_paths or []:
        path = Path(raw_path)
        brief_lines.append(str(path))
        brief_texts.append(
            f"--- Applicable brief: {path} ---\n{_read_optional(path)}\n--- End brief ---"
        )
    if not brief_lines:
        brief_texts.append("(No brief file was supplied; review against the expert scope and standards.)")
    standards = [
        f"--- DATA_REVIEW_PROMPT.md ---\n"
        f"{_read_optional(REVIEW_PROMPT_PATH)}\n--- End DATA_REVIEW_PROMPT.md ---",
        f"--- BRIEF_WRITING_STANDARDS.md ---\n"
        f"{_read_optional(EXPERTS_DIR / 'BRIEF_WRITING_STANDARDS.md')}\n"
        f"--- End BRIEF_WRITING_STANDARDS.md ---",
        f"--- TRAINING_DATA_STANDARDS.md ---\n"
        f"{_read_optional(REPO / 'TRAINING_DATA_STANDARDS.md')}\n"
        f"--- End TRAINING_DATA_STANDARDS.md ---",
    ]
    primary_note = ""
    if require_v2 and primary_reviewer:
        primary_note = (
            f"\nYou must use a reviewer identity different from the primary "
            f"reviewer ({primary_reviewer}); do not reuse or copy the first "
            f"review's verdicts.\n"
        )
    instructions = (
        "You are an independent quality reviewer for Joe's expert training data. "
        "Review the cleaned candidate data only; do not create, rewrite, edit, or "
        "merge candidate pairs.\n\n"
        "Review inputs:\n"
        f"- Expert: {expert}\n"
        f"- Candidate file: data/experts/{expert}/dirty-data.txt\n"
        f"- Exact current candidate SHA-256: {digest}\n"
        f"- Candidate block count (merge-loader boundaries): {block_count}\n"
        f"- Review mode: {mode}\n"
        f"- Output review file: {output_name}\n"
        f"- Applicable brief(s): {', '.join(brief_lines) if brief_lines else '(none supplied)'}\n"
        f"{primary_note}\n"
        "Review every block independently. Use the same boundaries as the merge "
        "loader: blank lines and leading comment lines terminate/are ignored, and "
        "numbering starts at 0. Review all candidate pairs, including each turn in "
        "a multi-turn block and both prev:/train: sections. ACCEPT a block only if "
        "every pair is suitable for training and compatible with the pipeline. "
        "REJECT with a concise reason for any material error, ambiguity, brief/"
        "standards violation, or unsafe/incompatible block.\n\n"
        "Immediately before finalizing, verify the SHA-256 and block count against "
        "the exact candidate file below. Count all blocks and provide exactly one "
        "verdict for every index from 0 to block_count - 1. Use your actual "
        "reviewer/agent name; do not invent a human identity.\n\n"
        "Return:\n"
        "1. A concise findings summary naming affected block indices.\n"
        "2. The exact review-file contents in a separate fenced text block with "
        "no extra lines inside it, in this format:\n\n"
        "Reviewer: <your actual reviewer/agent name>\n"
        f"SHA256: {digest}\n"
        "0:ACCEPT\n"
        "1:REJECT:concise reason\n\n"
        "Include one verdict line per block, in index order. Use only ACCEPT or "
        "REJECT. Never merge candidates or write any files, especially *_train.txt."
    )
    return (
        f"{instructions}\n\n"
        + "\n\n".join(standards)
        + "\n\n"
        + "\n\n".join(brief_texts)
        + "\n\n"
        + "===== BEGIN EXACT CANDIDATE FILE BYTES (UTF-8) =====\n"
        + candidate_text
        + "\n===== END EXACT CANDIDATE FILE BYTES (UTF-8) =====\n"
    )


def build_chunk_review_prompt(expert, brief_paths, chunk, chunk_number, chunk_count,
                              digest, block_count, require_v2=False,
                              primary_reviewer=None, expected_reviewer=None):
    """Build a prompt containing only the supplied block subset and its hashes."""
    mode = "independent second review" if require_v2 else "primary review"
    output_name = review_filename(require_v2)
    brief_lines = []
    brief_texts = []
    for raw_path in brief_paths or []:
        path = Path(raw_path)
        brief_lines.append(str(path))
        brief_texts.append(
            f"--- Applicable brief: {path} ---\n{_read_optional(path)}\n--- End brief ---"
        )
    if not brief_lines:
        brief_texts.append(
            "(No brief file was supplied; review against the expert scope and standards.)"
        )
    standards = [
        f"--- DATA_REVIEW_PROMPT.md ---\n"
        f"{_read_optional(REVIEW_PROMPT_PATH)}\n--- End DATA_REVIEW_PROMPT.md ---",
        f"--- BRIEF_WRITING_STANDARDS.md ---\n"
        f"{_read_optional(EXPERTS_DIR / 'BRIEF_WRITING_STANDARDS.md')}\n"
        f"--- End BRIEF_WRITING_STANDARDS.md ---",
        f"--- TRAINING_DATA_STANDARDS.md ---\n"
        f"{_read_optional(REPO / 'TRAINING_DATA_STANDARDS.md')}\n"
        f"--- End TRAINING_DATA_STANDARDS.md ---",
    ]
    primary_note = ""
    if require_v2 and primary_reviewer:
        primary_note = (
            f"\nYou must use a reviewer identity different from the primary "
            f"reviewer ({primary_reviewer}); do not reuse or copy the first "
            f"review's verdicts.\n"
        )
    reviewer_note = ""
    if expected_reviewer:
        reviewer_note = (
            f"\nUse exactly this same reviewer identity as earlier chunks: "
            f"{expected_reviewer}\n"
        )
    indices = chunk["indices"]
    index_list = ", ".join(str(index) for index in indices)
    instructions = (
        "You are an independent quality reviewer for Joe's expert training data. "
        "Review the cleaned candidate data only; do not create, rewrite, edit, or "
        "merge candidate pairs.\n\n"
        "Review inputs:\n"
        f"- Expert: {expert}\n"
        f"- Candidate file: data/experts/{expert}/dirty-data.txt\n"
        f"- Exact current candidate SHA-256: {digest}\n"
        f"- Candidate block count (merge-loader boundaries): {block_count}\n"
        f"- Review mode: {mode}\n"
        f"- Output review file: {output_name}\n"
        f"- Applicable brief(s): {', '.join(brief_lines) if brief_lines else '(none supplied)'}\n"
        f"{primary_note}"
        f"- This is chunk {chunk_number} of {chunk_count}; it supplies global block "
        f"indices {chunk['start']}-{chunk['end']} ({index_list}).\n"
        f"{reviewer_note}\n"
        "Review ONLY the supplied block subset below, independently and completely. "
        "Use the same block boundaries and global 0-based indices as the merge loader "
        "(blank lines and leading comment lines terminate/are ignored). Each block "
        "header includes its exact block SHA-256 of the stripped block lines joined "
        "by newline. Do not infer, review, or output verdicts for omitted blocks. "
        "Review all candidate pairs, including each turn in a multi-turn block and "
        "both prev:/train: sections. ACCEPT a block only if every pair is suitable "
        "for training and compatible with the pipeline. REJECT with a concise reason "
        "for any material error, ambiguity, brief/standards violation, or "
        "unsafe/incompatible block.\n\n"
        "Return exactly one verdict line for every supplied global index above, in "
        "ascending index order, and no other verdict lines. Verify the supplied "
        "SHA-256 and indices before finalizing. Use your actual reviewer/agent name; "
        "do not invent a human identity.\n\n"
        "Return only the exact review-file contents in one fenced text block, with "
        "no prose or narration outside the block and no extra lines inside it, in "
        "this format:\n\n"
        "Reviewer: <your actual reviewer/agent name>\n"
        f"SHA256: {digest}\n"
        f"{indices[0]}:ACCEPT\n"
        f"{indices[min(1, len(indices) - 1)]}:REJECT:concise reason\n\n"
        "Use only ACCEPT or REJECT. Never merge candidates or write any files, "
        "especially *_train.txt."
    )
    rendered_blocks = []
    for index, block in chunk["blocks"]:
        rendered_blocks.append(
            f"===== BEGIN BLOCK {index} | sha256={block_sha256(block)} =====\n"
            + "\n".join(block)
            + f"\n===== END BLOCK {index} ====="
        )
    return (
        f"{instructions}\n\n"
        + "\n\n".join(standards)
        + "\n\n"
        + "\n\n".join(brief_texts)
        + "\n\n"
        + f"===== BEGIN SUPPLIED BLOCK SUBSET ({len(indices)} of {block_count} blocks) =====\n"
        + "\n\n".join(rendered_blocks)
        + "\n===== END SUPPLIED BLOCK SUBSET =====\n"
    )


class ReviewRunner:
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
        self.require_v2 = bool(getattr(args, "require_v2", False))
        max_blocks = getattr(
            args, "max_blocks_per_request", DEFAULT_MAX_BLOCKS_PER_REQUEST
        )
        if max_blocks is None:
            max_blocks = DEFAULT_MAX_BLOCKS_PER_REQUEST
        if isinstance(max_blocks, bool) or not isinstance(max_blocks, int) or max_blocks < 1:
            raise ValueError("max_blocks_per_request must be a positive integer")
        self.max_blocks_per_request = max_blocks
        chunk_workers = getattr(args, "chunk_workers", DEFAULT_CHUNK_WORKERS)
        if chunk_workers is None:
            chunk_workers = DEFAULT_CHUNK_WORKERS
        if (isinstance(chunk_workers, bool)
                or not isinstance(chunk_workers, int) or chunk_workers < 1):
            raise ValueError("chunk_workers must be a positive integer")
        self.chunk_workers = chunk_workers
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
                        if isinstance(event.get("error"), dict):
                            msg = event["error"].get("message") or str(event["error"])
                            raise ApiError(resp.status, self.redact(msg))
                        continue
                    delta = (choices[0] or {}).get("delta") or {}
                    content = delta.get("content")
                    if content and on_content:
                        on_content(content)
            return {}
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
            REVIEW_AGENT,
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
        timed_out = threading.Event()
        timeout_seconds = CLI_TIMEOUT_SECONDS

        def kill_after_timeout():
            timed_out.set()
            try:
                process.kill()
            except OSError:
                pass

        timer = None
        if isinstance(timeout_seconds, (int, float)) and timeout_seconds > 0:
            timer = threading.Timer(timeout_seconds, kill_after_timeout)
            timer.daemon = True
            timer.start()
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
                    cli_error = (
                        error.get("message", str(error))
                        if isinstance(error, dict)
                        else str(error)
                    )
                    continue
                if event.get("type") == "text":
                    part = event.get("part") or {}
                    content = part.get("text") or event.get("text")
                    if content and on_content:
                        on_content(content)
            return_code = process.wait()
            stderr_thread.join(timeout=2)
            if timed_out.is_set():
                raise ApiError(
                    0,
                    f"OpenCode CLI timed out after {timeout_seconds}s",
                )
            if cli_error or return_code:
                detail = cli_error or "\n".join(stderr_tail[-5:]) or \
                    f"OpenCode CLI exited with status {return_code}"
                raise ApiError(0, self.redact(detail))
            return {}
        except OSError as exc:
            raise ApiError(0, f"OpenCode CLI I/O error: {exc}") from exc
        finally:
            if timer is not None:
                timer.cancel()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            stderr_thread.join(timeout=2)

    def retry_for_api_error(self, exc, expert, brief_label="", indent=0):
        detail = self.redact(exc.detail)
        text = detail.lower()
        auth_error = any(
            word in text
            for word in ("unauthorized", "forbidden", "authentication", "api key",
                         "not connected", "expired", "invalid key")
        )
        print_status(
            "api_error",
            f"{expert} / {brief_label} | "
            f"{exc.status or ('authentication' if auth_error else 'CLI')} | {detail}",
            indent,
        )
        usage = exc.status in (429, 402) or any(
            word in text
            for word in ("quota", "usage limit", "rate limit", "resource exhausted")
        )
        if usage:
            if self.usage_attempt < len(USAGE_WAIT_SCHEDULE):
                wait_seconds = USAGE_WAIT_SCHEDULE[self.usage_attempt]
            else:
                wait_seconds = 5 * 60 * 60
            self.usage_attempt += 1
            return "wait_usage", wait_seconds
        if auth_error or exc.status in (401, 403):
            return "auth_wait", 60
        configuration_error = any(
            word in text
            for word in ("unknown model", "model not found", "invalid model", "unknown provider")
        )
        if configuration_error or exc.status in (400, 404):
            return "stop", 0
        transient = (
            exc.status in TRANSIENT_HTTP_STATUSES
            or bool(TRANSIENT_HTTP_STATUS_RE.search(text))
            or any(word in text for word in TRANSIENT_ERROR_PHRASES)
        )
        if transient:
            if self.transient_attempt >= len(TRANSIENT_WAIT_SCHEDULE):
                print_status(
                    "api_error",
                    f"{expert} / {brief_label} | transient retries exhausted | {detail}",
                    indent + 1,
                )
                return "stop", 0
            wait_seconds = TRANSIENT_WAIT_SCHEDULE[self.transient_attempt]
            self.transient_attempt += 1
            return "wait_server", wait_seconds
        return "stop", 0

    def _request_review_text(self, prompt, expert, brief_label, api_state, indent=2):
        """Run one prompt with the existing API retry/fallback policy."""
        parts = []

        def on_content(chunk):
            parts.append(chunk)

        while True:
            parts.clear()
            try:
                print_status("streaming", f"{expert} | chunk request", indent)
                self.request(prompt, on_content)
                return "".join(parts)
            except ApiError as exc:
                api_state["retries"] += 1
                if api_state["retries"] > MAX_API_ERROR_RETRIES:
                    print_status(
                        "review_failed",
                        f"{expert} - giving up after {MAX_API_ERROR_RETRIES} API "
                        f"error retries: {self.redact(exc.detail)}",
                        indent + 1,
                    )
                    return None
                detail = self.redact(exc.detail)
                if self.switch_to_fallback_model(exc):
                    print_status(
                        "api_error",
                        f"{expert} / {brief_label} - {detail}",
                        indent + 1,
                    )
                    continue
                action, wait_seconds = self.retry_for_api_error(
                    exc, expert, brief_label, indent=indent + 1
                )
                if action == "stop":
                    print_status(
                        "review_failed",
                        f"{expert} / {brief_label} - not retrying: {detail}",
                        indent + 1,
                    )
                    return None
                if action == "auth_wait":
                    wait_seconds = 60
                if self.enter_queue is None:
                    print_status(
                        "review_failed",
                        f"{expert} / {brief_label} - retry required but no retry queue",
                        indent + 1,
                    )
                    return None
                probe_internet(indent=indent + 2)
                retry_now = self.enter_queue.wait_enter_or_seconds(
                    wait_seconds,
                    "usage limit"
                    if action == "wait_usage"
                    else (
                        "authentication error; update .env.local if the key changed"
                        if action == "auth_wait"
                        else "transient server error"
                    ),
                    indent=indent + 2,
                )
                if retry_now is None:
                    return None
                if action == "auth_wait":
                    try:
                        self.refresh_credentials()
                    except ValueError as reload_error:
                        print_status("configuration_error", str(reload_error), indent + 2)
                        return None
                continue

    def review_expert_chunked(self, expert, brief_paths, brief_label, dirty_path,
                              review_path, output_name, state, primary_reviewer=None):
        """Review a large candidate in bounded block subsets and merge the results."""
        from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
        chunks = make_block_chunks(state["blocks"], self.max_blocks_per_request)
        model_label = (
            self.model
            if self.transport == "openai"
            else self.cli_model().replace("opencode/", "", 1)
        )
        mode_label = (
            "openai API" if self.transport == "openai" else f"{REVIEW_AGENT} agent"
        )
        mode_text = "second review" if self.require_v2 else "primary review"
        api_state = {"retries": 0}
        invalid_attempts = 0
        last_error = ""
        chunk_results_by_number = {}
        canonical = {"reviewer": None}
        canonical_lock = threading.Lock()
        progress_lock = threading.Lock()
        progress = {"completed": 0, "failed": 0}
        total_chunks = len(chunks)

        # Resume any chunks already persisted by an interrupted run.
        for chunk_number, chunk in enumerate(chunks, 1):
            cached = load_chunk_checkpoint(
                expert, output_name, state["digest"],
                self.max_blocks_per_request, chunk_number, chunk,
            )
            if cached is None:
                continue
            if (self.require_v2 and primary_reviewer
                    and cached["reviewer"].strip().lower()
                    == primary_reviewer.strip().lower()):
                print_status(
                    "verdict_rejected",
                    f"{expert} - cached chunk {chunk_number} uses the primary "
                    f"reviewer {primary_reviewer!r}; discarding checkpoint",
                    2,
                )
                try:
                    checkpoint_file_path(
                        expert, output_name, state["digest"],
                        self.max_blocks_per_request, chunk_number,
                    ).unlink()
                except OSError:
                    pass
                continue
            if canonical["reviewer"] is None:
                canonical["reviewer"] = cached["reviewer"]
            if cached["reviewer"] != canonical["reviewer"]:
                try:
                    checkpoint_file_path(
                        expert, output_name, state["digest"],
                        self.max_blocks_per_request, chunk_number,
                    ).unlink()
                except OSError:
                    pass
                continue
            chunk_results_by_number[chunk_number] = cached
            progress["completed"] += 1

        print_status(
            "opening_request",
            f"{expert} | {mode_text} | blocks={state['block_count']} in "
            f"{total_chunks} chunks (max {self.max_blocks_per_request}/request, "
            f"workers={self.chunk_workers}) | {model_label} - {mode_label}",
            1,
        )
        if chunk_results_by_number:
            print_status(
                "review_selected",
                f"{expert} | resume: {len(chunk_results_by_number)}/{total_chunks} "
                f"chunks cached",
                2,
            )

        def worker(chunk_number, chunk):
            chunk_invalid = 0
            chunk_error = ""
            print_status(
                "opening_request",
                f"{expert} | chunk {chunk_number}/{total_chunks} | "
                f"blocks {chunk['start']}-{chunk['end']} ({len(chunk['indices'])})",
                2,
            )
            last_prompt_reviewer = None
            prompt = None
            while chunk_invalid < MAX_INVALID_OUTPUT_ATTEMPTS:
                with canonical_lock:
                    expected_reviewer = canonical["reviewer"]
                if prompt is None or expected_reviewer != last_prompt_reviewer:
                    prompt = build_chunk_review_prompt(
                        expert,
                        brief_paths,
                        chunk,
                        chunk_number,
                        total_chunks,
                        state["digest"],
                        state["block_count"],
                        require_v2=self.require_v2,
                        primary_reviewer=primary_reviewer,
                        expected_reviewer=expected_reviewer,
                    )
                    last_prompt_reviewer = expected_reviewer
                response_text = self._request_review_text(
                    prompt,
                    expert,
                    brief_label,
                    api_state,
                    indent=3,
                )
                if response_text is None:
                    return "api_failed", None
                try:
                    current = read_candidate_state(dirty_path)
                except ReviewError as exc:
                    current = None
                    chunk_error = str(exc)
                if current is None or current["digest"] != state["digest"]:
                    chunk_error = (
                        chunk_error
                        if current is None
                        else "dirty-data.txt changed during review; verdicts are stale"
                    )
                    print_status(
                        "hash_mismatch",
                        f"{expert} - {chunk_error}; discarding output",
                        3,
                    )
                    return "stale", None
                try:
                    review_text = extract_review_text(response_text)
                    parsed_chunk = parse_chunk_review_text(
                        review_text,
                        state["digest"],
                        chunk["indices"],
                    )
                except ReviewHashMismatch as exc:
                    chunk_invalid += 1
                    chunk_error = str(exc)
                    print_status(
                        "hash_mismatch",
                        f"{expert} - chunk {chunk_number}: {exc}; rejecting output",
                        3,
                    )
                except ReviewError as exc:
                    chunk_invalid += 1
                    chunk_error = str(exc)
                    print_status(
                        "verdict_rejected",
                        f"{expert} - chunk {chunk_number}: {exc}; rejecting output",
                        3,
                    )
                else:
                    with canonical_lock:
                        if canonical["reviewer"] is None:
                            canonical["reviewer"] = parsed_chunk["reviewer"]
                        elif parsed_chunk["reviewer"] != canonical["reviewer"]:
                            chunk_invalid += 1
                            chunk_error = (
                                f"chunk reviewer {parsed_chunk['reviewer']!r} does "
                                f"not match {canonical['reviewer']!r}"
                            )
                            print_status(
                                "verdict_rejected",
                                f"{expert} - chunk {chunk_number}: {chunk_error}; "
                                "rejecting output",
                                3,
                            )
                            continue
                    try:
                        save_chunk_checkpoint(
                            expert, output_name, state["digest"],
                            self.max_blocks_per_request, chunk_number, chunk,
                            parsed_chunk,
                        )
                    except OSError as exc:
                        print_status(
                            "review_failed",
                            f"{expert} - cannot save checkpoint for chunk "
                            f"{chunk_number}: {exc}",
                            3,
                        )
                    with progress_lock:
                        progress["completed"] += 1
                    chunk_accepts = sum(
                        1 for verdict in parsed_chunk["verdicts"].values()
                        if verdict == "ACCEPT"
                    )
                    detail = (
                        f"{expert} | chunk {chunk_number}/{total_chunks} | "
                        f"blocks {chunk['start']}-{chunk['end']} | "
                        f"accept={chunk_accepts} "
                        f"reject={len(parsed_chunk['verdicts']) - chunk_accepts} | "
                        f"completed={progress['completed']}/{total_chunks} "
                        f"failed={progress['failed']}"
                    )
                    print_status("review_selected", detail, 2)
                    return "ok", parsed_chunk
                print_status(
                    "invalid_output_retry",
                    f"{expert} - chunk {chunk_number} attempt {chunk_invalid} / "
                    f"{MAX_INVALID_OUTPUT_ATTEMPTS}",
                    3,
                )
            with progress_lock:
                progress["failed"] += 1
                completed = progress["completed"]
                failed = progress["failed"]
            print_status(
                "review_failed",
                f"{expert} - chunk {chunk_number} invalid after "
                f"{MAX_INVALID_OUTPUT_ATTEMPTS} attempts: {chunk_error} | "
                f"completed={completed}/{total_chunks} failed={failed}",
                2,
            )
            return "failed", None

        while invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
            missing = [
                (number, chunk)
                for number, chunk in enumerate(chunks, 1)
                if number not in chunk_results_by_number
            ]
            restart = False
            failed = False
            if missing:
                executor = ThreadPoolExecutor(max_workers=self.chunk_workers)
                futures = {}
                try:
                    for number, chunk in missing:
                        future = executor.submit(worker, number, chunk)
                        futures[future] = number
                    pending = set(futures)
                    while pending:
                        done, pending = wait(pending, return_when=FIRST_COMPLETED)
                        for future in done:
                            number = futures[future]
                            try:
                                status, result = future.result()
                            except Exception as exc:
                                print_status(
                                    "review_failed",
                                    f"{expert} - chunk {number} crashed: {exc}",
                                    2,
                                )
                                status, result = "failed", None
                            if status == "ok":
                                chunk_results_by_number[number] = result
                            elif status == "stale":
                                restart = True
                                for other in pending:
                                    other.cancel()
                                pending = set()
                                break
                            elif status == "api_failed":
                                failed = True
                                for other in pending:
                                    other.cancel()
                                pending = set()
                                break
                            else:
                                failed = True
                finally:
                    executor.shutdown(wait=True, cancel_futures=True)

            if restart:
                # Let review_expert re-read the new candidate and retry with a
                # fresh hash instead of retrying chunks against stale bytes.
                return "stale"
            if failed:
                missing_count = total_chunks - len(chunk_results_by_number)
                print_status(
                    "review_failed",
                    f"{expert} - {missing_count} chunk(s) failed; "
                    f"completed={len(chunk_results_by_number)}/{total_chunks} "
                    f"failed={missing_count} cached for resume",
                    1,
                )
                return False

            chunk_results = [
                chunk_results_by_number[number]
                for number in range(1, total_chunks + 1)
                if number in chunk_results_by_number
            ]
            try:
                parsed = combine_chunk_reviews(
                    chunk_results, state["digest"], state["block_count"]
                )
            except ReviewHashMismatch as exc:
                invalid_attempts += 1
                last_error = str(exc)
                print_status("hash_mismatch", f"{expert} - {exc}; rejecting output", 2)
                continue
            except ReviewError as exc:
                invalid_attempts += 1
                last_error = str(exc)
                print_status(
                    "verdict_rejected", f"{expert} - {exc}; rejecting output", 2
                )
                clear_review_checkpoints(expert, output_name)
                chunk_results_by_number.clear()
                with progress_lock:
                    progress["completed"] = 0
                    progress["failed"] = 0
                with canonical_lock:
                    canonical["reviewer"] = None
                continue

            if self.require_v2 and primary_reviewer:
                if parsed["reviewer"].strip().lower() == primary_reviewer.strip().lower():
                    invalid_attempts += 1
                    last_error = (
                        "second review must use a different reviewer identity "
                        f"from primary review ({primary_reviewer})"
                    )
                    print_status(
                        "verdict_rejected",
                        f"{expert} - {last_error}; rejecting output",
                        2,
                    )
                    clear_review_checkpoints(expert, output_name)
                    chunk_results_by_number.clear()
                    with progress_lock:
                        progress["completed"] = 0
                        progress["failed"] = 0
                    with canonical_lock:
                        canonical["reviewer"] = None
                    continue

            try:
                final_state = read_candidate_state(dirty_path)
            except ReviewError as exc:
                invalid_attempts += 1
                last_error = str(exc)
                print_status("hash_mismatch", f"{expert} - {exc}", 2)
                continue
            if final_state["digest"] != state["digest"]:
                print_status(
                    "hash_mismatch",
                    f"{expert} - dirty-data.txt changed before review file write; "
                    "discarding stale chunks",
                    2,
                )
                return "stale"

            try:
                write_review_file(review_path, parsed["text"])
            except (OSError, ValueError) as exc:
                print_status("review_failed", f"{expert} - cannot write review: {exc}", 2)
                return False
            clear_review_checkpoints(expert, output_name)

            accepts = sum(1 for verdict in parsed["verdicts"].values()
                          if verdict == "ACCEPT")
            rejects = parsed["block_count"] - accepts
            print_status(
                "review_complete",
                f"{expert} | {mode_text} | {output_name} | blocks={parsed['block_count']} "
                f"accept={accepts} reject={rejects} sha256={parsed['sha256']}",
                2,
            )
            return True

        print_status(
            "review_failed",
            f"{expert} - no valid review after {MAX_INVALID_OUTPUT_ATTEMPTS} attempts"
            + (f": {last_error}" if last_error else ""),
            1,
        )
        return False

    def review_expert(self, expert, brief_paths, cli_path=None):
        validate_expert_name(expert)
        expert_dir = (EXPERTS_DIR / expert).resolve()
        if not path_is_within(expert_dir, EXPERTS_DIR):
            raise ValueError(f"expert path escapes experts directory: {expert!r}")
        dirty_path = expert_dir / "dirty-data.txt"
        output_name = review_filename(self.require_v2)
        review_path = expert_dir / output_name
        if review_path.name.endswith("_train.txt") or review_path.name == "train.txt":
            raise ValueError("review output path must never be a training file")
        brief_paths = list(brief_paths or [])
        brief_label = ", ".join(Path(path).name for path in brief_paths) or "no brief"

        if not dirty_path.is_file():
            print_status(
                "review_failed",
                f"{expert} / {brief_label} - missing dirty-data.txt",
            )
            return False
        if cli_path is not None:
            self.cli_path = cli_path

        invalid_attempts = 0
        api_retries = 0
        last_error = ""
        primary_reviewer = load_reviewer_name(expert_dir / REVIEW_FILENAME) \
            if self.require_v2 else None
        reported_primary = None

        while invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
            try:
                state = read_candidate_state(dirty_path)
            except ReviewError as exc:
                print_status("review_failed", f"{expert} / {brief_label} - {exc}", 1)
                return False

            if self.require_v2:
                primary_reviewer = load_reviewer_name(
                    expert_dir / REVIEW_FILENAME
                ) or primary_reviewer
                if primary_reviewer and primary_reviewer != reported_primary:
                    reported_primary = primary_reviewer

            if state["block_count"] > self.max_blocks_per_request:
                chunked_result = self.review_expert_chunked(
                    expert,
                    brief_paths,
                    brief_label,
                    dirty_path,
                    review_path,
                    output_name,
                    state,
                    primary_reviewer=primary_reviewer,
                )
                if chunked_result == "stale":
                    invalid_attempts += 1
                    last_error = (
                        "dirty-data.txt changed during review; verdicts are stale"
                    )
                    print_status(
                        "hash_mismatch",
                        f"{expert} - {last_error}; discarding cached progress",
                        2,
                    )
                    if invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
                        print_status(
                            "invalid_output_retry",
                            f"{expert} - attempt {invalid_attempts} / "
                            f"{MAX_INVALID_OUTPUT_ATTEMPTS}; retrying with fresh SHA",
                            2,
                        )
                    continue
                return bool(chunked_result)

            prompt = build_review_prompt(
                expert,
                brief_paths,
                state["text"],
                state["digest"],
                state["block_count"],
                require_v2=self.require_v2,
                primary_reviewer=primary_reviewer,
            )
            model_label = (
                self.model
                if self.transport == "openai"
                else self.cli_model().replace("opencode/", "", 1)
            )
            mode_label = (
                "openai API"
                if self.transport == "openai"
                else f"{REVIEW_AGENT} agent"
            )
            mode_text = "second review" if self.require_v2 else "primary review"
            print_status(
                "opening_request",
                f"{expert} | {mode_text} | blocks={state['block_count']} | "
                f"{model_label} - {mode_label}",
                1,
            )
            chunks = []

            def on_content(chunk):
                chunks.append(chunk)

            try:
                print_status("streaming", f"{expert} | {mode_text}", 2)
                self.request(prompt, on_content)
            except ApiError as exc:
                api_retries += 1
                if api_retries > MAX_API_ERROR_RETRIES:
                    print_status(
                        "review_failed",
                        f"{expert} - giving up after {MAX_API_ERROR_RETRIES} API "
                        f"error retries: {self.redact(exc.detail)}",
                        3,
                    )
                    return False
                detail = self.redact(exc.detail)
                if self.switch_to_fallback_model(exc):
                    print_status(
                        "api_error",
                        f"{expert} / {brief_label} - {detail}",
                        3,
                    )
                    continue
                action, wait_seconds = self.retry_for_api_error(
                    exc, expert, brief_label, indent=3
                )
                if action == "stop":
                    print_status(
                        "review_failed",
                        f"{expert} / {brief_label} - not retrying: {detail}",
                        3,
                    )
                    return False
                if action == "auth_wait":
                    wait_seconds = 60
                if self.enter_queue is None:
                    print_status(
                        "review_failed",
                        f"{expert} / {brief_label} - retry required but no retry queue",
                        3,
                    )
                    return False
                probe_internet(indent=4)
                retry_now = self.enter_queue.wait_enter_or_seconds(
                    wait_seconds,
                    "usage limit"
                    if action == "wait_usage"
                    else (
                        "authentication error; update .env.local if the key changed"
                        if action == "auth_wait"
                        else "transient server error"
                    ),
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

            # Re-read the exact candidate bytes after the response. If it
            # changed mid-review, reject these verdicts as stale.
            try:
                current = read_candidate_state(dirty_path)
            except ReviewError as exc:
                current = None
                last_error = str(exc)
            if current is None or current["digest"] != state["digest"]:
                invalid_attempts += 1
                last_error = (
                    last_error
                    if current is None
                    else "dirty-data.txt changed during review; verdicts are stale"
                )
                print_status(
                    "hash_mismatch",
                    f"{expert} - {last_error}; discarding output",
                    3,
                )
                if invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
                    print_status(
                        "invalid_output_retry",
                        f"{expert} - attempt {invalid_attempts} / "
                        f"{MAX_INVALID_OUTPUT_ATTEMPTS}; retrying",
                        3,
                    )
                continue

            response_text = "".join(chunks)
            try:
                review_text = extract_review_text(response_text)
                parsed = parse_review_text(
                    review_text, state["digest"], state["block_count"]
                )
            except ReviewHashMismatch as exc:
                invalid_attempts += 1
                last_error = str(exc)
                print_status(
                    "hash_mismatch",
                    f"{expert} - {exc}; rejecting output",
                    3,
                )
                if invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
                    print_status(
                        "invalid_output_retry",
                        f"{expert} - attempt {invalid_attempts} / "
                        f"{MAX_INVALID_OUTPUT_ATTEMPTS}; retrying",
                        3,
                    )
                continue
            except ReviewError as exc:
                invalid_attempts += 1
                last_error = str(exc)
                print_status(
                    "verdict_rejected",
                    f"{expert} - {exc}; rejecting output",
                    3,
                )
                if invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
                    print_status(
                        "invalid_output_retry",
                        f"{expert} - attempt {invalid_attempts} / "
                        f"{MAX_INVALID_OUTPUT_ATTEMPTS}; retrying",
                        3,
                    )
                continue

            if self.require_v2 and primary_reviewer:
                if parsed["reviewer"].strip().lower() == primary_reviewer.strip().lower():
                    invalid_attempts += 1
                    last_error = (
                        "second review must use a different reviewer identity "
                        f"from primary review ({primary_reviewer})"
                    )
                    print_status(
                        "verdict_rejected",
                        f"{expert} - {last_error}; rejecting output",
                        3,
                    )
                    if invalid_attempts < MAX_INVALID_OUTPUT_ATTEMPTS:
                        print_status(
                            "invalid_output_retry",
                            f"{expert} - attempt {invalid_attempts} / "
                            f"{MAX_INVALID_OUTPUT_ATTEMPTS}; retrying",
                            3,
                        )
                    continue

            # Final hash check right before writing the verdict file.
            try:
                final_state = read_candidate_state(dirty_path)
            except ReviewError as exc:
                invalid_attempts += 1
                last_error = str(exc)
                print_status("hash_mismatch", f"{expert} - {exc}", 3)
                continue
            if final_state["digest"] != state["digest"]:
                invalid_attempts += 1
                last_error = "dirty-data.txt changed before review file write"
                print_status("hash_mismatch", f"{expert} - {last_error}", 3)
                continue

            try:
                write_review_file(review_path, parsed["text"])
            except (OSError, ValueError) as exc:
                print_status("review_failed", f"{expert} - cannot write review: {exc}", 3)
                return False
            clear_review_checkpoints(expert, output_name)

            accepts = sum(1 for verdict in parsed["verdicts"].values()
                          if verdict == "ACCEPT")
            rejects = parsed["block_count"] - accepts
            print_status(
                "review_complete",
                f"{expert} | {mode_text} | {output_name} | blocks={parsed['block_count']} "
                f"accept={accepts} reject={rejects} sha256={parsed['sha256']}",
                2,
            )
            return True

        print_status(
            "review_failed",
            f"{expert} - no valid review after {MAX_INVALID_OUTPUT_ATTEMPTS} attempts"
            + (f": {last_error}" if last_error else ""),
            1,
        )
        return False


# Backwards-friendly alias matching generate_dirty_data's runner naming.
DirtyDataReviewRunner = ReviewRunner


def discover_targets(args):
    """Mirror generate_dirty_data.discover_targets brief/expert validation."""
    with (REPO / "data" / "experts.json").open("r", encoding="utf-8") as handle:
        registry = json.load(handle)

    known_experts = {item["name"] for item in registry["experts"]}
    enabled = {item["name"] for item in registry["experts"] if item.get("enabled")}
    selected_list = []
    for raw_name in getattr(args, "expert", None) or []:
        validate_expert_name(raw_name)
        if raw_name not in known_experts:
            raise ValueError(f"unknown expert: {raw_name}")
        if raw_name not in selected_list:
            selected_list.append(raw_name)
    selected_experts = set(selected_list)
    all_briefs = getattr(args, "all_briefs", False)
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
    for raw in getattr(args, "brief", None) or []:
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


def group_targets(targets):
    """Group (expert, brief) pairs into ordered (expert, brief_paths) targets."""
    order = []
    grouped = {}
    for expert, path in targets:
        if expert not in grouped:
            grouped[expert] = []
            order.append(expert)
        if path is not None and path not in grouped[expert]:
            grouped[expert].append(path)
    return [(expert, tuple(grouped[expert])) for expert in order]


def discover_review_targets(args):
    """Select review targets per expert from briefs or selected/all experts."""
    briefs = getattr(args, "brief", None) or []
    all_briefs = getattr(args, "all_briefs", False)
    selected = getattr(args, "expert", None) or []
    if briefs or all_briefs:
        return group_targets(discover_targets(args))

    with (REPO / "data" / "experts.json").open("r", encoding="utf-8") as handle:
        registry = json.load(handle)
    known_experts = {item["name"] for item in registry["experts"]}
    enabled = {item["name"] for item in registry["experts"] if item.get("enabled")}
    selected_list = []
    for raw_name in selected:
        validate_expert_name(raw_name)
        if raw_name not in known_experts:
            raise ValueError(f"unknown expert: {raw_name}")
        if raw_name not in selected_list:
            selected_list.append(raw_name)
    chosen = selected_list or sorted(enabled)
    targets = []
    for expert in chosen:
        validate_expert_name(expert)
        expert_dir = (EXPERTS_DIR / expert).resolve()
        if not path_is_within(expert_dir, EXPERTS_DIR):
            raise ValueError(f"expert path escapes experts directory: {expert!r}")
        briefs_found = []
        directory = expert_dir / "training_briefs"
        if directory.is_dir():
            for path in sorted(directory.iterdir()):
                if not path.is_file() or path.suffix.lower() not in (".txt", ".md"):
                    continue
                if not path_is_within(path, directory):
                    raise ValueError(f"brief path escapes brief directory: {path}")
                briefs_found.append(path.resolve())
        targets.append((expert, tuple(briefs_found)))
    if not targets:
        raise ValueError("no experts selected")
    return targets


def positive_int(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected a positive integer: {value!r}") from exc
    if number < 1:
        raise argparse.ArgumentTypeError(f"expected a positive integer: {value!r}")
    return number


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--max-blocks-per-request",
        type=positive_int,
        default=DEFAULT_MAX_BLOCKS_PER_REQUEST,
        help="maximum candidate blocks per review request before chunking "
             f"(default: {DEFAULT_MAX_BLOCKS_PER_REQUEST})",
    )
    parser.add_argument(
        "--chunk-workers",
        type=positive_int,
        default=DEFAULT_CHUNK_WORKERS,
        help="parallel chunk requests for chunked reviews "
             f"(default: {DEFAULT_CHUNK_WORKERS})",
    )
    parser.add_argument("--brief", action="append", default=[],
                        help="brief path used for context; repeatable")
    parser.add_argument("--all-briefs", action="store_true",
                        help="select all briefs for selected or enabled experts")
    parser.add_argument("--expert", action="append", default=[],
                        help="expert name; repeatable (default: enabled experts)")
    parser.add_argument("--require-v2", action="store_true",
                        help="write dirty-data.review_v2.txt as an independent second review")
    parser.add_argument("--model", default=None,
                        help="model id (or set OPENCODE_MODEL); default: opencode/big-pickle")
    parser.add_argument("--fallback-model", default=None,
                        help="fallback model if primary unavailable (or OPENCODE_FALLBACK_MODEL)")
    parser.add_argument("--transport", default=None,
                        choices=["opencode", "openai"],
                        help="review transport: opencode CLI (default) or openai-compatible HTTP")
    parser.add_argument("--base-url", default=None,
                        help="OpenAI-compatible base URL (e.g. https://host/v1) for --transport openai")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main():
    args = build_parser().parse_args()
    try:
        load_local_env()
    except ValueError as exc:
        print_status("configuration_error", str(exc))
        return 2
    try:
        targets = discover_review_targets(args)
    except ValueError as exc:
        print_status("configuration_error", str(exc))
        return 2

    print_status("brief_discovery", f"{len(targets)} selected")
    for expert, briefs in targets:
        labels = ", ".join(Path(path).name for path in briefs) or "expert target"
        print_status("review_selected", f"{expert} / {labels}", 1)

    if args.dry_run:
        for expert, _briefs in targets:
            dirty_path = EXPERTS_DIR / expert / "dirty-data.txt"
            try:
                state = read_candidate_state(dirty_path)
                print_status(
                    "review_ready",
                    f"{expert} | blocks={state['block_count']} "
                    f"sha256={state['digest']} -> {review_filename(args.require_v2)}",
                    1,
                )
            except ReviewError as exc:
                print_status("review_failed", f"{expert} - {exc}", 1)
        print_status("dry_run_complete", "no API requests or review writes made")
        return 0

    transport = (
        args.transport
        or os.environ.get("OPENCODE_TRANSPORT", "").strip()
        or "opencode"
    )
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
    runner = ReviewRunner(args, enter_queue)
    cli_path = None
    if runner.transport == "opencode":
        try:
            cli_path = runner.resolve_cli()
        except ApiError as exc:
            print_status(
                "worker_stopped",
                f"OpenCode CLI setup failed: {runner.redact(exc.detail)}",
            )
            enter_queue.stop()
            return 2
    else:
        print_status(
            "opencode_cli_ready",
            f"transport=openai model={runner.model} base={runner.base_url}",
        )

    completed = failed = 0
    try:
        for expert, briefs in targets:
            if runner.review_expert(expert, briefs, cli_path):
                completed += 1
            else:
                failed += 1
    except KeyboardInterrupt:
        print()
        print_status(
            "worker_stopped",
            "Ctrl+C received; stopping review",
            enter_queue.interrupt_indent(),
        )
    finally:
        enter_queue.stop()
    if failed:
        print_status(
            "run_incomplete",
            f"{completed}/{len(targets)} reviewed; {failed} failed",
        )
        return 1
    print_status("run_complete", f"all {len(targets)} experts reviewed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
