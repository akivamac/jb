"""
Train a specialist expert model.

Usage:
  python3 train_expert.py --name greeting --steps 2000
  python3 train_expert.py --name greeting --steps 2000 --layers 3 --dim 128
  python3 train_expert.py --name greeting --steps 1000 --resume
  python3 train_expert.py --name greeting --steps 5000 --push 1000 --sample 500
  python3 train_expert.py --name tree --steps 2000 --window 4 --conversations
  python3 train_expert.py --name tree --steps 2000 --stop-at-loss 0.05 --stop-sigma 3.0 --tag "v2 run"

Looks for training data at: data/experts/{name}/{name}_train.txt
Saves model to:             data/experts/{name}/{name}.npz

--backend selects the engine: mlx=Apple GPU via training/model_mlx.py (default),
numpy=CPU via training/model.py (always available).
"""

import numpy as np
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


def build_conversation_groups(tok, blocks, window):
    """Tokenize blocks and group consecutive blocks into window-sized conversation
    bundles. Returns a list of (tokens, mask) pairs; each bundle is sampled
    independently so windows never straddle unrelated conversations."""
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
    groups = []
    for i in range(0, len(block_ids), window):
        token_parts = []
        mask_parts = []
        for index in range(i, min(i + window, len(block_ids))):
            if token_parts:
                token_parts.append(separator)
                separator_mask = 0.0 if (
                    block_is_context[index - 1] or block_is_context[index]
                ) else 1.0
                mask_parts.append(
                    np.full(len(separator), separator_mask, dtype=np.float32)
                )
            token_parts.append(block_ids[index])
            mask_parts.append(block_masks[index])
        if token_parts:
            groups.append((
                np.concatenate(token_parts),
                np.concatenate(mask_parts),
            ))
    return groups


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
                 stop_at_loss=None, stop_sigma=None):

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
        if has_context_only:
            print("  [context-only] prev: tokens are context; loss is applied only to train:")
        if conv_mode:
            raw_groups = build_conversation_groups(tok, blocks, window)
            filtered_groups = []
            filtered_starts = []
            for tokens, mask in raw_groups:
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
            conv_groups = filtered_groups
            conv_group_starts = filtered_starts
            if not conv_groups:
                conv_groups = None
                conv_group_starts = None
                print("  [conversations] No group long enough for seq_len; falling back to flat sampling")
            else:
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
                    print(f"  [{time.strftime('%H:%M:%S')}] PAUSE: ellenfriedman on console — waiting...", flush=True)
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
                                print(f"  [{time.strftime('%H:%M:%S')}] RESUME: console free — continuing", flush=True)
                                break
                        else:
                            mom_away_checks = 0
                else:
                    mom_away_checks = 0

            if interrupted:
                break

            model.zero_grad()

            if conv_groups is not None:
                gidx = np.random.randint(0, len(conv_groups), size=batch_size)
                starts = [
                    int(conv_group_starts[g][np.random.randint(0, len(conv_group_starts[g]))])
                    for g in gidx
                ]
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
                if valid_flat_starts is not None:
                    starts = valid_flat_starts[
                        np.random.randint(0, len(valid_flat_starts), size=batch_size)
                    ]
                else:
                    starts = np.random.randint(0, len(data) - seq_len, size=batch_size)
                x_batch = np.stack([data[s:s + seq_len] for s in starts])
                y_batch = np.stack([data[s + 1:s + seq_len + 1] for s in starts])
                batch_mask = (np.stack([
                    target_mask[s + 1:s + seq_len + 1] for s in starts
                ]) if has_context_only else None)
            if batch_mask is not None and float(batch_mask.sum()) <= 0:
                # Defensive: never step/update metrics on an all-masked window.
                continue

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
                print(f"  [goal] EMA loss {ema_loss:.4f} <= {stop_at_loss:.4f} at step {step}; stopping")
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
                    print(f"  [diverged] loss {batch_loss:.4f} > {wmean:.4f} + {stop_sigma}σ at step {step}; saving and stopping")
                    model.save(model_path)
                    break

            if step % log_every == 0:
                avg = np.mean(losses[-log_every:])
                now = time.time()
                sps = (step - last_log_step) / (now - last_log_time)
                last_log_time = now
                last_log_step = step
                print(f"  step {step:5d}/{steps} | loss {avg:.4f} | lr {eff_lr:.2e} | {sps:.2f} steps/s")
                console.update(step, steps, loss=float(avg), lr=eff_lr, steps_per_sec=sps)

                with open(log_path, "a") as lf:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                    lf.write(f"{step},{avg:.4f},{eff_lr:.2e},{sps:.2f},{time.time()}\n")
                    lf.flush()
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

            if sample_every and step % sample_every == 0:
                sample = model.generate_fast(tok, "\n", max_new=20, temperature=0.8)
                console.print_sample(step, sample)
                with open(log_path, "a") as lf:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] SAMPLE step {step}:\n")
                    for line in sample[:200].splitlines():
                        lf.write(f"# {line}\n")
                    lf.flush()
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

            if push_every and step % push_every == 0:
                print(f"# PUSH at step {step} (next in {push_every} steps)", file=sys.stderr, flush=True)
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
    args = parser.parse_args()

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
