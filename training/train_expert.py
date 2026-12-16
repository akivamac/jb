"""
Train a specialist expert model.

Usage:
  python3 train_expert.py --name greeting --steps 2000
  python3 train_expert.py --name greeting --steps 2000 --layers 3 --dim 128
  python3 train_expert.py --name greeting --steps 1000 --resume
  python3 train_expert.py --name greeting --steps 5000 --push 1000 --sample 500
  python3 train_expert.py --name tree --steps 2000 --window 4 --conversations
  python3 train_expert.py --name tree --steps 2000 --stop-at-loss 0.05 --stop-sigma 3.0 --tag "v2 run"

By default the sampler gives new data priority: with probability --recent-prob
(default 0.5) it draws from the token/group range covering the last
--recent-blocks blocks (default 100) of the training file. Use --recent-prob 0
to disable and restore uniform sampling, or --recent-steps K to limit the bias
to the first K steps (default 0 = all steps).

Looks for training data at: data/experts/{name}/{name}_train.txt
Saves model to:             data/experts/{name}/{name}.npz

--backend selects the engine: mlx=Apple GPU via training/model_mlx.py (default),
numpy=CPU via training/model.py (always available).
"""

import numpy as np
import bisect
import json
import os
import sys
import argparse
import time
import math
import signal
import fcntl
import shlex
import subprocess
import traceback

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tokenizer import Tokenizer
from console_watch import mom_on_console
from corpus import encode_training_data
from console_progress import TrainingConsole

BACKEND = 'mlx'

def set_backend(backend):
    global BACKEND
    BACKEND = backend

def get_model_class():
    """Return the JoeBrain class for the active backend (mlx=GPU or numpy)."""
    if BACKEND == 'numpy':
        from model import JoeBrain
    else:
        from model_mlx import JoeBrain
    return JoeBrain

BASE = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data')
TOK_PATH = os.path.join(BASE, 'tokenizer.json')
def _lock_path(name):
    return os.path.join(BASE, 'experts', name, "training.lock")
REPO = os.path.dirname(os.path.dirname(__file__))


def _read_lock_pid(lock_path):
    try:
        with open(lock_path) as f:
            text = f.read().strip()
        return int(text) if text else None
    except (OSError, ValueError):
        return None


def _get_pid_cmdline(pid):
    try:
        result = subprocess.run(['ps', '-p', str(pid), '-o', 'args='],
                                capture_output=True, text=True, timeout=2)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            cmdline = f.read().replace(b'\x00', b' ').decode('utf-8', 'replace').strip()
        return cmdline or None
    except Exception:
        return None


def _cmdline_matches_expert(cmdline, expert_name=None):
    try:
        parts = shlex.split(cmdline)
    except ValueError:
        parts = cmdline.split()
    if not any(os.path.basename(part) == 'train_expert.py' for part in parts):
        return False
    if expert_name is None:
        return True
    for index, part in enumerate(parts):
        if part == '--name' and index + 1 < len(parts):
            return parts[index + 1] == expert_name
        if part.startswith('--name='):
            return part.split('=', 1)[1] == expert_name
    return False


def is_pid_running(pid, expert_name=None):
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    cmdline = _get_pid_cmdline(pid)
    if not cmdline:
        return False
    return _cmdline_matches_expert(cmdline, expert_name)


def get_running_train_pid(name):
    lock_path = _lock_path(name)
    if not os.path.exists(lock_path):
        return None
    pid = _read_lock_pid(lock_path)
    if pid is not None and pid != os.getpid() and is_pid_running(pid, name):
        return pid
    return None


def _append_log(log_path, line):
    if not log_path:
        return
    try:
        with open(log_path, 'a') as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            lf.write(line)
            lf.flush()
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def acquire_lock(name, log_path=None):
    """Atomically acquire this expert's lock, stopping any prior trainer first.

    Uses flock held for the process lifetime so concurrent launches cannot both
    train, while keeping the PID in the lock file for dashboard compatibility.
    """
    lock_path = _lock_path(name)
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    signaled = set()
    deadline = time.time() + 180
    while True:
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            pid = _read_lock_pid(lock_path)
            if pid is not None and pid != os.getpid() and is_pid_running(pid, name):
                if pid not in signaled:
                    print(f"[INFO] Found existing training (PID {pid}). Signaling to save and stop...")
                    _append_log(
                        log_path,
                        f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] STOP_PREV: signaling PID {pid} to stop\n",
                    )
                    signaled.add(pid)
                    try:
                        os.kill(pid, signal.SIGUSR1)
                    except OSError as e:
                        print(f"[WARN] Could not signal previous: {e}")
                if time.time() > deadline:
                    print("[WARN] Previous did not exit gracefully; forcing...")
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
                    time.sleep(2)
                    deadline = time.time() + 30
            time.sleep(0.2)
            continue

        try:
            path_stat = os.stat(lock_path)
            fd_stat = os.fstat(fd)
        except OSError:
            os.close(fd)
            continue
        if (path_stat.st_dev, path_stat.st_ino) != (fd_stat.st_dev, fd_stat.st_ino):
            os.close(fd)
            continue

        # Handle a legacy trainer that did not hold the flock.
        old_pid = None
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            content = os.read(fd, 64).decode('utf-8', 'replace').strip()
            if content:
                old_pid = int(content)
        except (OSError, ValueError):
            old_pid = None
        if old_pid is not None and old_pid != os.getpid() and is_pid_running(old_pid, name):
            print(f"[INFO] Found existing training (PID {old_pid}). Signaling to save and stop...")
            try:
                os.kill(old_pid, signal.SIGUSR1)
                for _ in range(180):
                    if not is_pid_running(old_pid, name):
                        break
                    time.sleep(0.5)
                else:
                    print("[WARN] Previous did not exit gracefully; forcing...")
                    os.kill(old_pid, signal.SIGTERM)
                    time.sleep(2)
            except OSError as e:
                print(f"[WARN] Could not signal previous: {e}")

        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        try:
            os.fsync(fd)
        except OSError:
            pass
        return fd


def remove_lock(name, fd=None):
    lock_path = _lock_path(name)
    try:
        if fd is not None:
            try:
                path_stat = os.stat(lock_path)
                fd_stat = os.fstat(fd)
                if (path_stat.st_dev, path_stat.st_ino) == (fd_stat.st_dev, fd_stat.st_ino):
                    os.remove(lock_path)
            except OSError:
                pass
        elif _read_lock_pid(lock_path) == os.getpid():
            os.remove(lock_path)
    except Exception:
        pass


def release_lock(name, fd):
    remove_lock(name, fd)
    if fd is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass


def cosine_lr(step, total_steps, lr_max, lr_min=1e-4, warmup=100):
    if step < warmup:
        return lr_max * step / warmup
    progress = min(1.0, (step - warmup) / max(1, total_steps - warmup))
    progress = max(0.0, progress)
    return lr_min + 0.5 * (lr_max - lr_min) * (1 + math.cos(math.pi * progress))


RESUME_LR = 1e-4  # constant LR on --resume: keeps models parked at their floor (no sawtooth)

EMA_ALPHA = 1.0 - 1.0 / 40.0  # goal-tracker EMA horizon (~40 steps)

DEFAULT_RECENT_BLOCKS = 100
DEFAULT_RECENT_PROB = 0.5
DEFAULT_RECENT_STEPS = 0  # 0 = bias active for all steps


def split_blocks(raw):
    """Split raw text into blank-line-delimited blocks (list of stripped lines)."""
    blocks = []
    cur = []
    for line in raw.splitlines():
        if not line.strip():
            if cur:
                blocks.append(cur)
                cur = []
        else:
            cur.append(line.strip())
    if cur:
        blocks.append(cur)
    return blocks


def detect_conversation_format(blocks, min_multi_blocks=2):
    """True if the file is conversation-formatted: >=2 blank-delimited blocks each
    containing >=2 User: turns (multiple genuine back-and-forths). Guards against
    flat single-Q/A files (including an all-alternating single giant block)."""
    multi = 0
    for b in blocks:
        turns = sum(1 for ln in b if ln.startswith('User: '))
        if turns >= 2:
            multi += 1
            if multi >= min_multi_blocks:
                return True
    return False


def _block_has_context_markers(lines):
    return any(line.lower().startswith(('prev:', 'train:')) for line in lines)


def build_conversation_groups_with_meta(tok, blocks, window, min_tokens=None):
    """Tokenize blocks and group consecutive blocks into window-sized bundles.

    Returns (tokens, mask, block_spans) tuples. ``block_spans`` contains
    (block_index, local_token_start, local_token_end) for each block in the
    group, for coverage instrumentation and recent-tail selection. A trailing
    partial group is merged into the preceding group instead of being left as
    a tiny final group that filtering may drop. When ``min_tokens`` is given,
    short window groups are merged with adjacent groups in block order until
    every retained group has at least that many tokens; a short trailing group
    is folded backward (or all blocks become one group if the total is below
    ``min_tokens``).
    """
    window = max(1, window)
    block_ids = []
    block_masks = []
    block_is_context = []
    for block in blocks:
        block_text = '\n'.join(block)
        is_context = _block_has_context_markers(block)
        if is_context:
            tokens, mask = encode_training_data(tok, block_text)
        else:
            tokens = np.asarray(tok.encode(block_text), dtype=np.int32)
            mask = np.ones(len(tokens), dtype=np.float32)
        block_ids.append(np.asarray(tokens, dtype=np.int32))
        block_masks.append(np.asarray(mask, dtype=np.float32))
        block_is_context.append(is_context)

    separator = np.asarray(tok.encode('\n\n'), dtype=np.int32)
    separator_len = len(separator)

    def build_range(start_block, end_block):
        token_parts = []
        mask_parts = []
        block_spans = []
        cursor = 0
        for index in range(start_block, end_block):
            if token_parts:
                token_parts.append(separator)
                separator_mask = 0.0 if (
                    block_is_context[index - 1] or block_is_context[index]
                ) else 1.0
                mask_parts.append(
                    np.full(separator_len, separator_mask, dtype=np.float32)
                )
                cursor += separator_len
            block_start = cursor
            token_parts.append(block_ids[index])
            mask_parts.append(block_masks[index])
            cursor += len(block_ids[index])
            block_spans.append((index, block_start, cursor))
        if token_parts:
            return (
                np.concatenate(token_parts),
                np.concatenate(mask_parts),
                block_spans,
            )
        return (
            np.asarray([], dtype=np.int32),
            np.asarray([], dtype=np.float32),
            [],
        )

    count = len(block_ids)
    if count == 0:
        return []
    ranges = [(i, min(i + window, count)) for i in range(0, count, window)]
    # Keep a small trailing append visible by folding a partial final group
    # into the preceding group.
    if len(ranges) > 1 and (ranges[-1][1] - ranges[-1][0]) < window:
        ranges[-2:] = [(ranges[-2][0], ranges[-1][1])]
    if min_tokens is not None and len(ranges) > 1:
        prefix = [0]
        for ids in block_ids:
            prefix.append(prefix[-1] + len(ids))

        def range_token_count(start_block, end_block):
            num_blocks = end_block - start_block
            if num_blocks <= 0:
                return 0
            return (prefix[end_block] - prefix[start_block]
                    + (num_blocks - 1) * separator_len)

        merged = []
        current_start, current_end = ranges[0]
        for next_start, next_end in ranges[1:]:
            if range_token_count(current_start, current_end) >= min_tokens:
                merged.append((current_start, current_end))
                current_start, current_end = next_start, next_end
            else:
                current_end = next_end
        # Fold a short trailing group backward into preceding groups until it
        # reaches min_tokens (or only one group remains).
        while merged and range_token_count(current_start, current_end) < min_tokens:
            current_start = merged.pop()[0]
        merged.append((current_start, current_end))
        ranges = merged
    return [build_range(start, end) for start, end in ranges]


def build_conversation_groups(tok, blocks, window):
    """Backward-compatible wrapper returning (tokens, mask) pairs."""
    return [
        (tokens, mask)
        for tokens, mask, _block_spans in build_conversation_groups_with_meta(
            tok, blocks, window
        )
    ]


def _block_char_spans(raw):
    """Character spans of blank-line-delimited blocks in the original raw text."""
    spans = []
    current_start = None
    current_end = 0
    offset = 0
    for line in raw.splitlines(keepends=True):
        line_start = offset
        offset += len(line)
        if not line.strip():
            if current_start is not None:
                spans.append((current_start, current_end))
                current_start = None
        else:
            if current_start is None:
                current_start = line_start
            current_end = offset
    if current_start is not None:
        spans.append((current_start, current_end))
    return spans


def flat_block_token_spans(tok, raw, blocks):
    """Return token (start, end) spans for each block in encoded flat data.

    Mirrors encode_training_data: legacy corpora encode raw text verbatim;
    corpora with context markers normalize blocks joined by '\\n\\n'.
    """
    spans = []
    if not blocks:
        return spans
    has_context_blocks = any(_block_has_context_markers(b) for b in blocks)
    if not has_context_blocks:
        char_spans = _block_char_spans(raw)
        if len(char_spans) != len(blocks):
            return None
        cursor = 0
        token_cursor = 0
        for char_start, char_end in char_spans:
            gap = raw[cursor:char_start]
            if gap:
                token_cursor += len(tok.encode(gap))
            start_token = token_cursor
            end_token = start_token + len(tok.encode(raw[char_start:char_end]))
            spans.append((start_token, end_token))
            token_cursor = end_token
            cursor = char_end
        return spans
    cursor = 0
    sep_len = len(tok.encode('\n\n'))
    for index, block in enumerate(blocks):
        if index:
            cursor += sep_len
        block_text = '\n'.join(block)
        if _block_has_context_markers(block):
            tokens, _ = encode_training_data(tok, block_text)
            block_len = len(tokens)
        else:
            block_len = len(tok.encode(block_text))
        spans.append((cursor, cursor + block_len))
        cursor += block_len
    return spans


def recent_block_boundary(total_blocks, recent_blocks):
    """First block index of the recent tail (total_blocks means disabled)."""
    if recent_blocks is None or recent_blocks <= 0:
        return total_blocks
    return max(0, total_blocks - int(recent_blocks))


def recent_flat_min_start(block_spans, total_blocks, recent_blocks, seq_len):
    """Minimum flat start offset whose training window overlaps recent blocks."""
    boundary = recent_block_boundary(total_blocks, recent_blocks)
    if (not block_spans or boundary >= total_blocks
            or boundary >= len(block_spans)):
        return None, boundary
    recent_token_start = int(block_spans[boundary][0])
    return max(0, recent_token_start - int(seq_len)), boundary


def build_recent_flat_starts(min_start, data_len, seq_len, valid_starts=None):
    """Build the valid flat start offsets that overlap the recent tail."""
    if min_start is None:
        return None
    upper = int(data_len) - int(seq_len)
    if valid_starts is not None:
        starts = valid_starts[valid_starts >= min_start]
        return np.asarray(starts, dtype=np.int64)
    lower = min(max(0, int(min_start)), upper)
    if lower >= upper:
        return np.asarray([], dtype=np.int64)
    return np.arange(lower, upper, dtype=np.int64)


def recent_group_indices(group_block_spans, total_blocks, recent_blocks):
    """Indices of conversation groups containing at least one recent block."""
    boundary = recent_block_boundary(total_blocks, recent_blocks)
    if boundary >= total_blocks:
        return []
    indices = []
    for group_index, spans in enumerate(group_block_spans):
        if any(block_index >= boundary for block_index, _, _ in spans):
            indices.append(group_index)
    return indices


def sample_flat_starts(rng, batch_size, num_starts, valid_starts=None,
                       recent_starts=None, recent_prob=0.0):
    """Draw flat start offsets, optionally biased toward the recent tail.

    With recent_prob <= 0 (or no recent candidates) the RNG call pattern is
    identical to the original uniform sampler.
    """
    def draw_uniform(count):
        if valid_starts is not None:
            if len(valid_starts) == 0:
                raise ValueError("no valid flat starts")
            return valid_starts[rng.randint(0, len(valid_starts), size=count)]
        if num_starts <= 0:
            raise ValueError("no valid flat starts")
        return rng.randint(0, num_starts, size=count)

    active = (
        recent_starts is not None
        and len(recent_starts) > 0
        and recent_prob > 0
    )
    if not active:
        return draw_uniform(batch_size)

    probability = min(1.0, float(recent_prob))
    recent_array = np.asarray(recent_starts, dtype=np.int64)
    is_recent = rng.random(batch_size) < probability
    starts = np.empty(batch_size, dtype=np.int64)
    n_recent = int(is_recent.sum())
    if n_recent:
        starts[is_recent] = recent_array[
            rng.randint(0, len(recent_array), size=n_recent)
        ]
    if n_recent < batch_size:
        starts[~is_recent] = draw_uniform(batch_size - n_recent)
    return starts


def sample_conversation_batch(rng, group_starts, batch_size,
                              recent_groups=None, recent_prob=0.0):
    """Draw conversation group indices and start offsets within each group."""
    if not group_starts:
        raise ValueError("no conversation groups")
    n_groups = len(group_starts)
    active = (
        recent_groups is not None
        and len(recent_groups) > 0
        and recent_prob > 0
    )
    if active:
        probability = min(1.0, float(recent_prob))
        recent_array = np.asarray(recent_groups, dtype=np.int64)
        is_recent = rng.random(batch_size) < probability
        gidx = np.empty(batch_size, dtype=np.int64)
        n_recent = int(is_recent.sum())
        if n_recent:
            gidx[is_recent] = recent_array[
                rng.randint(0, len(recent_array), size=n_recent)
            ]
        if n_recent < batch_size:
            gidx[~is_recent] = rng.randint(
                0, n_groups, size=batch_size - n_recent
            )
    else:
        gidx = rng.randint(0, n_groups, size=batch_size)
    starts = [
        int(group_starts[g][rng.randint(0, len(group_starts[g]))])
        for g in gidx
    ]
    return gidx, starts


def _overlapping_flat_block_indices(block_spans, starts, seq_len):
    """Return covered block indices per flat window start."""
    if not block_spans:
        return [[] for _ in starts]
    ends = [end for _, end in block_spans]
    covered_per_start = []
    for start in starts:
        start = int(start)
        end_tok = start + int(seq_len)
        index = bisect.bisect_right(ends, start)
        covered = []
        while index < len(block_spans) and block_spans[index][0] <= end_tok:
            if block_spans[index][1] > start:
                covered.append(index)
            index += 1
        covered_per_start.append(covered)
    return covered_per_start


def _overlapping_group_block_indices(group_spans_list, starts, seq_len):
    """Return covered block indices per conversation window draw."""
    covered_per_start = []
    for spans, start in zip(group_spans_list, starts):
        start = int(start)
        end_tok = start + int(seq_len)
        covered_per_start.append([
            int(block_index)
            for block_index, block_start, block_end in spans
            if block_end > start and block_start <= end_tok
        ])
    return covered_per_start


class SamplerStats:
    """Lightweight draw/block coverage instrumentation; never affects loss."""

    def __init__(self, total_blocks):
        self.total_blocks = max(0, int(total_blocks))
        self.total_draws = 0
        self.recent_draws = 0
        self.block_hits = np.zeros(self.total_blocks, dtype=np.int64)

    def record(self, recent_flags, covered_blocks):
        for is_recent, blocks in zip(recent_flags, covered_blocks):
            self.total_draws += 1
            if is_recent:
                self.recent_draws += 1
            for block_index in blocks:
                if 0 <= block_index < self.total_blocks:
                    self.block_hits[block_index] += 1

    def summary(self):
        if self.total_draws == 0:
            return "no draws yet"
        percent = 100.0 * self.recent_draws / self.total_draws
        distinct = int(np.count_nonzero(self.block_hits))
        max_repeat = int(self.block_hits.max()) if self.total_blocks else 0
        return (
            f"recent-tail {self.recent_draws}/{self.total_draws} draws "
            f"({percent:.1f}%), distinct blocks {distinct}/{self.total_blocks}, "
            f"max block repeats {max_repeat}"
        )


def _remote_exists(name):
    r = subprocess.run(['git', '-C', REPO, 'remote'], check=True,
                       capture_output=True, text=True)
    return name in r.stdout.split()


def _run_git(cmd, retries=3, timeout=120):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    for attempt in range(1, retries + 1):
        try:
            subprocess.run(cmd, check=True, timeout=timeout, env=env)
            return True
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            print(f"  [git cmd failed (attempt {attempt}/{retries}): {e}]")
            if attempt < retries:
                time.sleep(15)
    return False


def git_push(name, step):
    try:
        expert_file = f'data/experts/{name}/{name}.npz'
        log_file = f'data/experts/{name}/training.log'
        msg = f'chore: auto-save {name} expert at step {step}'
        lock_path = os.path.join(REPO, '.git', 'push.lock')
        with open(lock_path, 'a+') as lockf:
            fcntl.flock(lockf, fcntl.LOCK_EX)
            try:
                subprocess.run(['git', '-C', REPO, 'add', expert_file], check=True)
                if os.path.exists(os.path.join(REPO, log_file)):
                    subprocess.run(['git', '-C', REPO, 'add', log_file], check=True)
                if _remote_exists('jb'):
                    subprocess.run(
                        ['git', '-C', REPO, 'commit', '--no-verify', '-m', msg],
                        check=True)
                    tree = subprocess.run(
                        ['git', '-C', REPO, 'write-tree'], check=True,
                        capture_output=True, text=True).stdout.strip()
                    parent = subprocess.run(
                        ['git', '-C', REPO, 'rev-parse', 'refs/remotes/jb/main'],
                        check=True, capture_output=True, text=True).stdout.strip()
                    commit = subprocess.run(
                        ['git', '-C', REPO, 'commit-tree', tree, '-p', parent, '-m', msg],
                        check=True, capture_output=True, text=True).stdout.strip()
                    if not _run_git(['git', '-C', REPO, 'push', 'jb', f'{commit}:main']):
                        raise RuntimeError(f"push to jb failed after retries ({name} step {step})")
                    subprocess.run(['git', '-C', REPO, 'update-ref',
                                    'refs/remotes/jb/main', commit], check=True)
                else:
                    branch = subprocess.run(
                        ['git', '-C', REPO, 'rev-parse', '--abbrev-ref', 'HEAD'],
                        check=True, capture_output=True, text=True).stdout.strip()
                    subprocess.run(
                        ['git', '-C', REPO, 'commit', '--no-verify', '-m', msg],
                        check=True)
                    if not _run_git(['git', '-C', REPO, 'push', 'origin', f'HEAD:{branch}']):
                        raise RuntimeError(f"push to origin failed after retries ({name} step {step})")
                print(f"  [pushed {name} expert at step {step}]")
            finally:
                fcntl.flock(lockf, fcntl.LOCK_UN)
    except Exception as e:
        print(f"  [git push failed: {e}]")


def train_expert(name, steps=2000, lr=3e-4, seq_len=128, batch_size=8,
                 embed_dim=128, n_heads=4, n_layers=3, log_every=100,
                 sample_every=0, resume=False, push_every=0, save_every=0,
                 tag=None, window=4, force_conversations=False,
                 stop_at_loss=None, stop_sigma=None,
                 recent_blocks=DEFAULT_RECENT_BLOCKS,
                 recent_prob=DEFAULT_RECENT_PROB,
                 recent_steps=DEFAULT_RECENT_STEPS):

    if not (0.0 <= float(recent_prob) <= 1.0):
        raise ValueError("recent_prob must be between 0 and 1")
    if int(recent_blocks) < 0:
        raise ValueError("recent_blocks must be >= 0")
    if int(recent_steps) < 0:
        raise ValueError("recent_steps must be >= 0")
    recent_blocks = int(recent_blocks)
    recent_prob = float(recent_prob)
    recent_steps = int(recent_steps)

    expert_dir = os.path.join(BASE, 'experts', name)
    data_path = os.path.join(expert_dir, f'{name}_train.txt')
    model_path = os.path.join(expert_dir, f'{name}.npz')

    if not os.path.exists(data_path):
        print(f"ERROR: Training data not found at {data_path}")
        print(f"Create {name}_train.txt with your specialist training text.")
        sys.exit(1)

    os.makedirs(expert_dir, exist_ok=True)

    if not os.path.exists(TOK_PATH):
        print(f"ERROR: Shared tokenizer not found at {TOK_PATH}")
        print("Run training/train.py first to build the tokenizer.")
        sys.exit(1)

    cmd = " ".join(sys.argv)
    log_path = os.path.join(expert_dir, "training.log")

    should_stop = [False]
    def handle_stop(signum, frame):
        should_stop[0] = True
    signal.signal(signal.SIGUSR1, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    # Stop any prior trainer for this expert and acquire the lock before
    # loading data or the checkpoint, so its final save is included.
    lock_fd = acquire_lock(name, log_path)

    model = None
    tok = None
    save_on_exit = False
    checkpoint_loaded = False
    completed = False
    interrupted = False
    step = 0
    nan_steps = 0
    stop_window = []
    ema_loss = None
    mom_away_checks = 0
    last_mom_check = 0.0
    checkpoint_saved = False
    losses = []
    start = time.time()
    last_log_time = start
    last_log_step = 0
    sampler_stats = None
    console = TrainingConsole()

    try:
        tok = Tokenizer()
        tok.load(TOK_PATH)
        print(f"Tokenizer loaded (vocab {tok.size})")

        with open(data_path) as f:
            raw = f.read()
        print(f"Training text: {len(raw):,} characters from {data_path}")

        data, target_mask = encode_training_data(tok, raw)
        print(f"Encoded: {len(data):,} tokens")
        has_context_only = not np.all(target_mask)

        JB = get_model_class()
        if os.path.exists(model_path):
            model = JB.load(model_path)
            seq_len = model.T
            if resume:
                checkpoint_loaded = True
                print(f"Resumed expert '{name}' from {model_path} (Adam step {model.t})")
            else:
                print(f"Loaded existing expert '{name}' from {model_path} (fresh optimizer)")
                model.t = 0
                model.m = {k: np.zeros_like(v) for k, v in model.p.items()}
                model.v = {k: np.zeros_like(v) for k, v in model.p.items()}
        else:
            model = JB(
                vocab_size=tok.size,
                embed_dim=embed_dim,
                n_heads=n_heads,
                n_layers=n_layers,
                seq_len=seq_len,
            )

        if len(data) < seq_len + 10:
            print(f"ERROR: Not enough data ({len(data)} tokens). Need at least {seq_len + 10}.")
            sys.exit(1)

        use_resume_lr = resume and checkpoint_loaded
        display_lr = RESUME_LR if use_resume_lr else lr
        total_params = sum(v.size for v in model.p.values())
        print(f"Expert '{name}': {total_params:,} params | {model.L} layers | dim {model.C}")
        print(f"Training for {steps} steps | lr={display_lr} | seq={seq_len} | batch={batch_size}\n")

        blocks = split_blocks(raw)
        conv_mode = force_conversations or detect_conversation_format(blocks)
        conv_groups = None
        conv_group_starts = None
        conv_group_block_spans = None
        conv_recent_groups = []
        flat_block_spans = None
        flat_recent_min_start = None
        flat_recent_starts = None
        sampler_stats = SamplerStats(len(blocks))
        if has_context_only:
            print("  [context-only] prev: tokens are context; loss is applied only to train:")
        if conv_mode:
            raw_groups = build_conversation_groups_with_meta(
                tok, blocks, window, min_tokens=seq_len + 1
            )
            filtered_groups = []
            filtered_starts = []
            filtered_block_spans = []
            for tokens, mask, block_spans in raw_groups:
                if len(tokens) < seq_len + 1:
                    continue
                if has_context_only:
                    starts = [
                        s for s in range(0, len(tokens) - seq_len)
                        if mask[s + 1:s + seq_len + 1].sum() > 0
                    ]
                else:
                    starts = list(range(0, len(tokens) - seq_len))
                if not starts:
                    continue
                filtered_groups.append((tokens, mask))
                filtered_starts.append(np.asarray(starts, dtype=np.int64))
                filtered_block_spans.append(block_spans)
            conv_groups = filtered_groups
            conv_group_starts = filtered_starts
            conv_group_block_spans = filtered_block_spans
            if not conv_groups:
                conv_groups = None
                conv_group_starts = None
                conv_group_block_spans = None
                print("  [conversations] No group long enough for seq_len; falling back to flat sampling")
            else:
                conv_recent_groups = recent_group_indices(
                    conv_group_block_spans, len(blocks), recent_blocks
                )
                print(f"  [conversations] {len(blocks)} blocks in {len(conv_groups)} window groups (window={window})")

        valid_flat_starts = None
        if conv_groups is None and has_context_only:
            valid_flat_starts = np.asarray([
                s for s in range(0, len(data) - seq_len)
                if target_mask[s + 1:s + seq_len + 1].sum() > 0
            ], dtype=np.int64)
            if len(valid_flat_starts) == 0:
                print("ERROR: No training windows contain train: target tokens")
                sys.exit(1)
        if conv_groups is None:
            flat_block_spans = flat_block_token_spans(tok, raw, blocks)
            flat_recent_min_start, _recent_boundary = recent_flat_min_start(
                flat_block_spans, len(blocks), recent_blocks, seq_len
            )
            flat_recent_starts = build_recent_flat_starts(
                flat_recent_min_start, len(data), seq_len,
                valid_starts=valid_flat_starts,
            )

        recent_priority = (
            recent_prob > 0 and recent_blocks > 0 and (
                (conv_groups is not None and bool(conv_recent_groups)) or
                (conv_groups is None and flat_recent_starts is not None
                 and len(flat_recent_starts) > 0)
            )
        )
        if recent_blocks > 0 and recent_prob > 0:
            if recent_priority:
                steps_text = (
                    "all" if recent_steps == 0
                    else f"first {min(recent_steps, steps)}"
                )
                tail_blocks = min(recent_blocks, len(blocks))
                if conv_groups is not None:
                    tail_units = (
                        f"{len(conv_recent_groups)}/{len(conv_groups)} groups"
                    )
                else:
                    total_starts = (
                        len(valid_flat_starts) if valid_flat_starts is not None
                        else max(0, len(data) - seq_len)
                    )
                    recent_start_count = (
                        len(flat_recent_starts)
                        if flat_recent_starts is not None else 0
                    )
                    tail_units = f"{recent_start_count}/{total_starts} starts"
                recent_priority_msg = (
                    f"recent-tail priority: last {tail_blocks}/{len(blocks)} "
                    f"blocks, prob={recent_prob:g}, {tail_units}, "
                    f"steps={steps_text}"
                )
            else:
                recent_priority_msg = (
                    f"recent-tail priority inactive: no sampleable recent windows "
                    f"(blocks={recent_blocks}, prob={recent_prob:g})"
                )
        else:
            recent_priority_msg = (
                f"recent-tail priority disabled "
                f"(blocks={recent_blocks}, prob={recent_prob:g})"
            )
        print(f"  [{recent_priority_msg}]")

        print(f"# EFFECTIVE [{time.strftime('%Y-%m-%d %H:%M:%S')}] seq_len={seq_len} lr={display_lr} backend={BACKEND}", file=sys.stderr, flush=True)

        if use_resume_lr and os.path.exists(log_path):
            with open(log_path, "a") as lf:
                if tag:
                    lf.write(f"# TAG [{time.strftime('%Y-%m-%d %H:%M:%S')}] {tag}\n")
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] RESUME: {cmd}\n")
        else:
            with open(log_path, "w") as lf:
                if tag:
                    lf.write(f"# TAG [{time.strftime('%Y-%m-%d %H:%M:%S')}] {tag}\n")
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] START: {cmd}\n")
                lf.write("# step,loss,lr,steps_per_sec,timestamp\n")

        with open(log_path, "a") as lf:
            if conv_mode and conv_groups is not None:
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] CONVERSATIONS: {len(blocks)} blocks, window={window}\n")
            elif window >= 2:
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] WINDOW ignored (flat data)\n")
            lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] RECENT: {recent_priority_msg}\n")

        conv_recent_group_set = set(conv_recent_groups)
        save_on_exit = True
        console.start()
        for step in range(1, steps + 1):
            if should_stop[0]:
                interrupted = True
                break

            # Mom-pause: save & wait while she holds the console (time-gated check).
            now = time.time()
            if now - last_mom_check >= 10.0:
                last_mom_check = now
                if mom_on_console():
                    model.save(model_path)
                    with open(log_path, "a") as lf:
                        lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] PAUSE: ellenfriedman on console, saved & waiting\n")
                        lf.flush()
                    console.write_line(f"  [{time.strftime('%H:%M:%S')}] PAUSE: ellenfriedman on console — waiting...")
                    while True:
                        time.sleep(10)
                        last_mom_check = time.time()
                        if should_stop[0]:
                            interrupted = True
                            break
                        if not mom_on_console():
                            mom_away_checks += 1
                            if mom_away_checks >= 2:
                                mom_away_checks = 0
                                with open(log_path, "a") as lf:
                                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] RESUME: console free\n")
                                    lf.flush()
                                console.write_line(f"  [{time.strftime('%H:%M:%S')}] RESUME: console free — continuing")
                                break
                        else:
                            mom_away_checks = 0
                else:
                    mom_away_checks = 0

            if interrupted:
                break

            model.zero_grad()

            step_recent_prob = (
                recent_prob if (recent_steps <= 0 or step <= recent_steps)
                else 0.0
            )
            if conv_groups is not None:
                gidx, starts = sample_conversation_batch(
                    np.random, conv_group_starts, batch_size,
                    recent_groups=conv_recent_groups,
                    recent_prob=step_recent_prob,
                )
                x_batch = np.stack([
                    conv_groups[g][0][s:s + seq_len] for g, s in zip(gidx, starts)
                ])
                y_batch = np.stack([
                    conv_groups[g][0][s + 1:s + seq_len + 1] for g, s in zip(gidx, starts)
                ])
                batch_mask = (np.stack([
                    conv_groups[g][1][s + 1:s + seq_len + 1] for g, s in zip(gidx, starts)
                ]) if has_context_only else None)
            else:
                starts = sample_flat_starts(
                    np.random, batch_size,
                    num_starts=len(data) - seq_len,
                    valid_starts=valid_flat_starts,
                    recent_starts=flat_recent_starts,
                    recent_prob=step_recent_prob,
                )
                x_batch = np.stack([data[s:s + seq_len] for s in starts])
                y_batch = np.stack([data[s + 1:s + seq_len + 1] for s in starts])
                batch_mask = (np.stack([
                    target_mask[s + 1:s + seq_len + 1] for s in starts
                ]) if has_context_only else None)
            if batch_mask is not None and float(batch_mask.sum()) <= 0:
                # Defensive: never step/update metrics on an all-masked window.
                continue

            if sampler_stats is not None:
                if conv_groups is not None:
                    recent_flags = [
                        bool(int(g) in conv_recent_group_set) for g in gidx
                    ]
                    covered_blocks = _overlapping_group_block_indices(
                        [conv_group_block_spans[int(g)] for g in gidx],
                        starts, seq_len,
                    )
                else:
                    recent_flags = [
                        bool(flat_recent_min_start is not None
                             and int(s) >= flat_recent_min_start)
                        for s in starts
                    ]
                    covered_blocks = _overlapping_flat_block_indices(
                        flat_block_spans or [], starts, seq_len
                    )
                sampler_stats.record(recent_flags, covered_blocks)

            logits, cache = model.forward(x_batch)
            batch_loss, dlogits = model.loss(logits, y_batch, mask=batch_mask)
            if not np.isfinite(batch_loss):
                nan_steps += 1
                with open(log_path, "a") as lf:
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] NAN at step {step} (loss={batch_loss})\n")
                    lf.flush()
                model.zero_grad()
                continue
            model.backward(dlogits, cache)

            eff_lr = RESUME_LR if use_resume_lr else cosine_lr(step, steps, lr)
            model.step(eff_lr)
            losses.append(batch_loss)

            console.update(step, steps, loss=float(batch_loss), lr=eff_lr)

            stop_window.append(float(batch_loss))
            if len(stop_window) > 40:
                stop_window.pop(0)
            if ema_loss is None:
                ema_loss = float(batch_loss)
            else:
                ema_loss = EMA_ALPHA * ema_loss + (1.0 - EMA_ALPHA) * float(batch_loss)

            if stop_at_loss is not None and ema_loss <= stop_at_loss:
                with open(log_path, "a") as lf:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] GOAL_MET at step {step}\n")
                    lf.flush()
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
                console.write_line(f"  [goal] EMA loss {ema_loss:.4f} <= {stop_at_loss:.4f} at step {step}; stopping")
                model.save(model_path)
                break
            if stop_sigma is not None and len(stop_window) >= 10:
                wmean = sum(stop_window) / len(stop_window)
                wvar = sum((x - wmean) ** 2 for x in stop_window) / len(stop_window)
                wstd = wvar ** 0.5
                if wstd > 0 and float(batch_loss) > wmean + stop_sigma * wstd:
                    with open(log_path, "a") as lf:
                        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                        lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] DIVERGED at step {step} (loss={batch_loss})\n")
                        lf.flush()
                        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
                    console.write_line(f"  [diverged] loss {batch_loss:.4f} > {wmean:.4f} + {stop_sigma}σ at step {step}; saving and stopping")
                    model.save(model_path)
                    break

            if step % log_every == 0:
                avg = np.mean(losses[-log_every:])
                now = time.time()
                sps = (step - last_log_step) / (now - last_log_time)
                last_log_time = now
                last_log_step = step
                console.write_line(f"  step {step:5d}/{steps} | loss {avg:.4f} | lr {eff_lr:.2e} | {sps:.2f} steps/s")
                sampler_summary = (
                    sampler_stats.summary() if sampler_stats is not None
                    else "no draws yet"
                )
                if sampler_stats is not None and sampler_stats.total_draws:
                    console.write_line(f"  sampler: {sampler_summary}")
                console.update(step, steps, loss=float(avg), lr=eff_lr, steps_per_sec=sps)

                with open(log_path, "a") as lf:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                    lf.write(f"{step},{avg:.4f},{eff_lr:.2e},{sps:.2f},{time.time()}\n")
                    if sampler_stats is not None and sampler_stats.total_draws:
                        lf.write(
                            f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] "
                            f"SAMPLER step {step}: {sampler_summary}\n"
                        )
                    lf.flush()
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

            if sample_every and step % sample_every == 0:
                sample = model.generate_fast(tok, "\nUser: ", max_new=40, temperature=0.8, stops=['\n\n'])
                console.print_sample(step, sample)
                with open(log_path, "a") as lf:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] SAMPLE step {step}:\n")
                    for line in sample[:200].splitlines():
                        lf.write(f"# {line}\n")
                    lf.flush()
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

            if push_every and step % push_every == 0:
                console.write_line(f"# PUSH at step {step} (next in {push_every} steps)", file=sys.stderr)
                model.save(model_path)
                git_push(name, step)

            if save_every and step % save_every == 0:
                model.save(model_path)

    except (KeyboardInterrupt, SystemExit):
        if not completed:
            try:
                with open(log_path, "a") as lf:
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] STOPPED by signal at step {step}\n")
            except OSError:
                pass
        raise
    else:
        completed = True
    finally:
        if save_on_exit and model is not None:
            try:
                model.save(model_path)
                checkpoint_saved = True
            except Exception as e:
                try:
                    with open(log_path, "a") as lf:
                        lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] SAVE FAILED: {e}\n")
                except Exception:
                    pass
                print(f"[ERROR] Failed to save model: {e}")
        release_lock(name, lock_fd)
        if interrupted or completed:
            try:
                with open(log_path, "a") as lf:
                    if sampler_stats is not None and sampler_stats.total_draws:
                        lf.write(
                            f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] "
                            f"SAMPLER FINAL: {sampler_stats.summary()}\n"
                        )
                    tail = f" (NaN steps: {nan_steps})" if nan_steps else ""
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] FINISH at step {step}{tail}\n")
            except OSError:
                pass
        if completed and push_every and checkpoint_saved:
            git_push(name, step)
        console.finish()

    elapsed = time.time() - start
    final_loss = np.mean(losses[-100:]) if losses else float('nan')
    print(f"\nDone. Expert '{name}' saved to {model_path}")
    print(f"Time: {elapsed:.1f}s | Final loss: {final_loss:.4f}")
    if sampler_stats is not None and sampler_stats.total_draws:
        print(f"Sampler: {sampler_stats.summary()}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Train a specialist expert model')
    parser.add_argument('--name', required=True, help='Expert name (e.g. greeting, emotion)')
    parser.add_argument('--steps', type=int, default=2000)
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--seq_len', type=int, default=128)
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--dim', type=int, default=128)
    parser.add_argument('--heads', type=int, default=4)
    parser.add_argument('--layers', type=int, default=3)
    parser.add_argument('--log', type=int, default=100)
    parser.add_argument('--sample', type=int, default=0, help='Print sample every N steps (0=off)')
    parser.add_argument('--resume', action='store_true', help='Continue from saved expert model')
    parser.add_argument('--push', type=int, default=1000, help='Push to github every N steps (default 1000)')
    parser.add_argument('--save', type=int, default=0, help='Save checkpoint every N steps (0=only at end)')
    parser.add_argument('--backend', type=str, default='mlx', choices=['mlx', 'numpy'],
                        help='Compute backend: mlx=Apple GPU (default), numpy=CPU')
    parser.add_argument('--tag', type=str, default=None,
                        help='Run tag; written as first line of training.log')
    parser.add_argument('--window', type=int, default=4,
                        help='Conversation-block grouping window (only used if data is conversation-formatted)')
    parser.add_argument('--conversations', action='store_true',
                        help='Force multi-turn conversation mode (auto-detected otherwise)')
    parser.add_argument('--stop-at-loss', type=float, default=None,
                        help='Auto-stop when EMA loss <= X (save + git push + exit cleanly)')
    parser.add_argument('--stop-sigma', type=float, default=None,
                        help='Auto-stop on divergence: loss > rolling mean + S*std (default None; use 3.0 convention)')
    parser.add_argument('--recent-blocks', type=int, default=DEFAULT_RECENT_BLOCKS,
                        help='Treat the last N corpus blocks as recent/new data (default 100; 0 disables)')
    parser.add_argument('--recent-prob', type=float, default=DEFAULT_RECENT_PROB,
                        help='Probability of drawing from the recent tail (default 0.5; 0 disables new-data priority)')
    parser.add_argument('--recent-steps', type=int, default=DEFAULT_RECENT_STEPS,
                        help='Apply recent-tail priority only for the first K steps (default 0 = all steps)')
    args = parser.parse_args()

    if not (0.0 <= args.recent_prob <= 1.0):
        parser.error('--recent-prob must be between 0 and 1')
    if args.recent_blocks < 0:
        parser.error('--recent-blocks must be >= 0')
    if args.recent_steps < 0:
        parser.error('--recent-steps must be >= 0')

    set_backend(args.backend)

    try:
        train_expert(
            name=args.name,
            steps=args.steps,
            lr=args.lr,
            seq_len=args.seq_len,
            batch_size=args.batch,
            embed_dim=args.dim,
            n_heads=args.heads,
            n_layers=args.layers,
            log_every=args.log,
            sample_every=args.sample,
            resume=args.resume,
            push_every=args.push,
            save_every=args.save,
            tag=args.tag,
            window=args.window,
            force_conversations=args.conversations,
            stop_at_loss=args.stop_at_loss,
            stop_sigma=args.stop_sigma,
            recent_blocks=args.recent_blocks,
            recent_prob=args.recent_prob,
            recent_steps=args.recent_steps,
        )
    except Exception:
        expert_dir = os.path.join(BASE, 'experts', args.name)
        log_path = os.path.join(expert_dir, "training.log")
        try:
            with open(log_path, "a") as lf:
                fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] ERROR: training crashed\n")
                traceback.print_exc(file=lf)
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        raise
