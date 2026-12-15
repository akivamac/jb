"""
Train JoeBrain on the prepared text data.
Saves model weights + tokenizer as JSON (ready for browser inference).

Usage:
  python3 train.py
  python3 train.py --steps 5000 --lr 3e-4
  python3 train.py --resume --steps 5000
"""

import numpy as np
import json
import os
import sys
import argparse
import time
import math
import signal
import traceback
import fcntl
import shlex
from console_progress import TrainingConsole

sys.path.insert(0, os.path.dirname(__file__))
from tokenizer import Tokenizer
from corpus import encode_training_data
from model import JoeBrain
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, 'data', 'train.txt')
OUT_DIR = os.path.join(REPO, 'data')

# Training concurrency control
LOCK_PATH = os.path.join(OUT_DIR, "training.lock")


def _read_lock_pid(lock_path=LOCK_PATH):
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


def _cmdline_matches_script(cmdline, script_name='train.py'):
    try:
        parts = shlex.split(cmdline)
    except ValueError:
        parts = cmdline.split()
    return any(os.path.basename(part) == script_name for part in parts)


def is_pid_running(pid):
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    cmdline = _get_pid_cmdline(pid)
    if not cmdline:
        return False
    return _cmdline_matches_script(cmdline)


def get_running_train_pid():
    pid = _read_lock_pid()
    if pid is not None and pid != os.getpid() and is_pid_running(pid):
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


def acquire_lock(log_path=None):
    """Acquire the global training lock atomically and stop any prior trainer.

    The flock is held for the lifetime of the training process. The lock file
    still contains the owner PID for compatibility with dashboards/scripts.
    """
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)
    signaled = set()
    deadline = time.time() + 180
    while True:
        fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            pid = _read_lock_pid()
            if pid is not None and pid != os.getpid() and is_pid_running(pid):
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
            path_stat = os.stat(LOCK_PATH)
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
        if old_pid is not None and old_pid != os.getpid() and is_pid_running(old_pid):
            print(f"[INFO] Found existing training (PID {old_pid}). Signaling to save and stop...")
            try:
                os.kill(old_pid, signal.SIGUSR1)
                for _ in range(180):
                    if not is_pid_running(old_pid):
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


def remove_lock(fd=None):
    try:
        if fd is not None:
            try:
                path_stat = os.stat(LOCK_PATH)
                fd_stat = os.fstat(fd)
                if (path_stat.st_dev, path_stat.st_ino) == (fd_stat.st_dev, fd_stat.st_ino):
                    os.remove(LOCK_PATH)
            except OSError:
                pass
        elif _read_lock_pid() == os.getpid():
            os.remove(LOCK_PATH)
    except Exception:
        pass


def release_lock(fd):
    remove_lock(fd)
    if fd is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass


def get_batch(data, seq_len, batch_size):
    starts = np.random.randint(0, len(data) - seq_len - 1, size=batch_size)
    x = np.stack([data[s:s + seq_len] for s in starts])
    y = np.stack([data[s + 1:s + seq_len + 1] for s in starts])
    return x, y


def cosine_lr(step, total_steps, lr_max, lr_min=1e-4, warmup=200):
    if step < warmup:
        return lr_max * step / warmup
    progress = (step - warmup) / max(1, total_steps - warmup)
    progress = min(1.0, max(0.0, progress))
    return lr_min + 0.5 * (lr_max - lr_min) * (1 + math.cos(math.pi * progress))


def git_push(step):
    try:
        repo = REPO
        subprocess.run(['git', '-C', repo, 'add', 'data/model.npz', 'data/tokenizer.json'], check=True)
        subprocess.run(['git', '-C', repo, 'commit', '-m', f'chore: auto-save model at step {step}'], check=True)
        subprocess.run(['git', '-C', repo, 'push', 'origin', 'new-monkey'], check=True)
        print(f"  [pushed to github at step {step}]")
    except Exception as e:
        print(f"  [git push failed: {e}]")


def train(steps=5000, lr=3e-4, seq_len=128, batch_size=8,
          embed_dim=128, n_heads=4, n_layers=3, log_every=100, resume=False, push_every=0, sample_every=0):

    os.makedirs(OUT_DIR, exist_ok=True)
    log_path = os.path.join(OUT_DIR, "training.log")
    cmd = " ".join(sys.argv)

    model = None
    tok = None
    save_on_exit = False
    checkpoint_loaded = False
    should_stop = [False]

    def handle_stop(signum, frame):
        should_stop[0] = True

    signal.signal(signal.SIGUSR1, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)

    # Stop any previous trainer and acquire the lock before loading data/model.
    lock_fd = acquire_lock(log_path)

    losses = []
    start = time.time()
    last_log_time = start
    last_log_step = 0
    console = TrainingConsole()
    completed = False
    step = 0

    try:
        # Load data
        print("Loading model and other data...")
        with open(DATA) as f:
            raw = f.read()
        print(f"Training text: {len(raw):,} characters")

        # Tokenizer
        tok = Tokenizer()
        tok_path = os.path.join(OUT_DIR, 'tokenizer.json')
        model_path = os.path.join(OUT_DIR, 'model.npz')
        model_path_legacy = os.path.join(OUT_DIR, 'model.json')

        if resume and os.path.exists(tok_path) and (os.path.exists(model_path) or os.path.exists(model_path_legacy)):
            if not os.path.exists(model_path) and os.path.exists(model_path_legacy):
                model_path = model_path_legacy
            tok.load(tok_path)
            data, target_mask = encode_training_data(tok, raw)
            model = JoeBrain.load(model_path)
            seq_len = model.T  # use the model's actual seq_len
            checkpoint_loaded = True
            print(f"Resumed from saved model (vocab {tok.size}, Adam step {model.t})")
        else:
            # Load pre-built tokenizer if available, otherwise build from scratch
            if os.path.exists(tok_path):
                tok.load(tok_path)
                print(f"Loaded tokenizer (vocab {tok.size})")
            else:
                tok.build(raw)
            data, target_mask = encode_training_data(tok, raw)
            model = JoeBrain(
                vocab_size=tok.size,
                embed_dim=embed_dim,
                n_heads=n_heads,
                n_layers=n_layers,
                seq_len=seq_len,
            )

        use_constant_lr = resume and checkpoint_loaded
        has_context_only = not np.all(target_mask)
        total_params = sum(v.size for v in model.p.values())
        print(f"Parameters: {total_params:,}")
        print(f"Training for {steps} steps | lr={'constant ' + str(lr) if use_constant_lr else lr} | seq={seq_len} | batch={batch_size}\n")

        valid_starts = None
        if has_context_only:
            valid_starts = np.array([
                s for s in range(0, len(data) - seq_len)
                if target_mask[s + 1:s + seq_len + 1].sum() > 0
            ], dtype=np.int64)
            if len(valid_starts) == 0:
                raise ValueError("No training windows contain train: target tokens")

        # Setup training log
        if checkpoint_loaded and os.path.exists(log_path):
            with open(log_path, "a") as lf:
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] RESUME: {cmd}\n")
        else:
            with open(log_path, "w") as lf:
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] START: {cmd}\n")
                lf.write("# step,loss,lr,steps_per_sec,timestamp\n")

        save_on_exit = True
        console.start()
        for step in range(1, steps + 1):
            if should_stop[0]:
                print("\n[INFO] Stop signal received. Saving and exiting...")
                with open(log_path, "a") as lf:
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] STOPPED by signal at step {step}\n")
                break

            model.zero_grad()

            # Batched forward+backward: single call with (B, T) batch
            if valid_starts is not None:
                starts = valid_starts[np.random.randint(0, len(valid_starts), size=batch_size)]
            else:
                starts = np.random.randint(0, len(data) - seq_len, size=batch_size)
            x_batch = np.stack([data[s:s + seq_len] for s in starts])        # (B, T)
            y_batch = np.stack([data[s + 1:s + seq_len + 1] for s in starts])  # (B, T)
            batch_mask = (np.stack([
                target_mask[s + 1:s + seq_len + 1] for s in starts
            ]) if has_context_only else None)
            if batch_mask is not None and float(batch_mask.sum()) <= 0:
                continue
            logits, cache = model.forward(x_batch)   # (B, T, V)
            batch_loss, dlogits = model.loss(logits, y_batch, mask=batch_mask)
            if not np.isfinite(batch_loss) or not np.all(np.isfinite(dlogits)):
                with open(log_path, "a") as lf:
                    lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] NAN at step {step} (loss={batch_loss})\n")
                model.zero_grad()
                raise RuntimeError(f"Non-finite loss/gradients at step {step}: loss={batch_loss}")
            model.backward(dlogits, cache)

            eff_lr = lr if use_constant_lr else cosine_lr(step, steps, lr)
            model.step(eff_lr)

            losses.append(batch_loss)
            console.update(step, steps, loss=float(batch_loss), lr=eff_lr)

            if log_every and step % log_every == 0:
                avg = np.mean(losses[-log_every:])
                now = time.time()
                sps = (step - last_log_step) / (now - last_log_time)
                last_log_time = now
                last_log_step = step
                print(f"step {step:5d}/{steps} | loss {avg:.4f} | lr {eff_lr:.2e} | {sps:.2f} steps/s")
                console.update(step, steps, loss=float(avg), lr=eff_lr, steps_per_sec=sps)

                with open(log_path, "a") as lf:
                    lf.write(f"{step},{avg:.4f},{eff_lr:.2e},{sps:.2f},{time.time()}\n")

            if sample_every and step % sample_every == 0:
                sample = model.generate(tok, "\n", max_new=80, temperature=0.8)
                console.print_sample(step, sample)

            if push_every and step % push_every == 0:
                model.save(os.path.join(OUT_DIR, "model.npz"))
                tok.save(os.path.join(OUT_DIR, "tokenizer.json"))
                git_push(step)
        else:
            completed = True
    except KeyboardInterrupt:
        with open(log_path, "a") as lf:
            lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] INTERRUPT at step {step}\n")
        raise
    finally:
        # Save current model state on exit
        if save_on_exit and model is not None:
            try:
                model.save(os.path.join(OUT_DIR, "model.npz"))
                tok.save(os.path.join(OUT_DIR, "tokenizer.json"))
            except Exception as e:
                try:
                    with open(log_path, "a") as lf:
                        lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] SAVE FAILED: {e}\n")
                except Exception:
                    pass
                print(f"[ERROR] Failed to save model: {e}")
        release_lock(lock_fd)
        if completed:
            with open(log_path, "a") as lf:
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] FINISH at step {step}\n")
        console.finish()

    print("\nDone. Files saved to data/")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--steps', type=int, default=5000)
    parser.add_argument('--lr', type=float, default=3e-4)
    parser.add_argument('--seq_len', type=int, default=128)
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--dim', type=int, default=128)
    parser.add_argument('--heads', type=int, default=4)
    parser.add_argument('--layers', type=int, default=3)
    parser.add_argument('--log', type=int, default=100)
    parser.add_argument('--resume', action='store_true', help='Continue from saved model')
    parser.add_argument('--push', type=int, default=0, help='Push to github every N steps')
    parser.add_argument('--sample', type=int, default=0, help='Print a sample every N steps (0=off)')
    args = parser.parse_args()

    try:
        train(
            steps=args.steps,
            lr=args.lr,
            seq_len=args.seq_len,
            batch_size=args.batch,
            embed_dim=args.dim,
            n_heads=args.heads,
            n_layers=args.layers,
            log_every=args.log,
            resume=args.resume,
            push_every=args.push,
            sample_every=args.sample,
        )
    except Exception:
        # Record crash details in training.log so errors are visible without pasting
        try:
            with open(os.path.join(OUT_DIR, "training.log"), "a") as lf:
                lf.write(f"# [{time.strftime('%Y-%m-%d %H:%M:%S')}] ERROR: training crashed\n")
                traceback.print_exc(file=lf)
        except Exception:
            pass
        raise
