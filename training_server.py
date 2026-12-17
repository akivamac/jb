"""
JoeBrain Training Dashboard Server
Light-themed web UI for monitoring and controlling expert training.

Usage:
  python3 training_server.py
"""

import json
import math
import ast
import os
import random
import re
import sys
import struct
import time
import signal
import subprocess
import threading
import fcntl
import shutil
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import urllib.request
import json as json_mod
import socket
import io
import zipfile
import tempfile
import hashlib
import datetime
import queue as queue_module

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
EXPERTS_JSON = os.path.join(DATA, 'experts.json')
TRAINING_UI = os.path.join(BASE, 'training_ui')
PORT = 9091

NOTIFICATION_URL = os.environ.get('NOTIFICATION_URL', 'http://localhost:9091/notify')

def send_notification(message):
    """Send a push notification to the configured webhook URL."""
    try:
        data = json_mod.dumps({'message': message}).encode('utf-8')
        req = urllib.request.Request(NOTIFICATION_URL, data=data, headers={'Content-Type': 'application/json'})
        try:
            urllib.request.urlopen(req, timeout=2)
        except Exception:
            pass  # Silently fail if notification service unavailable
    except Exception:
        pass

    # Log notification locally as backup
    try:
        with open(os.path.join(BASE, 'data', 'notification.log'), 'a') as f:
            f.write(f'{datetime.datetime.now()}: {message}\n')
    except Exception:
        pass


PYTHON = '/usr/bin/python3'
if not os.path.exists(PYTHON):
    PYTHON = '/data/data/com.termux/files/usr/bin/python3'
if not os.path.exists(PYTHON):
    PYTHON = sys.executable

NP = None
try:
    import numpy as _np
    NP = _np
except ImportError:
    for sp in [
        '/usr/lib/python3/dist-packages',
        '/data/data/com.termux/files/usr/lib/python3.14/site-packages',
        '/data/data/com.termux/files/usr/lib/python3.13/site-packages',
        '/data/data/com.termux/files/usr/lib/python3.12/site-packages',
    ]:
        if os.path.isdir(sp) and os.path.exists(os.path.join(sp, 'numpy', '__init__.py')):
            sys.path.insert(0, sp)
            try:
                import numpy as _np
                NP = _np
                break
            except ImportError:
                continue

# --- Tokenizer + model loading for test chat ---
TOK = None
try:
    sys.path.insert(0, os.path.join(BASE, 'training'))
    from tokenizer import Tokenizer
    from model import JoeBrain
    TOK = Tokenizer()
    TOK.load(os.path.join(DATA, 'tokenizer.json'))
except Exception:
    TOK = None
# --- State ---
_state_lock = threading.RLock()
training = {}       # {name: {"pid": int, "target": int, "start_time": float, "params": dict}}
queue = []          # [{"name": str, "params": dict}, ...] ordered waitlist
max_concurrent = 2  # configurable from UI
just_stopped = {}   # {name: time.time()} — blocks stop-then-re-adopt race for ~20s
_wizard_lock = threading.Lock()
_wizard_jobs = {}   # {job_id: {name, steps, stderr, done, rc, error, started}}
child_popens = {}   # {pid: Popen} — known children so we can poll()/reap them
_log_stream_lock = threading.Lock()
_log_stream_active = 0          # current concurrent /api/logs SSE streams
MAX_LOG_STREAMS = 20            # cap to avoid thread/FD exhaustion

# --- Generation manager (dirty-data candidate generation; no training) ---
_gen_lock = threading.Lock()
_gen_job = None  # active job dict
_gen_seq = 0
MAX_GEN_LOG_LINES = 2000


_ALLOWED_ORIGINS = {'http://localhost:9091', 'http://127.0.0.1:9091'}

GEN_SCRIPT = os.path.join(BASE, 'generate_dirty_data.py')
PREP_SCRIPT = os.path.join(BASE, 'prep_data.py')
MERGE_SCRIPT = os.path.join(BASE, 'merge_dirty_data.py')
GEN_TRANSPORTS = {'opencode', 'openai'}
GEN_DEFAULT_MODEL = 'opencode/big-pickle'
# Status labels emitted by generate_dirty_data.py that indicate a problem.
GEN_ERROR_LABELS = (
    'api error', 'config error', 'target incomplete', 'stopped',
    'model unavailable', 'offline', 'context overflow', 'error',
)

def _cors_headers(origin):
    """CORS headers echoing only the dashboard's own origins; else none."""
    if origin in _ALLOWED_ORIGINS:
        return [('Access-Control-Allow-Origin', origin), ('Vary', 'Origin')]
    return []

def _notify_async(message):
    """Send notification off-thread so callers never block on _state_lock."""
    threading.Thread(target=send_notification, args=(message,), daemon=True).start()


def _validate_expert_name(name):
    return bool(re.match(r'^[a-z_][a-z0-9_]*$', name or ''))


def _expert_dir(name):
    if not _validate_expert_name(name):
        return None
    root = os.path.realpath(os.path.join(DATA, 'experts'))
    path = os.path.realpath(os.path.join(root, name))
    if os.path.dirname(path) != root:
        return None
    return path


def _list_generation_briefs(expert):
    edir = _expert_dir(expert)
    if not edir or not os.path.isdir(edir):
        return []
    bdir = os.path.join(edir, 'training_briefs')
    if not os.path.isdir(bdir):
        return []
    items = []
    for fn in sorted(os.listdir(bdir)):
        if not fn.lower().endswith(('.txt', '.md')):
            continue
        path = os.path.join(bdir, fn)
        if not os.path.isfile(path):
            continue
        real = os.path.realpath(path)
        if os.path.dirname(real) != os.path.realpath(bdir):
            continue
        try:
            st = os.stat(real)
        except OSError:
            continue
        items.append({
            'name': fn,
            'path': os.path.relpath(real, BASE),
            'size': st.st_size,
            'mtime': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime)),
        })
    return items


def _parse_brief_target_pairs(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            text = f.read(20000)
    except OSError:
        return None
    m = re.search(r'\bcreate\s+exactly\s+(\d+)\s+(?:[A-Za-z0-9_/-]+\s+){0,3}pairs?\b', text, re.IGNORECASE)
    if not m:
        return None
    try:
        n = int(m.group(1))
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _read_progress_ledger(expert):
    edir = _expert_dir(expert)
    if not edir:
        return {'version': 1, 'briefs': {}}
    path = os.path.join(edir, 'dirty-data.progress.json')
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, json.JSONDecodeError):
        return {'version': 1, 'briefs': {}}
    if not isinstance(data, dict):
        return {'version': 1, 'briefs': {}}
    briefs = data.get('briefs')
    if not isinstance(briefs, dict):
        briefs = {}
    return {'version': data.get('version', 1), 'briefs': briefs}


def _count_dirty_pairs(path):
    count = 0
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                if line.startswith('User: '):
                    count += 1
    except OSError:
        return 0
    return count


def _generation_review_state(expert):
    edir = _expert_dir(expert)
    if not edir:
        return {'error': 'invalid expert'}
    dirty_path = os.path.join(edir, 'dirty-data.txt')
    review_path = os.path.join(edir, 'dirty-data.review.txt')
    review2_path = os.path.join(edir, 'dirty-data.review_v2.txt')
    train_path = os.path.join(edir, f'{expert}_train.txt')
    state = {
        'expert': expert,
        'dirty_exists': os.path.exists(dirty_path),
        'dirty_pairs': _count_dirty_pairs(dirty_path) if os.path.exists(dirty_path) else 0,
        'dirty_bytes': os.path.getsize(dirty_path) if os.path.exists(dirty_path) else 0,
        'dirty_mtime': (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(dirty_path)))
                        if os.path.exists(dirty_path) else None),
        'review_exists': os.path.exists(review_path),
        'review_v2_exists': os.path.exists(review2_path),
        'train_pairs': _count_dirty_pairs(train_path) if os.path.exists(train_path) else 0,
        'train_bytes': os.path.getsize(train_path) if os.path.exists(train_path) else 0,
    }
    try:
        if os.path.exists(dirty_path):
            h = hashlib.sha256()
            with open(dirty_path, 'rb') as f:
                for chunk in iter(lambda: f.read(65536), b''):
                    h.update(chunk)
            state['dirty_sha256'] = h.hexdigest()
        else:
            state['dirty_sha256'] = None
    except OSError:
        state['dirty_sha256'] = None
    for key, path in (('review', review_path), ('review_v2', review2_path)):
        info = {'exists': os.path.exists(path), 'reviewer': None, 'sha256': None, 'verdicts': 0}
        if os.path.exists(path):
            try:
                with open(path, encoding='utf-8', errors='replace') as f:
                    for raw in f:
                        line = raw.strip()
                        if line.lower().startswith('reviewer:'):
                            info['reviewer'] = line.split(':', 1)[1].strip() or None
                        elif line.lower().startswith('sha256:'):
                            info['sha256'] = line.split(':', 1)[1].strip() or None
                        elif re.match(r'^\d+:(ACCEPT|REJECT)\b', line):
                            info['verdicts'] += 1
            except OSError:
                pass
        info['sha256_matches'] = bool(
            info['sha256'] and state['dirty_sha256'] and
            info['sha256'].lower() == state['dirty_sha256'].lower()
        )
        state[key] = info
    primary = state['review']
    state['merge_ready'] = bool(
        primary['exists'] and primary['sha256_matches'] and primary['verdicts'] > 0
    )
    ledger = _read_progress_ledger(expert)
    state['progress'] = ledger.get('briefs', {})
    return state


def _generation_job_snapshot(job, include_log=False, log_limit=200):
    if not job:
        return None
    with _gen_lock:
        snap = {k: v for k, v in job.items() if k not in ('proc', 'thread', 'log_lines')}
        log_lines = list(job.get('log_lines') or [])
        snap['log_size'] = len(log_lines)
    if include_log:
        limit = max(1, min(2000, int(log_limit or 200)))
        snap['log'] = log_lines[-limit:]
    return snap


def _gen_append(job, line):
    line = str(line).rstrip('\n')
    now = time.strftime('%H:%M:%S')
    entry = f'[{now}] {line}'
    with _gen_lock:
        lines = job.setdefault('log_lines', [])
        lines.append(entry)
        del lines[:-MAX_GEN_LOG_LINES]
        # lightweight progress parsing
        m = re.search(r'\bpairs\s+(\d+)/(\d+)\b', line)
        if m:
            job['pairs_saved'] = int(m.group(1))
            job['pairs_target'] = int(m.group(2))
        # e.g. "(+3 this round)" / "(+2 after append cutoff)"
        m2 = re.search(r'\(\+(\d+)\s+[^)]*\)', line)
        if m2:
            job['last_round_pairs'] = int(m2.group(1))
        if 'saved;' in line.lower() or 'blocks saved' in line.lower():
            m3 = re.search(r'(\d+)\s+blocks?/(\d+)\s+pairs?\s+saved', line, re.IGNORECASE)
            if m3:
                job['blocks_saved_total'] = job.get('blocks_saved_total', 0) + int(m3.group(1))
                job['pairs_saved_total'] = job.get('pairs_saved_total', 0) + int(m3.group(2))
        # print_status() emits "<ts> <icon> <label> | <detail>"; the label sits
        # before the pipe, so only inspect that segment to avoid false hits
        # from ordinary words in the detail text.
        label_part = line.split('|', 1)[0].strip().lower()
        if (line.startswith('❗') or line.startswith('❌') or
                label_part.startswith('error') or
                any(label_part.endswith(err) for err in GEN_ERROR_LABELS)):
            job['last_error'] = line[:500]
        job['last_line'] = line[:500]
        job['updated_at'] = time.time()


def _gen_finish(job, status, error=None):
    with _gen_lock:
        if job.get('status') not in ('running', 'stopping'):
            return
        job['status'] = status
        job['error'] = error
        job['finished_at'] = time.time()
        job['rc'] = job.get('rc')
    _gen_append(job, f'job {status}' + (f': {error}' if error else ''))


def _start_generation_job(payload):
    """Validate and start generate_dirty_data.py as a managed background job."""
    global _gen_job, _gen_seq
    if not isinstance(payload, dict):
        return None, 'invalid payload'
    expert = (payload.get('expert') or '').strip()
    if not _validate_expert_name(expert):
        return None, 'invalid expert'
    edir = _expert_dir(expert)
    if not edir or not os.path.isdir(edir):
        return None, f'unknown expert: {expert}'
    briefs = payload.get('briefs') or []
    if isinstance(briefs, str):
        briefs = [briefs]
    if not isinstance(briefs, list) or not briefs:
        return None, 'select at least one brief'
    brief_paths = []
    seen = set()
    bdir = os.path.realpath(os.path.join(edir, 'training_briefs'))
    for item in briefs:
        name = os.path.basename(str(item or '').strip())
        if not name or not name.lower().endswith(('.txt', '.md')):
            return None, f'invalid brief name: {item!r}'
        if name in seen:
            continue
        seen.add(name)
        full = os.path.realpath(os.path.join(bdir, name))
        if os.path.dirname(full) != bdir or not os.path.isfile(full):
            return None, f'brief not found: {name}'
        brief_paths.append(full)
    if not brief_paths:
        return None, 'no valid briefs selected'

    transport = str(payload.get('transport') or 'opencode').strip().lower()
    if transport not in GEN_TRANSPORTS:
        return None, 'invalid transport'
    model = str(payload.get('model') or GEN_DEFAULT_MODEL).strip() or GEN_DEFAULT_MODEL
    # Safety: never allow empty model string weirdness; keep as provided.
    base_url = str(payload.get('base_url') or '').strip()
    if transport == 'openai' and not base_url:
        env_base = os.environ.get('OPENCODE_BASE_URL', '').strip()
        if not env_base:
            return None, 'base_url required for openai transport (or set OPENCODE_BASE_URL)'
    target_pairs = payload.get('target_pairs')
    if target_pairs in ('', None):
        target_pairs = None
    else:
        try:
            target_pairs = int(target_pairs)
        except (TypeError, ValueError):
            return None, 'invalid target_pairs'
        if target_pairs < 1 or target_pairs > 5000:
            return None, 'target_pairs out of range'
    max_workers = payload.get('max_workers')
    if max_workers in ('', None):
        max_workers = None
    else:
        max_workers = str(max_workers).strip()
        if len(max_workers) > 20:
            return None, 'invalid max_workers'
    fresh_progress = bool(payload.get('fresh_progress', False))

    cmd = [PYTHON, '-u', GEN_SCRIPT]
    for bp in brief_paths:
        cmd += ['--brief', bp]
    # Explicit expert makes brief ownership validation unambiguous. Briefs are
    # run sequentially in one process; --max-workers 1 keeps generation serial.
    cmd += ['--expert', expert]
    cmd += ['--model', model]
    cmd += ['--transport', transport]
    if base_url:
        cmd += ['--base-url', base_url]
    if target_pairs is not None:
        cmd += ['--target-pairs', str(target_pairs)]
    if max_workers:
        cmd += ['--max-workers', max_workers]
    if fresh_progress:
        cmd += ['--fresh-progress']

    with _gen_lock:
        global_job = _gen_job
        if global_job and global_job.get('status') in ('running', 'stopping'):
            return None, 'generation already running'
        _gen_seq += 1
        job = {
            'id': f'gen-{int(time.time())}-{_gen_seq}',
            'expert': expert,
            'briefs': [os.path.basename(p) for p in brief_paths],
            'brief_paths': [os.path.relpath(p, BASE) for p in brief_paths],
            'model': model,
            'transport': transport,
            'base_url': base_url or None,
            'target_pairs': target_pairs,
            'max_workers': max_workers,
            'fresh_progress': fresh_progress,
            'status': 'running',
            'started_at': time.time(),
            'finished_at': None,
            'updated_at': time.time(),
            'rc': None,
            'error': None,
            'last_line': None,
            'last_error': None,
            'pairs_saved': None,
            'pairs_target': target_pairs,
            'last_round_pairs': None,
            'blocks_saved_total': 0,
            'pairs_saved_total': 0,
            'log_lines': [],
            'cmd': cmd,
            'proc': None,
            'thread': None,
        }
        # precompute targets from briefs/ledger for UI
        targets = []
        ledger = _read_progress_ledger(expert).get('briefs', {})
        display_target = target_pairs
        display_saved = 0
        for bp in brief_paths:
            name = os.path.basename(bp)
            t = target_pairs if target_pairs is not None else _parse_brief_target_pairs(bp)
            entry = ledger.get(name) if isinstance(ledger, dict) else None
            saved = 0
            if isinstance(entry, dict):
                try:
                    saved = max(0, int(entry.get('pairs', 0) or 0))
                except (TypeError, ValueError):
                    saved = 0
            targets.append({'brief': name, 'target_pairs': t, 'ledger_pairs': saved})
            if display_target is None and isinstance(t, int) and t > 0:
                display_target = t
                display_saved = min(saved, t)
        job['brief_targets'] = targets
        # The generator compares a per-brief target against the shared dirty-data
        # pair count, so the UI progress uses a single representative target.
        job['planned_target_pairs'] = display_target
        job['planned_saved_pairs'] = display_saved
        _gen_job = job

    log_path = os.path.join(DATA, '_gen', 'dashboard_generation.log')
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
    except OSError:
        pass

    def _run():
        rc = None
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=BASE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            with _gen_lock:
                job['proc'] = proc
                job['pid'] = proc.pid
            _gen_append(job, f"started: {' '.join(cmd[:4])} ... ({len(brief_paths)} brief(s))")
            # stream output
            assert proc.stdout is not None
            logf = None
            try:
                try:
                    logf = open(log_path, 'a', encoding='utf-8')
                except OSError:
                    logf = None
                for raw in proc.stdout:
                    line = raw.rstrip('\n')
                    _gen_append(job, line)
                    if logf:
                        try:
                            logf.write(line + '\n')
                            logf.flush()
                        except OSError:
                            pass
                    with _gen_lock:
                        if job.get('status') == 'stopping' and proc.poll() is None:
                            pass
            finally:
                try:
                    if logf:
                        logf.close()
                except Exception:
                    pass
            rc = proc.wait()
            with _gen_lock:
                job['rc'] = rc
                status = job.get('status')
            if status == 'stopping':
                _gen_finish(job, 'stopped', 'stopped by user')
            elif rc == 0:
                _gen_finish(job, 'completed', None)
            else:
                _gen_finish(job, 'failed', f'exit code {rc}')
        except Exception as e:
            with _gen_lock:
                job['rc'] = rc
            _gen_finish(job, 'failed', str(e)[:500])
        finally:
            with _gen_lock:
                proc = job.get('proc')
                if proc and proc.poll() is None:
                    try:
                        proc.terminate()
                    except Exception:
                        pass

    t = threading.Thread(target=_run, name='generation-job', daemon=True)
    with _gen_lock:
        job['thread'] = t
    t.start()
    return _generation_job_snapshot(job), None


def _stop_generation_job():
    with _gen_lock:
        job = _gen_job
        if not job or job.get('status') != 'running':
            return None, 'no running generation job'
        job['status'] = 'stopping'
        proc = job.get('proc')
    _gen_append(job, 'stop requested')
    if proc and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
        # escalate in background
        def _kill_later():
            try:
                proc.wait(timeout=8)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        threading.Thread(target=_kill_later, daemon=True).start()
    return _generation_job_snapshot(job), None


# --- Helpers ---

def read_experts_config():
    try:
        with open(EXPERTS_JSON) as f:
            return json.load(f)
    except Exception:
        return {'experts': []}

EVAL_DIR = os.path.join(DATA, '_eval')
ROUTER_PATH = os.path.join(DATA, 'router', 'router.npz')
# Router class order from training/train_router.py (v4)
ROUTER_NAMES = ['greeting', 'emotion', 'knowledge', 'coding', 'cot',
                'python', 'horse', 'fish', 'reptiles', 'tree']
_eval_lock = threading.Lock()
_router_lock = threading.Lock()
_router_state = {'obj': None, 'sig': None}

def _format_experts_json(cfg):
    """Re-render data/experts.json in the repo's original compact style
    (one-line expert entries, 2-space outer / 4-space inner objects) so that
    config writes diff only on real changes, not full-file reformatting."""
    parts = ['{', '  "experts": [']
    experts = cfg.get('experts', [])
    for i, e in enumerate(experts):
        suffix = ',' if i < len(experts) - 1 else ''
        parts.append(f'    {json.dumps(e, separators=(", ", ": "))}{suffix}')
    parts.append('  ],')
    ordered = [k for k in ('quality_filter', 'watcher') if k in cfg]
    for k in tuple(cfg):
        if k in ('quality_filter', 'watcher') or k == 'experts':
            continue
        ordered.append(k)
    for i, k in enumerate(ordered):
        if isinstance(cfg[k], dict):
            sub = json.dumps(cfg[k], indent=2).splitlines()
            body = "\n".join([sub[0]] + ['  ' + ln for ln in sub[1:]])
        else:
            body = json.dumps(cfg[k], separators=(", ", ": "))
        suffix = ',' if i < len(ordered) - 1 else ''
        parts.append(f'  "{k}": {body}{suffix}')
    parts.append('}')
    return '\n'.join(parts) + '\n'

def _save_experts_json(cfg):
    """Atomically rewrite data/experts.json (temp file + os.replace)."""
    fd, tmp = tempfile.mkstemp(dir=DATA, suffix='.json.tmp')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(_format_experts_json(cfg))
        os.replace(tmp, EXPERTS_JSON)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise

def load_router():
    """Load RouterNet, refreshing the cache when router.npz changes."""
    try:
        st = os.stat(ROUTER_PATH)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        with _router_lock:
            _router_state['obj'] = None
            _router_state['sig'] = None
        return None
    with _router_lock:
        if _router_state['obj'] is not None and _router_state['sig'] == sig:
            return _router_state['obj']
        try:
            from router import RouterNet
            obj = RouterNet.load(ROUTER_PATH)
        except Exception:
            obj = None
        _router_state['obj'] = obj
        _router_state['sig'] = sig if obj is not None else None
        return obj

def suite_config_for(name):
    """Per-expert suite config (n_questions/pass_pct) from data/experts.json."""
    cfg = read_experts_config()
    for e in cfg.get('experts', []):
        if e['name'] == name:
            s = e.get('suite') or {}
            try:
                nq = int(s.get('n_questions', 30))
            except (TypeError, ValueError):
                nq = 30
            try:
                pp = int(s.get('pass_pct', 70))
            except (TypeError, ValueError):
                pp = 70
            return {'n_questions': max(1, min(nq, 300)), 'pass_pct': pp}
    return {'n_questions': 30, 'pass_pct': 70}

def _append_eval(name, rec):
    """Append a test-suite result to data/_eval/{name}.json (flock-protected)."""
    try:
        os.makedirs(EVAL_DIR, exist_ok=True)
        path = os.path.join(EVAL_DIR, f'{name}.json')
        lock_path = os.path.join(EVAL_DIR, '.lock')
        with open(lock_path, 'a'):
            pass
        with _eval_lock:
            with open(lock_path, 'rb+') as lf:
                fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                try:
                    recs = []
                    if os.path.exists(path):
                        try:
                            with open(path) as f:
                                recs = json.load(f)
                            if not isinstance(recs, list):
                                recs = []
                        except Exception:
                            recs = []
                    recs.append(rec)
                    recs = recs[-500:]
                    fd, tmp = tempfile.mkstemp(dir=EVAL_DIR, suffix='.tmp')
                    try:
                        with os.fdopen(fd, 'w') as f:
                            json.dump(recs, f, indent=2)
                        os.replace(tmp, path)
                    except Exception:
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
                        raise
                finally:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception as e:
        print(f"ERROR: append_eval {name}: {e}", flush=True)

def build_prompt(history, msg, window=4, seq_len=1024):
    """Port of server.py build_prompt — same User:/Joe: format with token budget.

    history: list of {role, content} dicts or 'User: ...'/'Joe: ...' strings.
    window: max turns (user+Joe pairs) of context to include.
    Falls back to build_test_prompt when no usable history.
    """
    new_turn = f"User: {msg}\nJoe:"
    new_ids = TOK.encode(new_turn)
    budget = seq_len - len(new_ids) - 2
    try:
        window = max(1, min(20, int(window)))
    except (TypeError, ValueError):
        window = 4
    items = history[-window * 2:] if history else []
    lines = []
    for item in items:
        if isinstance(item, str):
            s = item.strip()
            if s.startswith('Joe:'):
                role, text = 'joe', s[4:].strip()
            elif s.startswith('User:'):
                role, text = 'user', s[5:].strip()
            else:
                role, text = 'user', s
        elif isinstance(item, dict):
            role = str(item.get('role', 'user')).lower()
            role = 'joe' if role in ('assistant', 'joe') else 'user'
            text = str(item.get('content', ''))
        else:
            continue
        if not text:
            continue
        lines.append(('User' if role == 'user' else 'Joe', text))
    if not lines:
        return build_test_prompt(msg, seq_len=seq_len)
    included = []
    used = 0
    for role, text in reversed(lines):
        cost = len(TOK.encode(f"{role}: {text}\n"))
        if used + cost > budget:
            break
        included.append(f"{role}: {text}")
        used += cost
    included.reverse()
    history_text = "\n".join(included)
    if not history_text:
        return build_test_prompt(msg, seq_len=seq_len)
    return history_text + "\n" + new_turn

def _softmax(x):
    x = NP.asarray(x, dtype=float)
    x = x - x.max()
    e = NP.exp(x)
    return e / e.sum()

def generate_variant(model, prompt, max_new=60, temperature=0.5, top_k=0):
    """Sampled/greedy generation for the sweep grid. Returns (text, stopped_at_marker)."""
    ids = TOK.encode(prompt)
    STOPS = ['\nUser:', '\nJoe:']
    buf = ''
    for _ in range(max_new):
        ctx = NP.array(ids[-model.T:], dtype=NP.int32)
        logits, _ = model.forward(ctx)
        logits = logits[-1].astype(NP.float64)
        if top_k and top_k > 0 and top_k < len(logits):
            k = int(top_k)
            keep = NP.argpartition(logits, -k)[-k:]
            masked = NP.full_like(logits, -NP.inf)
            masked[keep] = logits[keep]
            logits = masked
        if temperature and temperature > 0:
            probs = _softmax(logits / temperature)
            if not NP.all(NP.isfinite(probs)):
                probs = NP.ones(len(probs)) / len(probs)
            next_id = int(NP.random.choice(len(probs), p=probs))
        else:
            next_id = int(NP.argmax(logits))
        ids.append(next_id)
        token = TOK.id_to_token.get(next_id, '')
        if not token:
            continue
        buf += token
        for stop in STOPS:
            if stop in buf:
                cut = buf.index(stop)
                return buf[:cut], True
    return buf, False

def _staleness():
    """Feat 48: git staleness + per-expert local steps. Robust, null on failure."""
    result = {
        'behind': False, 'local_sha': None, 'remote_sha': None,
        'remote_date': None, 'note': None, 'experts': [],
    }
    try:
        r = subprocess.run(['git', 'remote'], capture_output=True, text=True, timeout=5, cwd=BASE)
        remotes = [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except Exception:
        remotes = []
    picked = next((x for x in remotes if x in ('jb', 'origin')), remotes[0] if remotes else None)
    try:
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=5, cwd=BASE)
        result['local_sha'] = r.stdout.strip() if r.returncode == 0 else None
    except Exception:
        pass
    if picked:
        try:
            r = subprocess.run(['git', 'ls-remote', picked, 'main'],
                               capture_output=True, text=True, timeout=10, cwd=BASE)
            line = r.stdout.splitlines()
            if line and line[0].split():
                result['remote_sha'] = line[0].split()[0]
        except Exception:
            pass
    tracking = None
    for ref in ('origin/main', 'jb/main'):
        try:
            r = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', ref],
                               capture_output=True, text=True, timeout=5, cwd=BASE)
            if r.returncode == 0:
                tracking = ref
                break
        except Exception:
            break
    if tracking:
        behind_count = None
        try:
            r = subprocess.run(['git', 'rev-list', '--count', f'HEAD..{tracking}'],
                               capture_output=True, text=True, timeout=5, cwd=BASE)
            if r.returncode == 0:
                behind_count = int(r.stdout.strip())
        except Exception:
            pass
        remote_date = None
        try:
            r = subprocess.run(['git', 'log', tracking, '-1', '--format=%ct'],
                               capture_output=True, text=True, timeout=5, cwd=BASE)
            if r.returncode == 0 and r.stdout.strip():
                remote_date = int(r.stdout.strip())
        except Exception:
            pass
        result['remote_date'] = remote_date
        result['behind'] = (behind_count or 0) > 0
        result['note'] = (f'{behind_count} commits behind {tracking}'
                          if result['behind'] else 'up to date')
    else:
        result['note'] = 'no tracking ref; checkout a branch tracking origin/main or jb/main'
    cfg = read_experts_config()
    for e in cfg.get('experts', []):
        if not e.get('enabled', True):
            continue
        info = get_expert_info(e['name'], e)
        result['experts'].append({'name': e['name'], 'step': info['step'], 'loss': info['loss']})
    return result

def get_log_path(name):
    return os.path.join(DATA, 'experts', name, 'training.log')

def get_lock_path(name):
    return os.path.join(DATA, 'experts', name, 'training.lock')

def get_model_path(name, file_ref):
    return os.path.join(DATA, file_ref)

def _cmdline_matches_expert(cmdline, name=None):
    """True when cmdline is a train_expert process (optionally matching exact --name)."""
    parts = cmdline.split()
    is_trainer = any(p.endswith('train_expert.py') for p in parts)
    if not is_trainer:
        return False
    if name is None:
        return True
    for i, part in enumerate(parts):
        if part == '--name':
            return i + 1 < len(parts) and parts[i + 1] == name
    return False


def is_process_alive(pid, name=None):
    try:
        os.kill(pid, 0)
    except (OSError, ProcessLookupError):
        return False
    # On macOS, /proc doesn't exist. Use subprocess to check state + cmdline.
    try:
        result = subprocess.run(['ps', '-p', str(pid), '-o', 'state=,args='],
                                capture_output=True, text=True, timeout=2)
        out = result.stdout.strip()
        if not out:
            return False
        state = out.split(None, 1)[0]
        # Zombies are dead: kill(pid,0) and ps both still "succeed".
        if state.startswith('Z') or 'defunct' in out:
            return False
        return _cmdline_matches_expert(out, name)
    except Exception:
        return False

def reap_children():
    """Poll/reap known Popen children so they never linger as zombies."""
    with _state_lock:
        for pid in list(child_popens):
            proc = child_popens[pid]
            try:
                rc = proc.poll()
            except (ChildProcessError, OSError):
                rc = -1
            if rc is not None:
                child_popens.pop(pid, None)

def scan_stale_locks():
    """Return names whose training.lock PID is dead or file is corrupt."""
    stale = []
    expert_dir = os.path.join(DATA, 'experts')
    if not os.path.isdir(expert_dir):
        return stale
    for fname in sorted(os.listdir(expert_dir)):
        fpath = os.path.join(expert_dir, fname, 'training.lock')
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath) as f:
                pid = int(f.read().strip())
            if not is_process_alive(pid, fname):
                stale.append(fname)
        except (ValueError, OSError):
            stale.append(fname)
    return stale

def process_list():
    try:
        result = subprocess.run(['ps', 'aux'], capture_output=True, text=True, timeout=5)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f'ps exited {result.returncode}')
        return result.stdout.splitlines()[1:]
    except Exception as e:
        print(f'WARNING: unable to inspect processes: {e}', flush=True)
        return []

def find_expert_pid(name, processes=None):
    """Find PID of a live train_expert.py process for this exact expert name."""
    lines = process_list() if processes is None else processes
    for line in lines:
        if not _cmdline_matches_expert(line, name):
            continue
        parts = line.split()
        if len(parts) > 1:
            try:
                return int(parts[1])
            except ValueError:
                continue
    return None

def expert_is_running(name):
    if name in training and is_process_alive(training[name]['pid'], name):
        return True
    return find_expert_pid(name) is not None

def script_pid(marker, processes=None):
    """Find PID of a running process whose cmdline contains marker."""
    lines = process_list() if processes is None else processes
    for line in lines:
        if marker in line:
            parts = line.split()
            if parts:
                return int(parts[1])
    return None

def script_running(marker, processes=None):
    return script_pid(marker, processes) is not None

def stop_script(marker):
    """SIGTERM the target process and its direct children (never the whole group)."""
    pid = script_pid(marker)
    if pid is None:
        return False
    children = []
    try:
        result = subprocess.run(['ps', '-o', 'pid=,ppid=,args='], capture_output=True, text=True, timeout=5)
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 2)
            if len(parts) >= 3 and parts[1] == str(pid):
                try:
                    children.append(int(parts[0]))
                except ValueError:
                    pass
    except Exception:
        pass
    ok = False
    for p in [pid] + children:
        try:
            os.kill(p, signal.SIGTERM)
            ok = True
        except (OSError, ProcessLookupError):
            pass
    return ok

def _lock_owned_by(name, pid):
    """Check if PID is a train_expert process running this specific expert."""
    try:
        result = subprocess.run(['ps', '-p', str(pid), '-o', 'args='],
                               capture_output=True, text=True, timeout=2)
        return _cmdline_matches_expert(result.stdout, name)
    except Exception:
        return False

def count_running():
    with _state_lock:
        return sum(1 for n, t in training.items() if is_process_alive(t['pid'], n))

def _stop_expert(name):
    """Stop a running expert, including paused jobs. Returns True if stopped/not running."""
    pid = None
    with _state_lock:
        if name in training:
            pid = training[name]['pid']
    lock_path = get_lock_path(name)
    if not pid and os.path.exists(lock_path):
        try:
            with open(lock_path) as f:
                pid = int(f.read().strip())
        except (ValueError, OSError):
            pass
    stopped = True
    if pid and is_process_alive(pid, name) and _lock_owned_by(name, pid):
        pgid = None
        try:
            pgid = os.getpgid(pid)
        except (ProcessLookupError, OSError):
            pass
        if pgid is not None:
            # SIGCONT first so SIGSTOPped jobs can actually handle SIGTERM.
            for sig in (signal.SIGCONT, signal.SIGTERM):
                try:
                    os.killpg(pgid, sig)
                except (ProcessLookupError, OSError):
                    pass
        for _ in range(60):
            if not is_process_alive(pid, name):
                break
            time.sleep(0.5)
        if is_process_alive(pid, name):
            if pgid is not None:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass
            for _ in range(10):
                if not is_process_alive(pid, name):
                    break
                time.sleep(0.2)
        stopped = not is_process_alive(pid, name)
        if not stopped:
            return False
        if os.path.exists(lock_path):
            try:
                with open(lock_path) as f:
                    lock_pid = int(f.read().strip())
                if lock_pid == pid:
                    os.remove(lock_path)
            except (ValueError, OSError):
                pass
    with _state_lock:
        if name in training and (pid is None or training[name].get('pid') == pid):
            del training[name]
    if pid is not None and stopped:
        _notify_async(f"Training stopped for {name}")
    return stopped

def process_queue(stop_excess=False):
    """Optionally stop excess running experts, then start queued items."""
    with _state_lock:
        if max_concurrent <= 0:
            return
        running_names = [n for n in training if is_process_alive(training[n]['pid'], n)]
        if stop_excess:
            while len(running_names) > max_concurrent and running_names:
                victim = running_names.pop()
                _stop_expert(victim)
        failed = []
        while queue and len(running_names) < max_concurrent:
            item = queue.pop(0)
            norm, err = _normalize_training_params(item.get('params'))
            if norm is None:
                print(f"Queue: dropping invalid job {item.get('name')}: {err}", flush=True)
                continue
            if _start_training(item['name'], norm):
                running_names.append(item['name'])
            else:
                print(f"Queue: failed to start {item['name']}, holding", flush=True)
                item['_attempts'] = item.get('_attempts', 0) + 1
                if item['_attempts'] < 2:
                    failed.append(item)
                else:
                    print(f"Queue: dropping repeatedly failing job {item['name']}", flush=True)
        # Re-queue transient failures that aren't actually running (and not already queued).
        for item in failed:
            name = item['name']
            if not expert_is_running(name) and not any(q['name'] == name for q in queue):
                print(f"Queue: re-queuing {name}", flush=True)
                queue.append(item)


def _normalize_training_params(params):
    """Validate/normalize /api/train params. Returns (clean_dict, error_string)."""
    if not isinstance(params, dict):
        return None, 'params must be an object'
    try:
        steps = int(params.get('steps', 1000))
        lr = float(params.get('lr', 3e-4))
        batch = int(params.get('batch', 8))
        seq_len = int(params.get('seq_len', 128))
        save_raw = params.get('save')
        save_every = 0 if save_raw in (None, '') else int(save_raw)
        push_raw = params.get('push')
        push_every = 0 if push_raw in (None, '') else int(push_raw)
        log_raw = params.get('log')
        log_every = 100 if log_raw in (None, '') else int(log_raw)
        sample_raw = params.get('sample')
        sample_every = 0 if sample_raw in (None, '') else int(sample_raw)
    except (TypeError, ValueError):
        return None, 'invalid training parameters'
    if steps < 1:
        return None, 'steps must be >= 1'
    if not math.isfinite(lr) or lr <= 0:
        return None, 'lr must be a positive finite number'
    if batch < 1:
        return None, 'batch must be >= 1'
    if seq_len < 1:
        return None, 'seq_len must be >= 1'
    if save_every < 0 or push_every < 0 or sample_every < 0 or log_every < 1:
        return None, 'save/push/sample must be >= 0 and log >= 1'
    return {
        'steps': steps,
        'lr': lr,
        'batch': batch,
        'seq_len': seq_len,
        'resume': bool(params.get('resume', False)),
        'save': save_every,
        'push': push_every,
        'log': log_every,
        'sample': sample_every,
    }, None


def _start_training(name, params):
    """Actually spawn the training subprocess. Returns True on success."""
    norm, _err = _normalize_training_params(params)
    if norm is None:
        return False
    steps = norm['steps']
    lr = norm['lr']
    batch = norm['batch']
    seq_len = norm['seq_len']
    resume = norm['resume']
    save_every = norm['save']
    push_every = norm['push']
    log_every = norm['log']
    sample_every = norm['sample']

    # Check already running
    if name in training and is_process_alive(training[name]['pid'], name):
        return False

    # Clean stale
    if name in training:
        del training[name]

    lock_path = get_lock_path(name)
    if os.path.exists(lock_path):
        try:
            with open(lock_path) as f:
                pid = int(f.read().strip())
            if _lock_owned_by(name, pid):
                return False
            os.remove(lock_path)
        except (ValueError, OSError):
            try:
                os.remove(lock_path)
            except OSError:
                pass

    # Only pass --resume when a checkpoint actually exists. Without one,
    # train_expert.py's --resume path overrides --lr/schedule with RESUME_LR.
    if resume:
        cfg = read_experts_config()
        file_ref = f'experts/{name}/{name}.npz'
        for entry in cfg.get('experts', []):
            if entry.get('name') == name:
                file_ref = entry.get('file', file_ref)
                break
        model_path = get_model_path(name, file_ref)
        if not os.path.exists(model_path):
            print(f"Note: {name} has no checkpoint at {model_path}; starting without --resume", flush=True)
            resume = False

    cmd = [PYTHON, os.path.join(BASE, 'training', 'train_expert.py')]
    cmd += ['--backend', 'numpy']  # numpy is always present; don't die if mlx is missing
    cmd += ['--name', name, '--steps', str(steps), '--lr', str(lr),
            '--batch', str(batch), '--seq_len', str(seq_len)]
    if resume:
        cmd.append('--resume')
    if save_every > 0:
        cmd += ['--save', str(save_every)]
    if push_every > 0:
        cmd += ['--push', str(push_every)]
    else:
        cmd += ['--push', '0']
    if log_every != 100:
        cmd += ['--log', str(log_every)]
    if sample_every > 0:
        cmd += ['--sample', str(sample_every)]

    expert_dir = os.path.join(DATA, 'experts', name)
    os.makedirs(expert_dir, exist_ok=True)
    stderr_log = None
    try:
        stderr_log = open(os.path.join(expert_dir, 'train_stderr.log'), 'a')
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=stderr_log,
            cwd=BASE,
            start_new_session=True,
        )
        pid_str = str(proc.pid)
        child_popens[proc.pid] = proc
        with open(lock_path, 'w') as f:
            f.write(pid_str)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        training[name] = {
            'pid': proc.pid,
            'target': steps,
            'start_time': time.time(),
            'params': {**norm, 'resume': resume},
        }
        # Verify process survived initial startup
        time.sleep(2)
        if proc.poll() is not None:
            # Process died immediately
            stderr_log.close()
            with open(os.path.join(DATA, 'experts', name, 'train_stderr.log')) as f:
                err = f.read().strip()
            if name in training:
                del training[name]
            if os.path.exists(lock_path):
                os.remove(lock_path)
            print(f"ERROR: {name} training died immediately (code={proc.returncode}): {err[:500]}")
            return False
        _notify_async(f"Training started for {name}")
        return True
    except Exception as e:
        print(f"ERROR: failed to start {name}: {e}")
        return False
    finally:
        if stderr_log is not None:
            stderr_log.close()

def parse_last_data_line(log_path):
    if not os.path.exists(log_path):
        return None
    last_data = None
    with open(log_path, 'rb') as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_SH)
        try:
            f.seek(0, 2)
            size = f.tell()
            read_size = min(size, 65536)
            f.seek(max(0, size - read_size))
            for line in f.read().decode('utf-8', errors='replace').splitlines():
                line = line.strip()
                if line and not line.startswith('#') and ',' in line:
                    parts = line.split(',')
                    if len(parts) >= 5:
                        try:
                            int(parts[0])
                            float(parts[1])
                            float(parts[2])
                            float(parts[3])
                            last_data = line
                        except (ValueError, IndexError):
                            pass
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    if not last_data:
        return None
    parts = last_data.split(',')
    try:
        ts_str = parts[4]
        if ts_str.startswith('[PHONE]'):
            ts_str = ts_str.replace('[PHONE]', '').lstrip('.')
        timestamp = float(ts_str) if ts_str else time.time()
        return {
            'step': int(parts[0]),
            'loss': float(parts[1]),
            'lr': float(parts[2]),
            'speed': float(parts[3]),
            'timestamp': timestamp,
        }
    except (ValueError, IndexError):
        return None

_run_marker_cache = {}

def parse_last_run_marker(log_path):
    try:
        st = os.stat(log_path)
    except OSError:
        return None, None
    signature = (st.st_mtime_ns, st.st_size)
    cached = _run_marker_cache.get(log_path)
    if cached and cached[0] == signature:
        return cached[1]

    marker = None
    try:
        with open(log_path, errors='replace') as f:
            for line in f:
                line = line.strip()
                if line.startswith('#') and any(tag in line for tag in ('FINISH', 'START', 'RESUME')):
                    marker = line
    except OSError:
        return None, None

    ran_at = None
    last_step = None
    if marker:
        match = re.search(r'\[([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8})\]', marker)
        ran_at = match.group(1) if match else ''
        match = re.search(r'step (\d+)', marker)
        last_step = int(match.group(1)) if match else None
    result = (ran_at, last_step)
    _run_marker_cache[log_path] = (signature, result)
    return result

_bpe_stats_cache = {}  # {name: (train_mtime_ns, tokens, chars, coverage)} -> BPE efficiency (feat 15)
_bpe_stats_pending = set()
_bpe_stats_lock = threading.Lock()
_bpe_job_queue = queue_module.Queue()
_bpe_worker_started = False

def _bpe_stats_worker():
    while True:
        name, key = _bpe_job_queue.get()
        train_path = os.path.join(DATA, 'experts', name, f'{name}_train.txt')
        try:
            tokens = 0
            chars = 0
            vocab = set()
            with open(train_path) as f:
                for line in f:
                    if not line.strip():
                        continue
                    chars += len(line)
                    ids = TOK.encode(line.strip())
                    tokens += len(ids)
                    vocab.update(ids)
            st = os.stat(train_path)
            if (st.st_mtime_ns, st.st_size) == key:
                stats = {
                    'tokens': tokens,
                    'chars': chars,
                    'coverage': round(len(vocab) / 2000.0, 3),
                }
                with _bpe_stats_lock:
                    _bpe_stats_cache[name] = (key, stats)
        except Exception as e:
            print(f'WARNING: unable to compute BPE stats for {name}: {e}', flush=True)
            with _bpe_stats_lock:
                _bpe_stats_cache[name] = (key, None)
        finally:
            with _bpe_stats_lock:
                _bpe_stats_pending.discard(name)
            _bpe_job_queue.task_done()

def bpe_stats_for(name):
    """Return cached BPE stats and compute missing values off the request thread."""
    global _bpe_worker_started
    train_path = os.path.join(DATA, 'experts', name, f'{name}_train.txt')
    try:
        st = os.stat(train_path)
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    with _bpe_stats_lock:
        cached = _bpe_stats_cache.get(name)
        if cached and cached[0] == key:
            return cached[1]
        if name in _bpe_stats_pending:
            return None
        _bpe_stats_pending.add(name)
        if not _bpe_worker_started:
            threading.Thread(target=_bpe_stats_worker, daemon=True).start()
            _bpe_worker_started = True
        _bpe_job_queue.put((name, key))
    return None

_train_line_cache = {}

def train_line_count(path):
    try:
        st = os.stat(path)
    except OSError:
        return 0
    signature = (st.st_mtime_ns, st.st_size)
    cached = _train_line_cache.get(path)
    if cached and cached[0] == signature:
        return cached[1]
    try:
        with open(path) as f:
            count = sum(1 for _ in f)
    except OSError:
        return 0
    _train_line_cache[path] = (signature, count)
    return count

_data_hash_cache = {}  # {name: (train_mtime_ns, sha1hex)} -> retrain-recommended signal (feat 66)

def data_hash_for(name):
    train_path = os.path.join(DATA, 'experts', name, f'{name}_train.txt')
    try:
        st = os.stat(train_path)
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    cached = _data_hash_cache.get(name)
    if cached and cached[0] == key:
        return cached[1]
    try:
        h = hashlib.sha1()
        with open(train_path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 16), b''):
                h.update(chunk)
        digest = h.hexdigest()
        _data_hash_cache[name] = (key, digest)
        return digest
    except Exception:
        return None

def git_dirty_for(path):
    """Feature 83: is a file modified vs HEAD? Cheap git check."""
    try:
        r = subprocess.run(['git', 'status', '--porcelain', '--', path],
                            capture_output=True, text=True, timeout=5, cwd=BASE)
        return bool(r.stdout.strip())
    except Exception:
        return False

def git_dirty_paths(paths):
    """Return dirty paths from one git status scan instead of one process per expert."""
    try:
        result = subprocess.run(
            ['git', 'status', '--porcelain', '--', *paths],
            capture_output=True, text=True, timeout=10, cwd=BASE,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f'git status exited {result.returncode}')
        dirty = set()
        for line in result.stdout.splitlines():
            path = line[3:].strip()
            dirty.add(path.split(' -> ', 1)[-1])
        return dirty
    except Exception as e:
        print(f'WARNING: unable to inspect training-data git status: {e}', flush=True)
        return set()

def fleet_resources():
    """Feature 71: CPU/RAM/disk meters for the summary bar."""
    try:
        out = subprocess.run(['ps', '-A', '-o', '%cpu=,%mem='],
                            capture_output=True, text=True, timeout=5).stdout.splitlines()
        cpu = ram = 0.0
        from collections import Counter
        for line in out:
            parts = line.split()
            if len(parts) == 2:
                try:
                    cpu += float(parts[0])
                    ram += float(parts[1])
                except ValueError:
                    pass
        disk = shutil.disk_usage(DATA)
        return {'cpu': round(cpu, 1), 'ram': round(ram, 1), 'disk_free_gb': round(disk.free / 1e9, 1)}
    except Exception:
        return None

def smart_eta(cur_step, target, speed, history=None):
    """Features 55/90/98: EMA-trend ETA (hours) to target + cost estimate."""
    if not speed or speed <= 0 or cur_step is None or target is None:
        return None
    steps_left = max(0, int(target) - int(cur_step))
    if history and len(history) >= 5:
        recent = [p.get('speed') for p in history[-12:] if p.get('speed')]
        if recent:
            speed = sum(recent) / len(recent)
    hours = (steps_left / speed) / 3600.0
    return {'steps_left': steps_left, 'hours': round(hours, 2), 'add': 'goal'}

def parse_target_from_log(log_path):
    if not os.path.exists(log_path):
        return None
    last_match = None
    with open(log_path, 'rb') as f:
        f.seek(0, 2)
        size = f.tell()
        read_size = min(size, 16384)
        f.seek(max(0, size - read_size))
        for line in f.read().decode('utf-8', errors='replace').splitlines():
            line = line.strip()
            if line.startswith('#') and ('START:' in line or 'RESUME:' in line):
                last_match = line
    if not last_match:
        return None
    m = re.search(r'--steps\s+(\d+)', last_match)
    if m:
        return int(m.group(1))
    return None

def parse_push_from_log(log_path):
    if not os.path.exists(log_path):
        return None
    last_match = None
    with open(log_path, 'rb') as f:
        f.seek(0, 2)
        size = f.tell()
        read_size = min(size, 16384)
        f.seek(max(0, size - read_size))
        for line in f.read().decode('utf-8', errors='replace').splitlines():
            line = line.strip()
            if line.startswith('#') and ('START:' in line or 'RESUME:' in line):
                last_match = line
    if not last_match:
        return None
    m = re.search(r'--push\s+(\d+)', last_match)
    if m:
        return int(m.group(1))
    return 0

_model_info_cache = {}

def model_card_metadata(model_path):
    try:
        st = os.stat(model_path)
    except OSError:
        return None
    signature = (st.st_mtime_ns, st.st_size)
    cached = _model_info_cache.get(model_path)
    if cached and cached[0] == signature:
        return cached[1]
    if NP is None:
        return None

    try:
        with NP.load(model_path, allow_pickle=False) as archive:
            metadata = {
                key: int(archive[key].item())
                for key in ('__n_layers__', '__embed_dim__', '__seq_len__')
                if key in archive.files
            }

        param_count = 0
        with zipfile.ZipFile(model_path) as archive:
            for member in archive.infolist():
                filename = member.filename.rsplit('/', 1)[-1]
                if not filename.startswith('p_') or not filename.endswith('.npy'):
                    continue
                with archive.open(member) as array_file:
                    magic = array_file.read(8)
                    if magic[:6] != b'\x93NUMPY':
                        raise ValueError(f'invalid NumPy array header in {member.filename}')
                    major = magic[6]
                    length_bytes = array_file.read(2 if major == 1 else 4)
                    header_length = struct.unpack('<H' if major == 1 else '<I', length_bytes)[0]
                    header = ast.literal_eval(array_file.read(header_length).decode('latin1').strip())
                    param_count += math.prod(header['shape'])
        metadata['params'] = param_count
        _model_info_cache[model_path] = (signature, metadata)
        return metadata
    except Exception as e:
        print(f'WARNING: unable to read model metadata from {model_path}: {e}', flush=True)
        _model_info_cache[model_path] = (signature, None)
        return None

def get_expert_info(name, cfg_entry, processes=None, dirty_paths=None):
    log_path = get_log_path(name)
    lock_path = get_lock_path(name)
    model_path = get_model_path(name, cfg_entry.get('file', ''))
    train_path = os.path.join(DATA, 'experts', name, f'{name}_train.txt')

    info = {
        'name': name,
        'running': False,
        'queued': False,
        'step': 0,
        'target': None,
        'loss': None,
        'lr': None,
        'speed': None,
        'params': None,
        'layers': None,
        'dim': None,
        'seq_len': None,
        'file_size': None,
        'log_key': None,
        'train_lines': 0,
        'loss_goal': cfg_entry.get('loss_goal', 0.044),
        'priority': int(cfg_entry.get('priority', 0)),
        'skip_thern': bool(cfg_entry.get('skip_thern', False)),
        'enabled': bool(cfg_entry.get('enabled', True)),
        'suite': cfg_entry.get('suite', {}),
        'paused': False,
        'ran_at': None,
        'last_step': None,
        'bpe': None,
        'data_hash': None,
        'git_dirty': False,
        'eta': None,
        'queue_pos': None,
    }
    try:
        st = os.stat(log_path)
        info['log_key'] = f'{st.st_mtime_ns}:{st.st_size}'
    except OSError:
        info['log_key'] = None

    # Model metadata
    if os.path.exists(model_path):
        info['file_size'] = os.path.getsize(model_path)
        metadata = model_card_metadata(model_path)
        if metadata:
            info['params'] = metadata.get('params')
            info['layers'] = metadata.get('__n_layers__', 0)
            info['dim'] = metadata.get('__embed_dim__', 0)
            info['seq_len'] = metadata.get('__seq_len__', 0)

    if os.path.exists(train_path):
        info['train_lines'] = train_line_count(train_path)

    last_data = parse_last_data_line(log_path)
    if last_data:
        info['step'] = last_data['step']
        info['loss'] = last_data['loss']
        info['lr'] = last_data['lr']
        info['speed'] = last_data['speed']

    info['target'] = None
    if name in training and training[name].get('target'):
        info['target'] = int(training[name]['target'])
    if info['target'] is None:
        info['target'] = parse_target_from_log(log_path)
    if info['target'] is None:
        info['target'] = info['step']

    # Running state
    if name in training:
        pid = training[name]['pid']
        if is_process_alive(pid, name):
            info['running'] = True
        else:
            del training[name]
            if os.path.exists(lock_path):
                try:
                    os.remove(lock_path)
                except OSError:
                    pass

    if not info['running'] and os.path.exists(lock_path):
        try:
            with open(lock_path) as f:
                pid = int(f.read().strip())
            if _lock_owned_by(name, pid):
                info['running'] = True
                training[name] = {
                    'pid': pid,
                    'target': info['target'] or 0,
                    'start_time': time.time(),
                    'params': {},
                }
            else:
                os.remove(lock_path)
        except (ValueError, OSError):
            pass

    # Fallback: live train_expert.py process not covered by training dict or lock
    if not info['running'] and not (time.time() - just_stopped.get(name, 0) < 20):
        live_pid = find_expert_pid(name, processes)
        if live_pid is not None:
            info['running'] = True
            training[name] = {
                'pid': live_pid,
                'target': info['target'] or 0,
                'start_time': time.time(),
                'params': {},
            }

    # Queue state
    if not info['running']:
        for i, item in enumerate(queue):
            if item['name'] == name:
                info['queued'] = True
                info['queue_pos'] = i + 1
                break

    # Last-trained timestamp/step from log (feat 80)
    info['ran_at'], info['last_step'] = parse_last_run_marker(log_path)

    # BPE stats + data hash + git dirty + EMA ETA (feats 15/66/83/55)
    if TOK is not None:
        info['bpe'] = bpe_stats_for(name)
    info['data_hash'] = data_hash_for(name)
    train_relpath = os.path.relpath(train_path, BASE)
    info['git_dirty'] = (
        git_dirty_for(train_relpath) if dirty_paths is None else train_relpath in dirty_paths
    )
    info['eta'] = smart_eta(info['step'], info['target'], info['speed'])
    info['paused'] = bool(training.get(name, {}).get('paused', False)) if info['running'] else False
    push_every = None
    if name in training:
        params = training[name].get('params') or {}
        if 'push' in params:
            try:
                push_every = int(params['push'])
            except (TypeError, ValueError):
                push_every = None
    if push_every is None:
        push_every = parse_push_from_log(log_path)
    info['push_every'] = int(push_every or 0)

    return info

def sync_state():
    cfg = read_experts_config()
    with _state_lock:
        for entry in cfg.get('experts', []):
            name = entry['name']
            lock_path = get_lock_path(name)

            if name in training:
                pid = training[name]['pid']
                if not is_process_alive(pid, name) and find_expert_pid(name) is None:
                    # Training finished normally - notify before cleanup
                    _notify_async(f"Training finished for {name}")
                    del training[name]
                    if os.path.exists(lock_path):
                        try:
                            os.remove(lock_path)
                        except OSError:
                            pass

            elif os.path.exists(lock_path):
                try:
                    with open(lock_path) as f:
                        pid = int(f.read().strip())
                    if _lock_owned_by(name, pid):
                        info = get_expert_info(name, entry)
                        training[name] = {
                            'pid': pid,
                            'target': info['target'] or 0,
                            'start_time': time.time(),
                            'params': {},
                        }
                    else:
                        os.remove(lock_path)
                except (ValueError, OSError):
                    pass

        # After syncing, try to start queued items
        process_queue()

def cleanup_stale():
    """Remove dead processes from training dict."""
    stale = []
    with _state_lock:
        for name, info in training.items():
            if not is_process_alive(info['pid'], name) and find_expert_pid(name) is None:
                stale.append(name)
        for name in stale:
            del training[name]
            lock_path = get_lock_path(name)
            if os.path.exists(lock_path):
                try:
                    os.remove(lock_path)
                except OSError:
                    pass
    if stale:
        print(f"Cleaned up stale processes: {', '.join(stale)}")

def _watchdog_tick():
    """Features 18/19: divergence watchdog + auto-stop at goal.

    Call without holding _state_lock; stop/wait can take seconds.
    """
    cfg = read_experts_config()
    watcher = cfg.get('watcher', {})
    if not watcher.get('enabled', True):
        return
    sigma = float(watcher.get('divergence_sigma', 3.0))
    auto_goal = bool(watcher.get('auto_stop_at_goal', False))
    with _state_lock:
        names = list(training.keys())
    for name in names:
        with _state_lock:
            entry = training.get(name)
            pid = entry['pid'] if entry else None
        if pid is None:
            continue
        if not is_process_alive(pid, name):
            continue
        hist = _recent_losses(name, 40)
        if not hist:
            continue
        recent = hist[-5:]
        recent_avg = sum(recent) / len(recent)
        # --- auto-stop at goal (feat 19) ---
        if auto_goal:
            entry = None
            for e in cfg.get('experts', []):
                if e['name'] == name:
                    entry = e
                    break
            goal = (entry or {}).get('loss_goal', 0.044)
            if recent_avg <= goal:
                _notify_async(f'auto-stop: "{name}" reached loss goal {goal:.4f}')
                _stop_expert(name)
                return
        # --- divergence watchdog (feat 18) ---
        if len(hist) >= 10:
            mean = sum(hist) / len(hist)
            var = sum((x - mean) ** 2 for x in hist) / len(hist)
            std = var ** 0.5
            if std > 0 and recent_avg > mean + sigma * std:
                _notify_async(f'auto-stop: "{name}" diverging (loss {recent_avg:.4f} > {mean:.4f}+{sigma}σ)')
                _stop_expert(name)

def _recent_losses(name, n):
    log_path = get_log_path(name)
    vals = []
    if not os.path.exists(log_path):
        return vals
    try:
        with open(log_path, 'rb') as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_SH)
            try:
                for line in f.read().decode('utf-8', errors='replace').splitlines():
                    line = line.strip()
                    if line and not line.startswith('#') and ',' in line:
                        parts = line.split(',')
                        try:
                            if len(parts) >= 2:
                                vals.append(float(parts[1]))
                        except ValueError:
                            pass
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    return vals[-n:]

def monitor_loop():
    while True:
        try:
            time.sleep(5)
            reap_children()
            with _state_lock:
                _now = time.time()
                for _n in [n for n, t in just_stopped.items() if _now - t > 20]:
                    just_stopped.pop(_n, None)
            sync_state()
            cleanup_stale()
            _watchdog_tick()
        except Exception as e:
            print(f"monitor_loop error: {e}", flush=True)

monitor_thread = threading.Thread(target=monitor_loop, daemon=True)
_model_cache = {}
_model_cache_lock = threading.Lock()

# --- Test chat generation ---

_KEYWORD_STOPWORDS = {
    'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
    'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
    'should', 'may', 'might', 'must', 'can', 'to', 'of', 'in', 'on', 'at',
    'by', 'for', 'with', 'about', 'as', 'from', 'up', 'down', 'out', 'over',
    'under', 'again', 'further', 'then', 'once', 'here', 'there', 'when',
    'where', 'why', 'how', 'all', 'any', 'both', 'each', 'few', 'more',
    'most', 'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own',
    'same', 'so', 'than', 'too', 'very', 'just', 'and', 'but', 'if', 'or',
    'because', 'until', 'while', 'against', 'between', 'into', 'through',
    'during', 'before', 'after', 'above', 'below', 'off', 'it', 'its',
    'this', 'that', 'these', 'those', 'i', 'you', 'your', 'am', 'we', 'they',
}

def _keyword_match(expected, actual):
    """Heuristic answer scorer: require near-complete expected-content coverage."""
    if expected.strip() == actual.strip():
        return True

    def words(text):
        text = text.lower()
        text = re.sub(r'[^\w\s]', ' ', text)
        return [w for w in text.split() if w]

    def content(ws):
        return [w for w in ws if w not in _KEYWORD_STOPWORDS and len(w) > 1]

    exp_all = words(expected)
    act_all = words(actual)
    if not exp_all:
        return not act_all
    exp_keys = set(content(exp_all))
    act_keys = set(content(act_all))
    if exp_keys:
        overlap = exp_keys & act_keys
        coverage = len(overlap) / len(exp_keys)
        return coverage >= 0.8
    # Expected answer consists only of short/stop words: require all its words.
    act_set = set(act_all)
    return all(w in act_set for w in exp_all)

def load_expert_model(name):
    if NP is None or TOK is None:
        return None
    cfg = read_experts_config()
    for entry in cfg.get('experts', []):
        if entry['name'] == name:
            model_path = os.path.join(DATA, entry.get('file', ''))
            try:
                st = os.stat(model_path)
            except OSError:
                with _model_cache_lock:
                    _model_cache.pop(name, None)
                return None
            sig = (st.st_mtime_ns, st.st_size)
            with _model_cache_lock:
                cached = _model_cache.get(name)
                if cached and cached[0] == model_path and cached[1] == sig:
                    return cached[2]
            try:
                model = JoeBrain.load(model_path)
            except Exception:
                with _model_cache_lock:
                    _model_cache.pop(name, None)
                return None
            with _model_cache_lock:
                _model_cache[name] = (model_path, sig, model)
            return model
    return None

def build_test_prompt(msg, seq_len=1024):
    try:
        seq_len = max(8, int(seq_len))
    except (TypeError, ValueError):
        seq_len = 1024
    new_turn = f"User: {msg}\nJoe:"
    ids = TOK.encode(new_turn)
    if len(ids) >= seq_len:
        framing = TOK.encode("User: \nJoe:")
        keep = max(1, seq_len - len(framing))
        msg_ids = TOK.encode(msg)
        msg = TOK.decode(msg_ids[:keep])
        new_turn = f"User: {msg}\nJoe:"
        # Guard against tokenization differences after decoding.
        while len(TOK.encode(new_turn)) >= seq_len and len(msg) > 1:
            msg = msg[:max(1, len(msg) // 2)]
            new_turn = f"User: {msg}\nJoe:"
    return new_turn

def _load_qa_pairs(name):
    """Parse User:/Joe: turns, retaining preceding turns within each block.

    Prefer held-out examples from {name}_test.txt and fall back to the training
    corpus when no usable test pairs exist. Blank lines separate conversation
    blocks. Each pair is (history, question, expected); history contains the
    earlier User/Joe turns from the same block.
    """
    for fname, label in ((f'{name}_test.txt', 'test'), (f'{name}_train.txt', 'train')):
        path = os.path.join(DATA, 'experts', name, fname)
        if not os.path.exists(path):
            continue
        try:
            with open(path) as f:
                content = f.read()
        except Exception:
            continue
        pairs = []
        history = []
        current_q = None
        current_q_history = []
        for line in content.splitlines():
            if not line.strip():
                history = []
                current_q = None
                continue
            if line.startswith('User:'):
                current_q = line[5:].strip()
                current_q_history = list(history)
            elif line.startswith('Joe:') and current_q is not None:
                answer = line[4:].strip()
                if current_q and answer:
                    pairs.append((current_q_history, current_q, answer))
                    history = current_q_history + [
                        {'role': 'user', 'content': current_q},
                        {'role': 'joe', 'content': answer},
                    ]
                current_q = None
        if pairs:
            return pairs, label, len(pairs)
    return None, None, 0

def generate_stream(model, prompt, max_new=150):
    """True per-token streaming generator.

    Yields the safe prefix on every step instead of buffering up to 46 chars,
    so the client sees text appear in real time. Holds back at most
    (max_stop_len - 1) chars so a stop marker (\\nUser: / \\nJoe:) is never
    leaked into the output even when it's split across two model tokens.
    """
    ids = TOK.encode(prompt)
    STOPS = ['\nUser:', '\nJoe:']
    reserve = max(len(s) for s in STOPS) - 1
    buf = ''
    for _ in range(max_new):
        ctx = NP.array(ids[-model.T:], dtype=NP.int32)
        logits, _ = model.forward(ctx)
        next_id = int(NP.argmax(logits[-1]))
        ids.append(next_id)
        token = TOK.id_to_token.get(next_id, '')
        if not token:
            continue
        buf += token
        for stop in STOPS:
            if stop in buf:
                cut = buf.index(stop)
                if cut > 0:
                    yield buf[:cut]
                return
        if len(buf) > reserve:
            yield buf[:-reserve]
            buf = buf[-reserve:]
    if buf:
        yield buf

def test_generation_options(temperature, top_k, max_new):
    try:
        temperature = float(temperature)
    except (TypeError, ValueError):
        temperature = 1.0
    if not math.isfinite(temperature):
        temperature = 1.0
    temperature = max(0.0, min(2.0, temperature))
    try:
        top_k = int(top_k)
    except (TypeError, ValueError):
        top_k = 40
    top_k = max(0, min(100, top_k))
    try:
        max_new = int(max_new)
    except (TypeError, ValueError):
        max_new = 150
    max_new = max(1, min(500, max_new))
    return temperature, top_k, max_new

def generate_test_answer(model, prompt, temperature=1.0, top_k=40, max_new=150):
    if temperature > 0:
        answer, _stopped = generate_variant(
            model, prompt, max_new=max_new, temperature=temperature, top_k=top_k
        )
        return answer
    return ''.join(generate_stream(model, prompt, max_new=max_new))

# --- HTTP Handler ---

class TrainingHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == '/api/experts':
            self._handle_experts_list()
            return

        if parsed.path == '/api/wizard-status':
            qs = parse_qs(parsed.query)
            self._handle_wizard_status(qs.get('id', [''])[0].strip())
            return

        if parsed.path == '/ping':
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'ok')
            return

        if parsed.path == '/api/logs':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0].strip()
            self._handle_log_stream(name)
            return

        if parsed.path == '/api/logdata':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0].strip()
            window = qs.get('window', ['all'])[0].strip()
            self._handle_log_data(name, window)
            return

        if parsed.path == '/api/test':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0].strip()
            seed = qs.get('seed', [''])[0].strip()
            self._handle_test_suite(
                name,
                seed=seed,
                temperature=qs.get('temp', ['1.0'])[0],
                top_k=qs.get('top_k', ['40'])[0],
                max_new=qs.get('max_new', ['150'])[0],
                window=qs.get('window', ['4'])[0],
            )
            return

        if parsed.path == '/api/test-stream':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0].strip()
            seed = qs.get('seed', [''])[0].strip()
            self._handle_test_stream(
                name,
                seed=seed,
                temperature=qs.get('temp', ['1.0'])[0],
                top_k=qs.get('top_k', ['40'])[0],
                max_new=qs.get('max_new', ['150'])[0],
                window=qs.get('window', ['4'])[0],
            )
            return

        if parsed.path == '/api/events':
            self._handle_events_stream()
            return

        if parsed.path == '/api/evals':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0].strip()
            self._handle_evals(name)
            return

        if parsed.path == '/api/router-info':
            self._handle_router_info()
            return

        if parsed.path == '/api/rotation':
            self._handle_rotation_get()
            return

        if parsed.path == '/api/config':
            self._handle_config_get()
            return

        if parsed.path == '/api/bundle':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0].strip()
            self._handle_bundle(name)
            return

        if parsed.path == '/api/staleness':
            self._handle_staleness()
            return

        if parsed.path == '/api/paused-external':
            self._handle_paused_external()
            return

        if parsed.path == '/api/generation/status':
            qs = parse_qs(parsed.query)
            expert = (qs.get('expert', [''])[0] or '').strip()
            include_log = (qs.get('log', ['0'])[0] or '0') in ('1', 'true', 'yes')
            log_limit = qs.get('log_limit', ['200'])[0]
            self._handle_generation_status(expert, include_log, log_limit)
            return

        if parsed.path == '/api/generation/briefs':
            qs = parse_qs(parsed.query)
            expert = (qs.get('expert', [''])[0] or '').strip()
            self._handle_generation_briefs(expert)
            return

        # Serve static files
        path = parsed.path.lstrip('/')
        if path == '' or path == '/':
            path = 'index.html'

        static_assets = {
            'js/markdown.js': (os.path.join(BASE, 'js', 'markdown.js'), 'application/javascript'),
            'favicon.svg': (os.path.join(BASE, 'favicon.svg'), 'image/svg+xml'),
        }
        if path in static_assets:
            asset_path, content_type = static_assets[path]
            filepath = os.path.realpath(asset_path)
            try:
                with open(filepath, 'rb') as f:
                    data = f.read()
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', len(data))
                self.end_headers()
                self.wfile.write(data)
                return
            except OSError:
                self.send_response(404)
                self.end_headers()
                return

        try:
            filepath = os.path.realpath(os.path.join(TRAINING_UI, path))
            ui_root = os.path.realpath(TRAINING_UI)
            if filepath != ui_root and not filepath.startswith(ui_root + os.sep):
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b'Forbidden')
                return
        except (ValueError, OSError):
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'Bad request')
            return
        if not os.path.exists(filepath) or not os.path.isfile(filepath):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not found')
            return

        ext = os.path.splitext(filepath)[1]
        types = {
            '.html': 'text/html', '.js': 'application/javascript',
            '.css': 'text/css', '.json': 'application/json',
            '.png': 'image/png', '.svg': 'image/svg+xml',
        }
        ctype = types.get(ext, 'application/octet-stream')
        with open(filepath, 'rb') as f:
            data = f.read()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', len(data))
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get('Content-Length', 0))
        except (TypeError, ValueError):
            self._json({'error': 'invalid Content-Length'}, 400)
            return
        if length > 10 * 1024 * 1024:
            self._json({'error': 'request body too large'}, 413)
            return
        body = self.rfile.read(length) if length > 0 else b''
        try:
            data = json.loads(body) if body else {}
        except Exception:
            self._json({'error': 'invalid json'}, 400)
            return
        if not isinstance(data, dict):
            self._json({'error': 'expected JSON object'}, 400)
            return

        if parsed.path == '/api/train':
            self._handle_start_training(data)
            return
        if parsed.path == '/api/stop':
            self._handle_stop_training(data)
            return
        if parsed.path == '/api/queue':
            self._handle_queue_update(data)
            return
        if parsed.path == '/api/dequeue':
            self._handle_dequeue(data)
            return
        if parsed.path == '/api/thern':
            self._handle_start_thern()
            return
        if parsed.path == '/api/start_36':
            self._handle_start_36h()
            return
        if parsed.path == '/api/test':
            self._handle_test_chat(data)
            return
        if parsed.path == '/api/ask-all':
            self._handle_ask_all(data)
            return
        if parsed.path == '/api/retrain-router':
            self._handle_retrain_router()
            return
        if parsed.path == '/api/rotation':
            self._handle_rotation_post(data)
            return
        if parsed.path == '/api/queue-move':
            self._handle_queue_move(data)
            return
        if parsed.path == '/api/queue-all':
            self._handle_queue_all()
            return
        if parsed.path == '/api/pause-fleet':
            self._handle_pause_fleet(data)
            return
        if parsed.path == '/api/pause':
            self._handle_pause(data)
            return
        if parsed.path == '/api/config':
            self._handle_config_post(data)
            return
        if parsed.path == '/api/tags':
            self._handle_tags(data)
            return
        if parsed.path == '/api/sweep':
            self._handle_sweep(data)
            return
        if parsed.path == '/api/clean-shall':
            self._handle_clean_shall(data)
            return
        if parsed.path == '/api/tokenize':
            self._handle_tokenize(data)
            return
        if parsed.path == '/api/samples':
            self._handle_samples(data)
            return
        if parsed.path == '/api/merge-review':
            self._handle_merge_review(data)
            return
        if parsed.path == '/api/wizard':
            self._handle_wizard(data)
            return
        if parsed.path == '/api/generation/start':
            self._handle_generation_start(data)
            return
        if parsed.path == '/api/generation/stop':
            self._handle_generation_stop(data)
            return
        if parsed.path == '/api/generation/prep':
            self._handle_generation_prep(data)
            return
        if parsed.path == '/api/generation/merge':
            self._handle_generation_merge(data)
            return

        self._json({'error': 'not found'}, 404)

    def do_OPTIONS(self):
        self.send_response(200)
        for k, v in _cors_headers(self.headers.get('Origin')):
            self.send_header(k, v)
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def _handle_experts_list(self):
        cleanup_stale()
        sync_state()
        cfg = read_experts_config()
        entries = [e for e in cfg.get('experts', []) if e.get('enabled', True)]
        processes = process_list()
        dirty_paths = git_dirty_paths([
            os.path.relpath(os.path.join(DATA, 'experts', e['name'], f"{e['name']}_train.txt"), BASE)
            for e in entries
        ])
        with _state_lock:
            experts = []
            for entry in entries:
                info = get_expert_info(entry['name'], entry, processes, dirty_paths)
                experts.append(info)
            payload = {
                'experts': experts,
                'max_concurrent': max_concurrent,
                'running_count': count_running(),
                'queue': [item['name'] for item in queue],
                'thern_running': script_running('thern.py', processes),
                'start36_running': script_running('start_36h.sh', processes),
                'watcher': cfg.get('watcher', {}),
                'resources': fleet_resources(),
                'avg_loss': (round(sum(e['loss'] for e in experts if e.get('loss') is not None) /
                                   max(1, sum(1 for e in experts if e.get('loss') is not None)), 4)
                             if any(e.get('loss') is not None for e in experts) else None),
                'total_step': sum(e.get('step') or 0 for e in experts),
            }
        # Squad health (feat 100): % of experts within 1.5x goal (feat 100)
        healthy = 0
        scored = 0
        for e in experts:
            goal = e.get('loss_goal') or 0.044
            loss = e.get('loss')
            if loss is not None:
                scored += 1
                if loss <= goal * 1.5:
                    healthy += 1
        payload['squad_health'] = round(100.0 * healthy / max(1, scored), 0)
        self._json(payload)

    def _handle_events_stream(self):
        """Feature 77: SSE live card updates replacing 5s polling."""
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'keep-alive')
        for k, v in _cors_headers(self.headers.get('Origin')):
            self.send_header(k, v)
        self.end_headers()
        try:
            self.connection.settimeout(20)
        except Exception:
            pass
        try:
            interval = 2.0
            max_duration = 600
            start = time.time()
            sent_key = None
            while time.time() - start < max_duration:
                cfg = read_experts_config()
                with _state_lock:
                    payload = self._snapshot(cfg)
                stable = str([(e['name'], e['running'], e['queued']) for e in payload['experts']])
                stats = str(payload.get('total_step')) + '|' + str(payload.get('running_count'))
                digest = stable + stats + '|' + json.dumps(payload.get('resources', {}))
                if digest != sent_key:
                    sent_key = digest
                    try:
                        self.wfile.write(b'data: ' + json.dumps(payload).encode() + b'\n\n')
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        break
                time.sleep(interval)
            try:
                self.wfile.write(b'event: close\ndata: {"reason":"max_duration"}\n\n')
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
        except Exception:
            try:
                self.wfile.write(b'event: close\ndata: {"reason":"error"}\n\n')
                self.wfile.flush()
            except Exception:
                pass

    def _snapshot(self, cfg):
        experts = []
        entries = [e for e in cfg.get('experts', []) if e.get('enabled', True)]
        processes = process_list()
        dirty_paths = git_dirty_paths([
            os.path.relpath(os.path.join(DATA, 'experts', e['name'], f"{e['name']}_train.txt"), BASE)
            for e in entries
        ])
        for entry in entries:
            info = get_expert_info(entry['name'], entry, processes, dirty_paths)
            experts.append(info)
        payload = {
            'experts': experts,
            'max_concurrent': max_concurrent,
            'running_count': count_running(),
            'queue': [item['name'] for item in queue],
            'thern_running': script_running('thern.py', processes),
            'start36_running': script_running('start_36h.sh', processes),
            'watcher': cfg.get('watcher', {}),
            'resources': fleet_resources(),
            'avg_loss': (round(sum(e['loss'] for e in experts if e.get('loss') is not None) /
                               max(1, sum(1 for e in experts if e.get('loss') is not None)), 4)
                         if any(e.get('loss') is not None for e in experts) else None),
            'total_step': sum(e.get('step') or 0 for e in experts),
        }
        healthy = 0
        scored = 0
        for e in experts:
            goal = e.get('loss_goal') or 0.044
            loss = e.get('loss')
            if loss is not None:
                scored += 1
                if loss <= goal * 1.5:
                    healthy += 1
        payload['squad_health'] = round(100.0 * healthy / max(1, scored), 0)
        return payload

    def _handle_log_stream(self, name):
        global _log_stream_active
        cleanup_stale()
        if not name:
            self._json({'error': 'missing name param'}, 400)
            return
        cfg = read_experts_config()
        valid_names = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid_names:
            self._json({'error': 'invalid expert name'}, 400)
            return
        log_path = get_log_path(name)
        if not os.path.exists(log_path):
            self._json({'error': f'no log for {name}'}, 404)
            return

        with _log_stream_lock:
            if _log_stream_active >= MAX_LOG_STREAMS:
                self._json({'error': 'too many active log streams'}, 429)
                return
            _log_stream_active += 1
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            for k, v in _cors_headers(self.headers.get('Origin')):
                self.send_header(k, v)
            self.end_headers()
            try:
                self.connection.settimeout(120)
            except Exception:
                pass

            stream_start = time.time()
            max_duration = 120

            try:
                with open(log_path, 'rb') as f:
                    f.seek(0, 2)
                    size = f.tell()
                    start = max(0, size - 4096)
                    f.seek(start)
                    for line in f.read().decode('utf-8', errors='replace').splitlines():
                        if line.strip():
                            msg = json.dumps({'line': line})
                            self.wfile.write(f'data: {msg}\n\n'.encode())
                    self.wfile.flush()
                    initial_end = size
            except Exception:
                initial_end = 0

            last_offset = initial_end
            try:
                with open(log_path, 'rb') as f:
                    f.seek(0, 2)
                    if last_offset == 0:
                        last_offset = f.tell()
                    while True:
                        if last_offset > os.path.getsize(log_path):
                            last_offset = 0
                        f.seek(last_offset)
                        new_data = f.read()
                        if new_data:
                            last_offset = f.tell()
                            for line in new_data.decode('utf-8', errors='replace').splitlines():
                                if line.strip():
                                    msg = json.dumps({'line': line})
                                    try:
                                        self.wfile.write(f'data: {msg}\n\n'.encode())
                                        self.wfile.flush()
                                    except Exception:
                                        return
                        if name not in training and not os.path.exists(get_lock_path(name)):
                            try:
                                msg = json.dumps({'done': True})
                                self.wfile.write(f'data: {msg}\n\n'.encode())
                                self.wfile.flush()
                            except Exception:
                                pass
                            return
                        if time.time() - stream_start > max_duration:
                            msg = json.dumps({'done': True, 'reason': 'max_duration'})
                            self.wfile.write(f'data: {msg}\n\n'.encode())
                            self.wfile.flush()
                            return
                        time.sleep(1)
            except Exception:
                # Never leave the client hanging: send a final done event.
                try:
                    msg = json.dumps({'done': True, 'reason': 'error'})
                    self.wfile.write(f'data: {msg}\n\n'.encode())
                    self.wfile.flush()
                except Exception:
                    pass
        finally:
            with _log_stream_lock:
                _log_stream_active -= 1

    def _handle_log_data(self, name, window='all'):
        if not name:
            self._json({'error': 'missing name param'}, 400)
            return
        cfg = read_experts_config()
        valid_names = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid_names:
            self._json({'error': 'invalid expert name'}, 400)
            return
        log_path = get_log_path(name)
        if not os.path.exists(log_path):
            self._json({'data': [], 'history': []})
            return

        data_points = []
        history = []
        try:
            with open(log_path, 'r', errors='replace') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith('#'):
                        entry = {'raw': line}
                        m = re.search(r'\[(.*?)\]', line)
                        if m:
                            entry['time'] = m.group(1)
                        if 'START:' in line:
                            entry['type'] = 'start'
                        elif 'RESUME:' in line:
                            entry['type'] = 'resume'
                        elif 'FINISH' in line:
                            entry['type'] = 'finish'
                        elif 'STOP' in line:
                            entry['type'] = 'stop'
                        elif 'INTERRUPT' in line:
                            entry['type'] = 'interrupt'
                        elif 'ERROR' in line:
                            entry['type'] = 'error'
                        elif 'SAMPLE' in line:
                            entry['type'] = 'sample'
                            sm = re.search(r'step (\d+)', line)
                            if sm:
                                entry['step'] = int(sm.group(1))
                        else:
                            entry['type'] = 'info'
                        history.append(entry)
                    else:
                        parts = line.split(',')
                        if len(parts) >= 5:
                            try:
                                ts_str = parts[4]
                                if ts_str.startswith('[PHONE]'):
                                    ts_str = ts_str.replace('[PHONE]', '').lstrip('.')
                                timestamp = float(ts_str) if ts_str else 0
                                loss = float(parts[1])
                                lr = float(parts[2])
                                speed = float(parts[3])
                                if not (math.isfinite(loss) and math.isfinite(lr) and math.isfinite(speed) and math.isfinite(timestamp)):
                                    continue
                                data_points.append({
                                    'step': int(parts[0]),
                                    'loss': loss,
                                    'lr': lr,
                                    'speed': speed,
                                    'time': timestamp,
                                })
                            except (ValueError, IndexError):
                                pass
        except Exception:
            pass

        now = time.time()
        if window == 'run' and data_points:
            run_start = None
            for e in history:
                if e.get('type') in ('start', 'resume') and e.get('time'):
                    try:
                        run_start = time.mktime(time.strptime(e['time'], '%Y-%m-%d %H:%M:%S'))
                    except (ValueError, OSError, OverflowError):
                        continue
            if run_start is not None:
                data_points = [d for d in data_points if d['time'] >= run_start]
            else:
                first_ts = data_points[0]['time']
                data_points = [d for d in data_points if d['time'] >= first_ts]
        elif window == '1d':
            cutoff = now - 86400
            data_points = [d for d in data_points if d['time'] >= cutoff]
        elif window == '1w':
            cutoff = now - 604800
            data_points = [d for d in data_points if d['time'] >= cutoff]

        self._json({'data': data_points, 'history': history})

    def _handle_start_training(self, data):
        name = (data.get('name') or '').strip()
        if not name:
            self._json({'error': 'missing name'}, 400)
            return

        cfg = read_experts_config()
        valid_names = [e['name'] for e in cfg.get('experts', []) if e.get('enabled', True)]
        if name not in valid_names:
            self._json({'error': f'unknown expert: {name}'}, 400)
            return

        norm, err = _normalize_training_params(data)
        if norm is None:
            self._json({'error': err}, 400)
            return

        with _state_lock:
            # Force-clean stale entries (PID reuse or dead process)
            if name in training and not is_process_alive(training[name]['pid'], name):
                del training[name]
                lock_path = get_lock_path(name)
                if os.path.exists(lock_path):
                    try:
                        os.remove(lock_path)
                    except OSError:
                        pass

            # Already running?
            if name in training and is_process_alive(training[name]['pid'], name):
                self._json({'error': f'{name} is already training'})
                return

            # Already queued?
            for item in queue:
                if item['name'] == name:
                    self._json({'error': f'{name} is already in the queue'})
                    return

            # Under limit? Start immediately
            if count_running() < max_concurrent:
                ok = _start_training(name, norm)
                if ok:
                    self._json({'ok': True, 'started': True})
                else:
                    self._json({'error': f'failed to start {name}'}, 500)
            else:
                # Add validated params to queue
                queue.append({'name': name, 'params': norm})
                self._json({'ok': True, 'queued': True, 'position': len(queue)})

    def _handle_stop_training(self, data):
        name = (data.get('name') or '').strip()
        if not name:
            self._json({'error': 'missing name'}, 400)
            return

        cfg = read_experts_config()
        valid_names = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid_names:
            self._json({'error': f'invalid expert name: {name}'}, 400)
            return

        lock_path = get_lock_path(name)
        removed_from_queue = False
        pid = None
        stale = False
        with _state_lock:
            # Remove from queue if queued
            for i, item in enumerate(queue):
                if item['name'] == name:
                    queue.pop(i)
                    removed_from_queue = True
                    break

            # Determine target PID from training dict or lock file.
            if name in training:
                cand = training[name]['pid']
                if is_process_alive(cand, name) and _lock_owned_by(name, cand):
                    pid = cand
                else:
                    del training[name]
                    stale = True
            if pid is None and os.path.exists(lock_path):
                try:
                    with open(lock_path) as f:
                        cand = int(f.read().strip())
                    if is_process_alive(cand, name) and _lock_owned_by(name, cand):
                        pid = cand
                    else:
                        stale = True
                except (ValueError, OSError):
                    stale = True

        if pid is None:
            # Clean up dead/stale ownership records only; never signal an
            # unverified PID.
            with _state_lock:
                if name in training and not is_process_alive(training[name]['pid'], name):
                    del training[name]
                if stale and os.path.exists(lock_path):
                    try:
                        os.remove(lock_path)
                    except OSError:
                        pass
                process_queue()
            if removed_from_queue:
                self._json({'ok': True, 'removed_from_queue': True})
            else:
                self._json({'error': f'{name} is not training'})
            return

        # Stop outside _state_lock so other requests are not blocked ~10s.
        just_stopped[name] = time.time()
        pgid = None
        try:
            pgid = os.getpgid(pid)
        except (ProcessLookupError, OSError):
            pass
        if pgid is not None:
            # SIGCONT revives SIGSTOPped jobs so they can handle SIGTERM.
            for sig in (signal.SIGCONT, signal.SIGTERM):
                try:
                    os.killpg(pgid, sig)
                except (ProcessLookupError, OSError):
                    pass
        for _ in range(20):
            if not is_process_alive(pid, name):
                break
            time.sleep(0.5)
        if is_process_alive(pid, name):
            if pgid is not None:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass
            for _ in range(10):
                if not is_process_alive(pid, name):
                    break
                time.sleep(0.2)
        exited = not is_process_alive(pid, name)

        if not exited:
            # Keep ownership info/lock so the user can retry; do not report success.
            self._json({'error': f'failed to stop {name}; pid {pid} is still alive'}, 500)
            return

        with _state_lock:
            if name in training and training[name].get('pid') == pid:
                del training[name]
            child_popens.pop(pid, None)
            # Only remove the lock if it still refers to the pid we stopped.
            try:
                with open(lock_path) as f:
                    lock_pid = int(f.read().strip())
                if lock_pid == pid:
                    os.remove(lock_path)
            except (ValueError, OSError):
                pass
            process_queue()
        just_stopped[name] = time.time()
        _notify_async(f"Training stopped for {name}")
        if removed_from_queue:
            self._json({'ok': True, 'removed_from_queue': True})
        else:
            self._json({'ok': True})

    def _handle_queue_update(self, data):
        global max_concurrent
        with _state_lock:
            new_max = data.get('max_concurrent')
            if new_max is not None:
                try:
                    new_max = int(new_max)
                except (TypeError, ValueError):
                    self._json({'error': 'invalid max_concurrent'}, 400)
                    return
                if new_max < 0 or new_max > 6:
                    self._json({'error': 'max_concurrent must be between 0 and 6'}, 400)
                    return
                confirm_stop = bool(data.get('confirm_stop') or data.get('confirmed'))
                running = [n for n in training if is_process_alive(training[n]['pid'], n)]
                if new_max > 0 and len(running) > new_max and not confirm_stop:
                    excess = len(running) - new_max
                    self._json({
                        'error': f'lowering max_concurrent to {new_max} would stop '
                                 f'{excess} running job(s): {", ".join(running)}; '
                                 'resend with confirm_stop=true to confirm',
                        'requires_confirmation': True,
                        'running': running,
                        'current_max': max_concurrent,
                    }, 409)
                    return
                max_concurrent = new_max
                process_queue(stop_excess=bool(confirm_stop and new_max > 0))
            payload = {'ok': True, 'max_concurrent': max_concurrent, 'queue': [i['name'] for i in queue]}
        self._json(payload)

    def _handle_dequeue(self, data):
        name = (data.get('name') or '').strip()
        result = None
        with _state_lock:
            for i, item in enumerate(queue):
                if item['name'] == name:
                    queue.pop(i)
                    result = {'ok': True}
                    break
            process_queue()
            if result is None:
                result = {'error': f'{name} not in queue'}
        self._json(result)

    def _handle_test_chat(self, data):
        self.close_connection = True
        name = (data.get('expert') or '').strip()
        msg = (data.get('msg') or '').strip()
        if not name:
            self._json({'error': 'missing expert'}, 400)
            return
        if not msg:
            self._json({'error': 'missing msg'}, 400)
            return
        if TOK is None:
            self._json({'error': 'tokenizer not loaded'}, 500)
            return

        model = load_expert_model(name)
        if model is None:
            self._json({'error': f'could not load model for {name}'}, 500)
            return

        history = data.get('history') or []
        window = 4
        try:
            window = max(1, min(20, int(data.get('window', 4))))
        except (TypeError, ValueError):
            window = 4
        if history:
            prompt = build_prompt(history, msg, window=window, seq_len=model.T)
        else:
            prompt = build_test_prompt(msg, seq_len=model.T)
        # Sampling params (feats 11/60): temp=0 -> greedy streaming; else generate_variant
        temperature = 1.0
        top_k = 40
        max_new = 150
        try:
            temperature = float(data.get('temp', 1.0))
        except (TypeError, ValueError):
            pass
        try:
            top_k = int(data.get('top_k', 40))
        except (TypeError, ValueError):
            pass
        try:
            max_new = max(1, min(500, int(data.get('max_new', 150))))
        except (TypeError, ValueError):
            pass
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'close')
        for k, v in _cors_headers(self.headers.get('Origin')):
            self.send_header(k, v)
        self.end_headers()

        try:
            reply = ""
            token_count = 0
            start_time = time.time()
            status_data = json.dumps({'status': 'generating', 'expert': name})
            self.wfile.write(f'data: {status_data}\n\n'.encode())
            self.wfile.flush()

            def _emit(chunk):
                nonlocal reply, token_count
                reply += chunk
                if chunk:
                    token_count = len(TOK.encode(reply))
                elapsed = time.time() - start_time
                tok_s = token_count / elapsed if elapsed > 0 else 0
                msg_data = json.dumps({'char': chunk, 'tok_s': round(tok_s, 1), 'tokens': token_count})
                self.wfile.write(f'data: {msg_data}\n\n'.encode())
                self.wfile.flush()

            if temperature and temperature > 0:
                full, _stopped = generate_variant(model, prompt, max_new=max_new, temperature=temperature, top_k=top_k)
                for chunk in [full[i:i + 4] for i in range(0, len(full), 4)]:
                    _emit(chunk)
            else:
                for chunk in generate_stream(model, prompt, max_new=max_new):
                    _emit(chunk)
            elapsed = time.time() - start_time
            avg_tok_s = token_count / elapsed if elapsed > 0 else 0
            done_data = json.dumps({'done': True, 'reply': reply, 'avg_tok_s': round(avg_tok_s, 1), 'total_tokens': token_count})
            self.wfile.write(f'data: {done_data}\n\n'.encode())
            self.wfile.flush()
        except Exception as e:
            try:
                err_data = json.dumps({'done': True, 'error': str(e)[:500]})
                self.wfile.write(f'data: {err_data}\n\n'.encode())
                self.wfile.flush()
            except Exception:
                pass

    def _handle_start_thern(self):
        """Toggle thern.py: start if stopped, stop if running."""
        if script_running('thern.py'):
            if stop_script('thern.py'):
                self._json({'ok': True, 'stopped': True, 'running': False})
            else:
                self._json({'error': 'failed to stop thern.py'}, 500)
            return
        try:
            proc = subprocess.Popen(
                [PYTHON, os.path.join(BASE, 'thern.py')],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                cwd=BASE,
            )
            child_popens[proc.pid] = proc
            self._json({'ok': True, 'started': True, 'running': True, 'pid': proc.pid})
        except Exception as e:
            self._json({'error': f'failed to start thern.py: {e}'}, 500)

    def _handle_start_36h(self):
        """Toggle start_36h.sh: start if stopped, stop if running."""
        if script_running('start_36h.sh'):
            if stop_script('start_36h.sh'):
                self._json({'ok': True, 'stopped': True, 'running': False})
            else:
                self._json({'error': 'failed to stop start_36h.sh'}, 500)
            return
        try:
            proc = subprocess.Popen(
                ['bash', os.path.join(BASE, 'start_36h.sh')],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                cwd=BASE,
            )
            child_popens[proc.pid] = proc
            self._json({'ok': True, 'started': True, 'running': True, 'pid': proc.pid})
        except Exception as e:
            self._json({'error': f'failed to start start_36h.sh: {e}'}, 500)


    def _handle_test_suite(self, name, seed=None, temperature=1.0, top_k=40, max_new=150, window=4):
        temperature, top_k, max_new = test_generation_options(temperature, top_k, max_new)
        if not name:
            self._json({'error': 'missing name param'}, 400)
            return

        cfg = read_experts_config()
        valid_names = [e['name'] for e in cfg.get('experts', []) if e.get('enabled', True)]
        if name not in valid_names:
            self._json({'error': f'unknown expert: {name}'}, 400)
            return

        if TOK is None:
            self._json({'error': 'tokenizer not loaded'}, 500)
            return

        model = load_expert_model(name)
        if model is None:
            self._json({'error': f'could not load model for {name}'}, 500)
            return

        sconf = suite_config_for(name)
        n_questions = sconf['n_questions']

        seed_val = None
        if seed:
            try:
                seed_val = int(seed)
            except (TypeError, ValueError):
                seed_val = None
        if seed_val is not None:
            random.seed(seed_val)

        qa, source, available = _load_qa_pairs(name)
        if qa is None:
            self._json({'error': f'no training/test file for {name}'}, 404)
            return

        query_set = random.sample(qa, min(n_questions, len(qa)))

        results = []
        correct = 0
        for history, question, expected in query_set:
            prompt = build_prompt(history, question, window=window, seq_len=model.T) if history else build_test_prompt(question, seq_len=model.T)
            actual = ''
            try:
                actual = generate_test_answer(model, prompt, temperature, top_k, max_new)
            except Exception:
                pass

            is_correct = _keyword_match(expected, actual)
            if is_correct:
                correct += 1

            results.append({
                'question': question,
                'expected': expected,
                'actual': actual,
                'correct': is_correct,
                'history_turns': len(history) // 2,
            })

        total = len(results)
        accuracy = (correct / total * 100) if total > 0 else 0
        held_out = (source == 'test')
        passed = bool(held_out and accuracy >= sconf['pass_pct'])

        try:
            _append_eval(name, {
                'ts': time.time(),
                'seed': seed_val,
                'correct': correct,
                'total': total,
                'accuracy': accuracy,
                'source': source,
                'held_out': held_out,
                'eligible_for_pass': held_out,
                'pass_pct': sconf['pass_pct'],
                'passed': passed,
            })
        except Exception as e:
            print(f"ERROR: persist eval for {name}: {e}", flush=True)

        self._json({
            'name': name,
            'source': source,
            'held_out': held_out,
            'available': available,
            'sampled': len(query_set),
            'correct': correct,
            'total': total,
            'accuracy': round(accuracy, 1),
            'pass_pct': sconf['pass_pct'],
            'passed': passed,
            'seed': seed_val,
            'results': results,
        })

    def _handle_test_stream(self, name, seed=None, temperature=1.0, top_k=40, max_new=150, window=4):
        temperature, top_k, max_new = test_generation_options(temperature, top_k, max_new)
        if not name:
            self._json({'error': 'missing name param'}, 400)
            return

        cfg = read_experts_config()
        valid_names = [e['name'] for e in cfg.get('experts', []) if e.get('enabled', True)]
        if name not in valid_names:
            self._json({'error': f'unknown expert: {name}'}, 400)
            return

        if TOK is None:
            self._json({'error': 'tokenizer not loaded'}, 500)
            return

        model = load_expert_model(name)
        if model is None:
            self._json({'error': f'could not load model for {name}'}, 500)
            return

        sconf = suite_config_for(name)
        n_questions = sconf['n_questions']
        pass_pct = sconf['pass_pct']

        seed_val = None
        if seed:
            try:
                seed_val = int(seed)
            except (TypeError, ValueError):
                seed_val = None
        if seed_val is not None:
            random.seed(seed_val)

        qa, source, available = _load_qa_pairs(name)
        if qa is None:
            self._json({'error': f'no training/test file for {name}'}, 404)
            return

        query_set = random.sample(qa, min(n_questions, len(qa)))

        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'close')
        for k, v in _cors_headers(self.headers.get('Origin')):
            self.send_header(k, v)
        self.end_headers()

        accuracy = 0.0
        correct = 0
        total = len(query_set)
        held_out = (source == 'test')
        completed = False
        try:
            count = 0
            for history, question, expected in query_set:
                count += 1
                prompt = build_prompt(history, question, window=window, seq_len=model.T) if history else build_test_prompt(question, seq_len=model.T)
                actual = ''
                tok_count = 0
                q_start = time.time()
                try:
                    actual = generate_test_answer(model, prompt, temperature, top_k, max_new)
                    tok_count = len(TOK.encode(actual))
                except Exception:
                    pass
                is_correct = _keyword_match(expected, actual)
                if is_correct:
                    correct += 1
                elapsed = time.time() - q_start
                avg_tok_s = tok_count / elapsed if elapsed > 0 else 0
                event = json.dumps({
                    'count': count,
                    'source': source,
                    'held_out': held_out,
                    'available': available,
                    'question': question,
                    'expected': expected,
                    'actual': actual,
                    'correct': is_correct,
                    'history_turns': len(history) // 2,
                    'correct_so_far': correct,
                    'total': total,
                    'sampled': len(query_set),
                    'n_questions': n_questions,
                    'pass_pct': pass_pct,
                    'seed': seed_val,
                    'tok_s': round(avg_tok_s, 1),
                    'tokens': tok_count,
                })
                self.wfile.write(f'data: {event}\n\n'.encode())
                self.wfile.flush()

            accuracy = round((correct / total * 100) if total else 0, 1)
            passed = bool(held_out and accuracy >= pass_pct)
            done = json.dumps({'done': True, 'correct': correct, 'total': total,
                               'accuracy': accuracy, 'pass_pct': pass_pct,
                               'source': source, 'held_out': held_out,
                               'passed': passed, 'seed': seed_val})
            self.wfile.write(f'data: {done}\n\n'.encode())
            self.wfile.flush()
            completed = True
        except Exception as e:
            try:
                err_data = json.dumps({'done': True, 'error': str(e)[:500]})
                self.wfile.write(f'data: {err_data}\n\n'.encode())
                self.wfile.flush()
            except Exception:
                pass

        # Persist only completed runs; never write partial/0% records on error.
        if completed:
            try:
                _append_eval(name, {
                    'ts': time.time(),
                    'seed': seed_val,
                    'correct': correct,
                    'total': total,
                    'accuracy': accuracy,
                    'source': source,
                    'held_out': held_out,
                    'eligible_for_pass': held_out,
                    'pass_pct': pass_pct,
                    'passed': bool(held_out and accuracy >= pass_pct),
                })
            except Exception as e:
                print(f"ERROR: persist eval for {name}: {e}", flush=True)


    def _handle_evals(self, name=''):
        """GET /api/evals[?name=] — persisted suite history."""
        if name:
            cfg = read_experts_config()
            valid_names = {e['name'] for e in cfg.get('experts', [])}
            if name not in valid_names:
                self._json({'error': f'invalid expert name: {name}'}, 400)
                return
            recs = []
            path = os.path.join(EVAL_DIR, f'{name}.json')
            if os.path.exists(path):
                try:
                    with open(path) as f:
                        recs = json.load(f)
                    if not isinstance(recs, list):
                        recs = []
                except Exception:
                    recs = []
            self._json(recs)
            return
        cfg = read_experts_config()
        out = {}
        for e in cfg.get('experts', []):
            if not e.get('enabled', True):
                continue
            recs = []
            path = os.path.join(EVAL_DIR, f"{e['name']}.json")
            if os.path.exists(path):
                try:
                    with open(path) as f:
                        recs = json.load(f)
                    if not isinstance(recs, list):
                        recs = []
                except Exception:
                    recs = []
            out[e['name']] = recs
        self._json(out)

    def _handle_router_info(self):
        self._json({'exists': os.path.exists(ROUTER_PATH)})

    def _handle_rotation_get(self):
        cfg = read_experts_config()
        experts = []
        for e in cfg.get('experts', []):
            experts.append({
                'name': e['name'],
                'priority': int(e.get('priority', 0)),
                'skip_thern': bool(e.get('skip_thern', False)),
                'enabled': bool(e.get('enabled', True)),
            })
        order = [e['name'] for e in sorted(experts, key=lambda x: (x['priority'], x['name']))]
        self._json({'experts': experts, 'order': order})

    def _handle_rotation_post(self, data):
        name = (data.get('name') or '').strip()
        cfg = read_experts_config()
        valid = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid:
            self._json({'error': f'invalid expert name: {name}'}, 400)
            return
        changed = False
        for e in cfg['experts']:
            if e['name'] != name:
                continue
            if data.get('priority') is not None:
                try:
                    e['priority'] = max(0, min(1000, int(data['priority'])))
                    changed = True
                except (TypeError, ValueError):
                    self._json({'error': 'priority must be an int'}, 400)
                    return
            if data.get('skip_thern') is not None:
                e['skip_thern'] = bool(data['skip_thern'])
                changed = True
            break
        if not changed:
            self._json({'error': 'nothing to update (provide priority or skip_thern)'}, 400)
            return
        try:
            _save_experts_json(cfg)
        except Exception as ex:
            self._json({'error': f'failed to write config: {ex}'}, 500)
            return
        self._json({'ok': True})

    def _handle_config_get(self):
        cfg = read_experts_config()
        self._json({'quality_filter': cfg.get('quality_filter', {}),
                    'watcher': cfg.get('watcher', {})})

    def _handle_config_post(self, data):
        cfg = read_experts_config()
        qf = data.get('quality_filter')
        if isinstance(qf, dict):
            cfg['quality_filter'] = {**cfg.get('quality_filter', {}), **qf}
        w = data.get('watcher')
        if isinstance(w, dict):
            cfg['watcher'] = {**cfg.get('watcher', {}), **w}
        if not isinstance(qf, dict) and not isinstance(w, dict):
            self._json({'error': 'provide quality_filter and/or watcher'}, 400)
            return
        try:
            _save_experts_json(cfg)
        except Exception as ex:
            self._json({'error': f'failed to write config: {ex}'}, 500)
            return
        self._json({'ok': True, 'quality_filter': cfg.get('quality_filter', {}),
                    'watcher': cfg.get('watcher', {})})

    def _handle_bundle(self, name):
        if not name:
            self._json({'error': 'missing name param'}, 400)
            return
        cfg = read_experts_config()
        valid_names = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid_names:
            self._json({'error': f'invalid expert name: {name}'}, 400)
            return
        src_dir = os.path.join(DATA, 'experts', name)
        if not os.path.isdir(src_dir):
            self._json({'error': f'no directory for {name}'}, 404)
            return
        wanted = {f'{name}.npz', f'{name}_train.txt', 'training.log', 'train_stderr.log'}
        found = []
        for root, _dirs, files in os.walk(src_dir):
            for fn in files:
                if fn in wanted:
                    found.append(os.path.join(root, fn))
        if not found:
            self._json({'error': f'no bundle files for {name}'}, 404)
            return
        try:
            bio = io.BytesIO()
            with zipfile.ZipFile(bio, 'w', zipfile.ZIP_DEFLATED) as zf:
                for fp in sorted(found):
                    zf.write(fp, arcname=os.path.basename(fp))
        except Exception as ex:
            self._json({'error': f'zip failed: {ex}'}, 500)
            return
        data_b = bio.getvalue()
        self.send_response(200)
        self.send_header('Content-Type', 'application/zip')
        self.send_header('Content-Length', len(data_b))
        self.send_header('Content-Disposition', f'attachment; filename="{name}.zip"')
        for k, v in _cors_headers(self.headers.get('Origin')):
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data_b)
        except BrokenPipeError:
            pass

    def _handle_staleness(self):
        self._json(_staleness())

    def _handle_paused_external(self):
        # console_watch.py (grep'd) has NO marker/state mechanism — only the
        # mom_on_console() check. No invented mechanism here.
        self._json({'paused': False, 'mechanism': None})

    def _handle_ask_all(self, data):
        msg = (data.get('msg') or '').strip()
        if not msg:
            self._json({'error': 'missing msg'}, 400)
            return
        if TOK is None:
            self._json({'error': 'tokenizer not loaded'}, 500)
            return
        cfg = read_experts_config()
        names = [e['name'] for e in cfg.get('experts', []) if e.get('enabled', True)]
        router = load_router()
        router_probs = None
        router_picked = None
        if router is not None:
            router_probs = {}
            try:
                ids = TOK.encode(msg.lower())
                if not ids:
                    ids = [1]
                probs = router.predict(ids)
                for i, n in enumerate(ROUTER_NAMES):
                    if i < len(probs):
                        router_probs[n] = float(probs[i])
                top_idx = int(NP.argmax(probs))
                if top_idx < len(ROUTER_NAMES):
                    router_picked = ROUTER_NAMES[top_idx]
            except Exception as ex:
                print(f"ask-all router warn: {ex}")
                router_probs = None
        history = data.get('history') or []
        experts = []
        for name in names:
            entry = {'name': name, 'reply': None, 'router_prob': None, 'error': None}
            if router_probs:
                entry['router_prob'] = router_probs.get(name)
            try:
                model = load_expert_model(name)
                if model is None:
                    entry['error'] = 'model load failed'
                else:
                    if history:
                        prompt = build_prompt(history, msg, seq_len=model.T)
                    else:
                        prompt = build_test_prompt(msg, seq_len=model.T)
                    entry['reply'] = ''.join(generate_stream(model, prompt, 150))
            except Exception as ex:
                entry['error'] = str(ex)[:300]
            experts.append(entry)
        self._json({'experts': experts, 'router': router_probs,
                    'router_picked': router_picked})

    def _handle_retrain_router(self):
        try:
            os.makedirs(os.path.join(DATA, 'router'), exist_ok=True)
            log_path = os.path.join(DATA, 'router', 'train.log')
            logf = open(log_path, 'a')
            try:
                proc = subprocess.Popen(
                    [PYTHON, os.path.join(BASE, 'training', 'train_router.py')],
                    stdout=logf, stderr=subprocess.STDOUT,
                    cwd=BASE, start_new_session=True,
                )
            except Exception:
                logf.close()
                raise
            logf.close()
            child_popens[proc.pid] = proc
            # Keep serving the old router until the new file appears; load_router
            # refreshes by (mtime,size) automatically.
            self._json({'ok': True, 'pid': proc.pid, 'log': log_path})
        except Exception as ex:
            self._json({'error': f'failed to start router training: {ex}'}, 500)

    def _handle_queue_move(self, data):
        name = (data.get('name') or '').strip()
        delta = data.get('delta')
        direction = (data.get('direction') or '').strip().lower()
        if delta is None and direction:
            delta = -1 if direction == 'up' else (1 if direction == 'down' else None)
        try:
            delta = int(delta)
        except (TypeError, ValueError):
            self._json({'error': 'delta or direction required'}, 400)
            return
        if delta == 0:
            self._json({'error': 'delta must be nonzero'}, 400)
            return
        with _state_lock:
            idx = None
            for i, item in enumerate(queue):
                if item['name'] == name:
                    idx = i
                    break
            if idx is None:
                self._json({'error': f'{name} not in queue'}, 400)
                return
            ni = min(max(0, idx + delta), len(queue) - 1)
            item = queue.pop(idx)
            queue.insert(ni, item)
            qnames = [q['name'] for q in queue]
        self._json({'ok': True, 'queue': qnames})

    def _handle_queue_all(self):
        with _state_lock:
            cfg = read_experts_config()
            queued = []
            for e in cfg.get('experts', []):
                if not e.get('enabled', True):
                    continue
                name = e['name']
                if expert_is_running(name) or any(q['name'] == name for q in queue):
                    continue
                info = get_expert_info(name, e)
                goal = float(e.get('loss_goal', 0.044))
                loss = info.get('loss')
                if loss is None or loss > goal:
                    queue.append({'name': name, 'params': {}})
                    queued.append(name)
            qnames = [q['name'] for q in queue]
            process_queue()
        self._json({'ok': True, 'queued': queued, 'queue': qnames})

    def _handle_pause_fleet(self, data):
        paused = bool(data.get('paused', False))
        sig = signal.SIGSTOP if paused else signal.SIGCONT
        n = 0
        with _state_lock:
            for nm in list(training):
                t = training[nm]
                if is_process_alive(t['pid'], nm):
                    try:
                        os.kill(t['pid'], sig)
                        t['paused'] = paused
                        n += 1
                    except (OSError, ProcessLookupError):
                        pass
        self._json({'ok': True, 'paused': paused, 'n_signaled': n})

    def _handle_pause(self, data):
        name = (data.get('name') or '').strip()
        paused = bool(data.get('paused', False))
        cfg = read_experts_config()
        valid = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid:
            self._json({'error': f'invalid expert name: {name}'}, 400)
            return
        with _state_lock:
            pid = None
            if name in training:
                pid = training[name]['pid']
                if not is_process_alive(pid, name):
                    pid = None
            if pid is None:
                lock_path = get_lock_path(name)
                if os.path.exists(lock_path):
                    try:
                        with open(lock_path) as f:
                            pid = int(f.read().strip())
                        if not (is_process_alive(pid, name) and _lock_owned_by(name, pid)):
                            pid = None
                    except (ValueError, OSError):
                        pid = None
            if pid is None:
                self._json({'error': f'{name} is not training'}, 400)
                return
            sig = signal.SIGSTOP if paused else signal.SIGCONT
            try:
                os.kill(pid, sig)
            except (OSError, ProcessLookupError):
                self._json({'error': f'failed to signal pid {pid}'}, 500)
                return
            if name in training:
                training[name]['paused'] = paused
        self._json({'ok': True, 'paused': paused, 'pid': pid})

    def _handle_clean_shall(self, data):
        """Remove stale training.lock files (dead PID or corrupt), report count."""
        removed = []
        for nm in scan_stale_locks():
            if find_expert_pid(nm) is not None:
                continue
            lock_path = get_lock_path(nm)
            try:
                os.remove(lock_path)
                removed.append(nm)
            except OSError:
                pass
        if removed:
            print(f"Cleaned {len(removed)} stale lock(s): {', '.join(removed)}")
        self._json({'ok': True, 'cleaned': removed})

    def _handle_tags(self, data):
        name = (data.get('name') or '').strip()
        note = (data.get('note') or '').strip()
        if not name or not note:
            self._json({'error': 'missing name or note'}, 400)
            return
        cfg = read_experts_config()
        valid = {e['name'] for e in cfg.get('experts', [])}
        if name not in valid:
            self._json({'error': f'invalid expert name: {name}'}, 400)
            return
        step = data.get('step')
        step_str = f" step={int(step)}" if step is not None else ''
        try:
            ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            log_path = get_log_path(name)
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, 'a') as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                try:
                    f.write(f"# TAG [{ts}]{step_str} {note}\n")
                    f.flush()
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except Exception as ex:
            self._json({'error': f'failed to write tag: {ex}'}, 500)
            return
        self._json({'ok': True})

    def _handle_sweep(self, data):
        msg = (data.get('msg') or '').strip()
        expert = (data.get('expert') or '').strip()
        temps = data.get('temps') or []
        topks = data.get('topks') or []
        if not msg:
            self._json({'error': 'missing msg'}, 400)
            return
        if TOK is None:
            self._json({'error': 'tokenizer not loaded'}, 500)
            return
        cfg = read_experts_config()
        valid = {e['name'] for e in cfg.get('experts', []) if e.get('enabled', True)}
        if expert not in valid:
            self._json({'error': f'unknown expert: {expert}'}, 400)
            return
        model = load_expert_model(expert)
        if model is None:
            self._json({'error': f'could not load model for {expert}'}, 500)
            return
        clean_temps = []
        for t in temps:
            try:
                clean_temps.append(float(t))
            except (TypeError, ValueError):
                pass
        if not clean_temps:
            clean_temps = [0.5]
        clean_topks = []
        for k in topks:
            try:
                clean_topks.append(max(0, int(k)))
            except (TypeError, ValueError):
                pass
        if not clean_topks:
            clean_topks = [0]
        while len(clean_temps) * len(clean_topks) > 16:
            if len(clean_temps) >= len(clean_topks):
                clean_temps.pop()
            else:
                clean_topks.pop()
        try:
            max_new = max(1, min(120, int(data.get('max_new', 60))))
        except (TypeError, ValueError):
            max_new = 60
        prompt = build_test_prompt(msg, seq_len=model.T)
        grid = []
        for t in clean_temps:
            for k in clean_topks:
                text = ''
                escaped = False
                try:
                    text, escaped = generate_variant(model, prompt, max_new, t, k)
                except Exception as ex:
                    print(f"sweep variant warn: {ex}")
                toks = TOK.encode(text)
                if len(toks) >= 2:
                    bg = list(zip(toks, toks[1:]))
                    repeat = round(1.0 - (len(set(bg)) / len(bg)), 3)
                else:
                    repeat = 0.0
                grid.append({
                    'temp': t, 'top_k': k, 'text': text,
                    'tokens': len(toks),
                    'repeat_score': repeat,
                    'stop_escape': escaped,
                })
        self._json({'ok': True, 'expert': expert, 'msg': msg, 'grid': grid})

    def _handle_tokenize(self, data):
        if TOK is None:
            self._json({'error': 'tokenizer not loaded'}, 500); return
        text = (data.get('text') or '').strip()
        if not text:
            self._json({'error': 'missing text'}, 400); return
        ids = TOK.encode(text)
        tokens = [{'token': TOK.id_to_token.get(i, ''), 'id': i} for i in ids]
        self._json({'ok': True, 'tokens': tokens, 'count': len(tokens)})

    def _handle_samples(self, data):
        name = (data.get('name') or '').strip()
        cfg = read_experts_config()
        valid = {e['name'] for e in cfg.get('experts', []) if e.get('enabled', True)}
        if name not in valid:
            self._json({'error': f'unknown expert: {name}'}, 400); return
        limit = data.get('limit')
        args = [sys.executable, os.path.join(BASE, 'training', 'panel_sample_gallery.py'), '--name', name]
        if limit:
            try:
                args += ['--limit', str(int(limit))]
            except (TypeError, ValueError):
                self._json({'error': 'invalid limit'}, 400); return
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                self._json({'error': r.stderr[:500]}, 500); return
            samples = json.loads(r.stdout.strip() or '[]')
            self._json({'ok': True, 'samples': samples})
        except subprocess.TimeoutExpired:
            self._json({'error': 'timeout'}, 504)
        except Exception as e:
            self._json({'error': str(e)[:500]}, 500)

    def _handle_merge_review(self, data):
        action = (data.get('action') or '').strip()
        args = [sys.executable, os.path.join(BASE, 'training', 'panel_merge_review.py')]
        chunk_dir = os.path.realpath(os.path.join(DATA, '_gen', 'prompts_mt'))
        expert_dir = os.path.realpath(os.path.join(DATA, 'experts'))

        def valid_chunk(chunk):
            if not re.match(r'^[A-Za-z0-9][A-Za-z0-9_.-]*$', chunk or ''):
                return False
            if '..' in chunk or '/' in chunk or '\\' in chunk:
                return False
            path = os.path.realpath(os.path.join(chunk_dir, f'{chunk}.txt'))
            return os.path.dirname(path) == chunk_dir

        def valid_expert(expert):
            if not re.match(r'^[a-z_][a-z0-9_]*$', expert or ''):
                return False
            path = os.path.realpath(os.path.join(expert_dir, expert))
            return os.path.dirname(path) == expert_dir

        if action == 'list':
            args += ['--list']
        elif action == 'show':
            chunk = (data.get('chunk') or '').strip()
            if not chunk: self._json({'error': 'missing chunk'}, 400); return
            if not valid_chunk(chunk):
                self._json({'error': 'invalid chunk name'}, 400); return
            args += ['--show', chunk]
        elif action == 'verdict':
            chunk = (data.get('chunk') or '').strip()
            idx = data.get('index')
            verdict = (data.get('verdict') or '').strip()
            if not chunk or idx is None or verdict not in ('ACCEPT','REJECT'):
                self._json({'error': 'missing chunk/index/verdict'}, 400); return
            if not valid_chunk(chunk):
                self._json({'error': 'invalid chunk name'}, 400); return
            try:
                idx = int(idx)
            except (TypeError, ValueError):
                self._json({'error': 'invalid index'}, 400); return
            if idx < 0:
                self._json({'error': 'invalid index'}, 400); return
            reviewer = (data.get('reviewer') or 'v1').strip()
            if reviewer not in ('v1', 'v2'):
                self._json({'error': 'invalid reviewer'}, 400); return
            args += ['--verdict', chunk, str(idx), verdict]
            args += ['--reviewer', reviewer]
        elif action == 'merge':
            expert = (data.get('expert') or '').strip()
            if not expert: self._json({'error': 'missing expert'}, 400); return
            if not valid_expert(expert):
                self._json({'error': 'invalid expert name'}, 400); return
            args += ['--merge', expert]
        else:
            self._json({'error': 'unknown action'}, 400); return
        args += ['--json']
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                self._json({'error': r.stderr[:500]}, 500); return
            result = json.loads(r.stdout.strip() or '[]')
            self._json({'ok': True, 'result': result})
        except subprocess.TimeoutExpired:
            self._json({'error': 'timeout'}, 504)
        except Exception as e:
            self._json({'error': str(e)[:500]}, 500)

    def _handle_wizard(self, data):
        new_name = (data.get('new_name') or '').strip()
        if not re.match(r'^[a-z_][a-z0-9_]*$', new_name):
            self._json({'error': 'invalid name (lowercase _/digits, start with letter)'}, 400); return
        steps = data.get('steps')
        force = bool(data.get('force', False))
        expert_dir = os.path.join(DATA, 'experts', new_name)
        if force and os.path.exists(expert_dir):
            confirm = data.get('confirm_overwrite')
            if not (confirm is True or confirm == new_name):
                self._json({
                    'error': f'expert {new_name} already exists; overwrite requires '
                             'confirm_overwrite set to the expert name',
                    'requires_confirmation': True,
                    'expert': new_name,
                }, 409)
                return
        args = [sys.executable, os.path.join(BASE, 'training', 'panel_wizard.py'), '--new-name', new_name]
        if steps:
            try:
                steps = int(steps)
            except (TypeError, ValueError):
                self._json({'error': 'invalid steps'}, 400); return
            if steps < 1:
                self._json({'error': 'steps must be >= 1'}, 400); return
            args += ['--steps', str(steps)]
        if force: args += ['--force']

        with _wizard_lock:
            now = time.time()
            for jid in list(_wizard_jobs):
                if _wizard_jobs[jid].get('done') and now - _wizard_jobs[jid].get('started', now) > 3600:
                    _wizard_jobs.pop(jid, None)
            if any(not j.get('done') for j in _wizard_jobs.values()):
                self._json({'error': 'a wizard job is already running'}, 409); return
            job_id = str(int(now * 1000))
            while job_id in _wizard_jobs:
                job_id += '0'
            job = {
                'name': new_name,
                'steps': [],
                'stderr': '',
                'done': False,
                'rc': None,
                'error': None,
                'started': now,
            }
            _wizard_jobs[job_id] = job

        try:
            proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                cwd=BASE,
            )
        except Exception as e:
            with _wizard_lock:
                job['error'] = str(e)[:500]
                job['done'] = True
            self._json({'error': str(e)[:500]}, 500)
            return

        def _wizard_reader():
            stderr_lines = []

            def drain_err(stream):
                for line in stream:
                    stderr_lines.append(line.rstrip())
                    del stderr_lines[:-20]

            err_thread = threading.Thread(target=drain_err, args=(proc.stderr,), daemon=True)
            err_thread.start()
            try:
                for line in proc.stdout:
                    line = line.strip()
                    if not line or not line.startswith('{'):
                        continue
                    try:
                        step = json.loads(line)
                    except Exception:
                        step = {'cmd': line[:60], 'ok': None}
                    with _wizard_lock:
                        job['steps'].append(step)
            finally:
                proc.wait()
                err_thread.join(timeout=2)
                with _wizard_lock:
                    job['rc'] = proc.returncode
                    job['stderr'] = '\n'.join(stderr_lines[-20:])[-500:]
                    job['done'] = True

        threading.Thread(target=_wizard_reader, daemon=True).start()
        self._json({'ok': True, 'started': True, 'job_id': job_id, 'name': new_name})

    def _handle_wizard_status(self, job_id):
        if not job_id:
            self._json({'error': 'missing job id'}, 400); return
        with _wizard_lock:
            job = _wizard_jobs.get(job_id)
            if job is None:
                self._json({'error': 'unknown wizard job'}, 404); return
            payload = {
                'ok': True,
                'job_id': job_id,
                'name': job.get('name'),
                'done': bool(job.get('done')),
                'rc': job.get('rc'),
                'error': job.get('error'),
                'steps': list(job.get('steps') or []),
                'stderr': job.get('stderr') or '',
            }
        self._json(payload)

    # --- Generation handlers ---

    def _handle_generation_briefs(self, expert):
        if not _validate_expert_name(expert):
            self._json({'error': 'invalid expert'}, 400)
            return
        edir = _expert_dir(expert)
        if not edir or not os.path.isdir(edir):
            self._json({'error': f'unknown expert: {expert}'}, 404)
            return
        briefs = _list_generation_briefs(expert)
        ledger = _read_progress_ledger(expert).get('briefs', {})
        for b in briefs:
            full = os.path.realpath(os.path.join(BASE, b['path']))
            b['target_pairs'] = _parse_brief_target_pairs(full)
            entry = ledger.get(b['name']) if isinstance(ledger, dict) else None
            if isinstance(entry, dict):
                b['progress'] = {
                    'pairs': entry.get('pairs'),
                    'plain_pairs': entry.get('plain_pairs'),
                    'multi_turn_blocks': entry.get('multi_turn_blocks'),
                    'correction_blocks': entry.get('correction_blocks'),
                    'updated_at': entry.get('updated_at'),
                }
            else:
                b['progress'] = None
        self._json({'ok': True, 'expert': expert, 'briefs': briefs})

    def _handle_generation_status(self, expert, include_log=False, log_limit=200):
        with _gen_lock:
            job = _gen_job
        payload = {
            'ok': True,
            'job': _generation_job_snapshot(job, include_log=include_log, log_limit=log_limit),
        }
        if expert:
            if not _validate_expert_name(expert):
                self._json({'error': 'invalid expert'}, 400)
                return
            edir = _expert_dir(expert)
            if not edir or not os.path.isdir(edir):
                self._json({'error': f'unknown expert: {expert}'}, 404)
                return
            payload['review_state'] = _generation_review_state(expert)
        self._json(payload)

    def _handle_generation_start(self, data):
        job, err = _start_generation_job(data)
        if err:
            code = 409 if 'already running' in err else 400
            self._json({'error': err}, code)
            return
        self._json({'ok': True, 'job': job})

    def _handle_generation_stop(self, data):
        job, err = _stop_generation_job()
        if err:
            code = 409 if 'no running' in err else 400
            self._json({'error': err}, code)
            return
        self._json({'ok': True, 'job': job})

    def _handle_generation_prep(self, data):
        expert = (data.get('expert') or '').strip()
        if not _validate_expert_name(expert):
            self._json({'error': 'invalid expert'}, 400)
            return
        edir = _expert_dir(expert)
        if not edir or not os.path.isdir(edir):
            self._json({'error': f'unknown expert: {expert}'}, 404)
            return
        dirty = os.path.join(edir, 'dirty-data.txt')
        if not os.path.exists(dirty):
            self._json({'error': 'dirty-data.txt not found'}, 404)
            return
        cmd = [PYTHON, PREP_SCRIPT, '--name', expert, '--input', dirty]
        try:
            r = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            self._json({'error': 'prep_data.py timed out'}, 504)
            return
        except Exception as e:
            self._json({'error': str(e)[:500]}, 500)
            return
        out = (r.stdout or '') + (('\n' + r.stderr) if r.stderr else '')
        self._json({
            'ok': r.returncode == 0,
            'rc': r.returncode,
            'output': out[-8000:],
            'review_state': _generation_review_state(expert),
        }, 200 if r.returncode == 0 else 500)

    def _handle_generation_merge(self, data):
        expert = (data.get('expert') or '').strip()
        if not _validate_expert_name(expert):
            self._json({'error': 'invalid expert'}, 400)
            return
        edir = _expert_dir(expert)
        if not edir or not os.path.isdir(edir):
            self._json({'error': f'unknown expert: {expert}'}, 404)
            return
        require_v2 = bool(data.get('require_v2', False))
        cmd = [PYTHON, MERGE_SCRIPT]
        if require_v2:
            cmd.append('--require-v2')
        cmd.append(expert)
        try:
            r = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            self._json({'error': 'merge_dirty_data.py timed out'}, 504)
            return
        except Exception as e:
            self._json({'error': str(e)[:500]}, 500)
            return
        out = (r.stdout or '') + (('\n' + r.stderr) if r.stderr else '')
        self._json({
            'ok': r.returncode == 0,
            'rc': r.returncode,
            'output': out[-8000:],
            'review_state': _generation_review_state(expert),
        }, 200 if r.returncode == 0 else 500)

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', len(data))
        for k, v in _cors_headers(self.headers.get('Origin')):
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass

# --- Main ---

if __name__ == '__main__':
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    except (AttributeError, ValueError):
        pass
    try:
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    except (AttributeError, ValueError):
        pass

    def _print_exc(exc_type, exc, tb):
        try:
            import traceback
            print("=== UNCAUGHT EXCEPTION ===", flush=True)
            traceback.print_exception(exc_type, exc, tb, file=sys.stdout)
            sys.stdout.flush()
        except Exception:
            pass
    sys.excepthook = _print_exc

    import faulthandler
    try:
        faulthandler.enable(all_threads=False)
    except Exception:
        pass

    sync_state()
    running = [n for n in training if is_process_alive(training[n]['pid'], n)]
    if running:
        print(f"Detected running training: {', '.join(running)}")

    monitor_thread.start()

    ThreadingHTTPServer.allow_reuse_address = True

    class DualStackServer(ThreadingHTTPServer):
        address_family = socket.AF_INET6
        def server_bind(self):
            try:
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            except (AttributeError, OSError):
                pass
            super().server_bind()

    import threading as _threading
    _servers = []
    def _run_server(srv):
        srv.serve_forever()

    try:
        _srv6 = DualStackServer(('::1', PORT), TrainingHandler)
        _t6 = _threading.Thread(target=_run_server, args=(_srv6,), daemon=True)
        _t6.start()
        _servers.append(_srv6)
        print(f"IPv6 server on [::1]:{PORT}", flush=True)
    except OSError as e:
        print(f"IPv6 server failed: {e}", flush=True)

    try:
        _srv4 = ThreadingHTTPServer(('127.0.0.1', PORT), TrainingHandler)
        _t4 = _threading.Thread(target=_run_server, args=(_srv4,), daemon=True)
        _t4.start()
        _servers.append(_srv4)
        print(f"IPv4 server on [IP_ADDRESS]:{PORT}", flush=True)
    except OSError as e:
        print(f"IPv4 server failed: {e}", flush=True)

    if not _servers:
        print(f"FATAL: could not bind port {PORT}", flush=True)
        sys.exit(1)
    print(f"Training Dashboard running at http://localhost:{PORT}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    except Exception as e:
        print(f"SERVER ERROR: {e}", flush=True)
        try:
            for _s in _servers: _s.server_close()
        except Exception:
            pass
