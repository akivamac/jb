"""
Joe Brain local server — Router + Expert selector.
Router auto-selects experts, user can override.
Greedy decoding with probability-averaged blending.

Usage:
  python3 server.py
"""

import json
import os
import sys
import threading
import numpy as np
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'training'))
from tokenizer import Tokenizer
from model import JoeBrain
from router import RouterNet

DATA = os.path.join(os.path.dirname(__file__), 'data')
CONFIG_PATH = os.path.join(DATA, 'experts.json')
ROUTER_PATH = os.path.join(DATA, 'router', 'router.npz')
PORT = 9090

print("Loading experts...")
try:
    tok = Tokenizer()
    tok.load(os.path.join(DATA, 'tokenizer.json'))

    with open(CONFIG_PATH) as f:
        cfg = json.load(f)

    experts = {}
    for entry in cfg.get('experts', []):
        if not entry.get('enabled', True):
            continue
        name = entry['name']
        model_path = os.path.join(DATA, entry['file'])
        if not os.path.exists(model_path):
            print(f"  WARNING: {name} not found at {model_path}, skipping")
            continue
        model = JoeBrain.load(model_path)
        experts[name] = model
        n_params = sum(v.size for v in model.p.values())
        print(f"  Loaded {name}: {n_params:,} params, {model.L} layers, dim {model.C}, seq {model.T}")

    if not experts:
        print("ERROR: No experts found!")
        sys.exit(1)
    print(f"Ready. {len(experts)} expert(s): {', '.join(experts.keys())}")

    # Load router
    router = None
    if os.path.exists(ROUTER_PATH):
        router = RouterNet.load(ROUTER_PATH)
        print(f"Router loaded: {router.count_params():,} params")
    else:
        print("WARNING: No router found, auto-routing disabled")
except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

_reload_lock = threading.Lock()

def _file_sig(path):
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None

def _model_sigs_from_config(cfg_data):
    sigs = {}
    for entry in cfg_data.get('experts', []):
        if not entry.get('enabled', True):
            continue
        name = entry['name']
        model_path = os.path.join(DATA, entry['file'])
        sigs[name] = (model_path, _file_sig(model_path))
    return sigs

_cfg_sig = _file_sig(CONFIG_PATH)
_model_sigs = _model_sigs_from_config(cfg)
_router_sig = _file_sig(ROUTER_PATH)

def _apply_experts_config(cfg_data):
    global experts, _cfg_sig, _model_sigs
    loaded = {}
    sigs = _model_sigs_from_config(cfg_data)
    for entry in cfg_data.get('experts', []):
        if not entry.get('enabled', True):
            continue
        name = entry['name']
        model_path = os.path.join(DATA, entry['file'])
        if sigs[name][1] is None:
            print(f"  WARNING: {name} not found at {model_path}, skipping", flush=True)
            continue
        try:
            model = JoeBrain.load(model_path)
        except Exception as e:
            print(f"  WARNING: failed to load {name}: {e}", flush=True)
            continue
        loaded[name] = model
        n_params = sum(v.size for v in model.p.values())
        print(f"  Reloaded {name}: {n_params:,} params, {model.L} layers, dim {model.C}, seq {model.T}", flush=True)
    if not loaded:
        print("WARNING: expert reload produced no models; keeping previous set", flush=True)
        return
    experts = loaded
    _model_sigs = sigs
    _cfg_sig = _file_sig(CONFIG_PATH)

def _reload_experts_if_needed():
    global experts, _cfg_sig, _model_sigs
    with _reload_lock:
        cfg_sig = _file_sig(CONFIG_PATH)
        changed = cfg_sig != _cfg_sig
        if not changed:
            for name, (path, sig) in _model_sigs.items():
                if _file_sig(path) != sig:
                    changed = True
                    break
        if not changed:
            return
        try:
            with open(CONFIG_PATH) as f:
                cfg_data = json.load(f)
        except Exception as e:
            print(f"WARNING: failed to reload experts config: {e}", flush=True)
            return
        _apply_experts_config(cfg_data)

def _reload_router_if_needed():
    global router, _router_sig
    with _reload_lock:
        sig = _file_sig(ROUTER_PATH)
        if sig == _router_sig:
            return
        if sig is None:
            if router is not None:
                print("WARNING: router file missing; auto-routing disabled", flush=True)
            router = None
        else:
            try:
                new_router = RouterNet.load(ROUTER_PATH)
            except Exception as e:
                print(f"WARNING: failed to reload router: {e}", flush=True)
                return
            router = new_router
            print(f"Router loaded: {router.count_params():,} params", flush=True)
        _router_sig = sig

def ensure_fresh():
    _reload_experts_if_needed()
    _reload_router_if_needed()

def get_seq_len():
    return min(m.T for m in experts.values())

def build_prompt(history, msg):
    seq_len = get_seq_len()
    new_turn = f"User: {msg}\nJoe:"
    new_ids = tok.encode(new_turn)
    budget = seq_len - len(new_ids) - 2

    lines = []
    for role, text in history:
        prefix = "User" if role == "user" else "Joe"
        lines.append(f"{prefix}: {text}")

    included = []
    used = 0
    for line in reversed(lines):
        cost = len(tok.encode(line + "\n"))
        if used + cost > budget:
            break
        included.append(line)
        used += cost

    included.reverse()
    history_text = "\n".join(included)
    if history_text:
        return history_text + "\n" + new_turn
    return new_turn

def generate_stream(model, prompt, max_new=150, temperature=1.0):
    ids = tok.encode(prompt)
    pending = ''
    STOPS = ['\nUser:', '\nJoe:']
    max_safe = max(len(s) for s in STOPS) * 4 + 20
    for _ in range(max_new):
        ctx = np.array(ids[-model.T:], dtype=np.int32)
        logits, _ = model.forward(ctx)
        logits = logits[-1] / temperature
        probs = softmax(logits)
        next_id = int(np.random.choice(len(probs), p=probs))
        ids.append(next_id)
        token = tok.id_to_token.get(next_id, '')
        if token:
            pending += token
            for stop in STOPS:
                if stop in pending:
                    cut = pending.index(stop)
                    if cut > 0:
                        yield pending[:cut]
                    else:
                        yield ''
                    return
            if len(pending) > max_safe:
                safe = pending[:-max_safe]
                pending = pending[-max_safe:]
                yield safe
    if pending:
        yield pending


def softmax(x, temp=1.0):
    x = x - np.max(x)
    e = np.exp(x / temp)
    return e / e.sum()


def generate_blended_stream(models_weights, prompt, max_new=150, temperature=1.0):
    """Generate using probability-averaged blending across multiple experts."""
    ids = tok.encode(prompt)
    pending = ''
    STOPS = ['\nUser:', '\nJoe:']
    max_safe = max(len(s) for s in STOPS) * 4 + 20
    mn = 0
    probs_list = []
    for m, w in models_weights:
        ctx = np.array(ids[-m.T:], dtype=np.int32)
        logits, _ = m.forward(ctx)
        probs = softmax(logits[-1], temp=temperature)
        probs_list.append((probs, w))
    mn = max(len(p) for p, _ in probs_list)
    avg_prob = np.zeros(mn)
    total_w = 0
    for _ in range(max_new):
        probs_list = []
        for m, w in models_weights:
            ctx = np.array(ids[-m.T:], dtype=np.int32)
            logits, _ = m.forward(ctx)
            probs = softmax(logits[-1], temp=temperature)
            probs_list.append((probs, w))
        avg_prob[:] = 0
        for probs, w in probs_list:
            avg_prob[:len(probs)] += probs[:len(probs)] * w
        next_id = int(np.argmax(avg_prob))
        ids.append(next_id)
        token = tok.id_to_token.get(next_id, '')
        if token:
            pending += token
            for stop in STOPS:
                if stop in pending:
                    cut = pending.index(stop)
                    if cut > 0:
                        yield pending[:cut]
                    else:
                        yield ''
                    return
            if len(pending) > max_safe:
                safe = pending[:-max_safe]
                pending = pending[-max_safe:]
                yield safe
    if pending:
        yield pending


EXPERT_NAMES = ['greeting', 'emotion', 'knowledge', 'coding', 'cot', 'python', 'horse', 'fish', 'reptiles', 'tree']

def route_message(msg):
    """Use router to predict which experts to use. Returns [(name, weight), ...]"""
    ids = tok.encode(msg.lower())
    if not ids:
        return [('cot', 1.0)]
    if len(ids) > 64:
        ids = ids[:64]
    probs = router.predict(ids)
    if not np.all(np.isfinite(probs)):
        probs = np.ones(len(probs)) / len(probs)
    top_idx = probs.argsort()[::-1]

    # Pick top-K: if top prob > 0.7, use 1; else blend top-2
    top_prob = probs[top_idx[0]]
    if top_prob > 0.7:
        k = 1
    elif probs[top_idx[1]] > 0.15:
        k = 2
    else:
        k = 1

    selected = []
    for i in top_idx[:k]:
        name = EXPERT_NAMES[i]
        if name in experts:
            selected.append((name, float(probs[i])))
    if not selected:
        selected = [('cot', 1.0)]

    # Normalize weights with power-law: dominant expert leads
    total_w = sum(w ** 2 for _, w in selected)
    selected = [(n, (w ** 2) / total_w) for n, w in selected]
    return selected

class Handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        ensure_fresh()
        parsed = urlparse(self.path)

        if parsed.path == '/ping':
            self._json({'ok': True})
            return

        if parsed.path == '/experts':
            info = []
            for name, model in experts.items():
                info.append({
                    'name': name,
                    'params': sum(v.size for v in model.p.values()),
                    'layers': model.L,
                    'dim': model.C,
                })
            self._json({'experts': info})
            return

        if parsed.path == '/router':
            if router is None:
                self._json({'error': 'router not loaded'}, 503)
                return
            qs = parse_qs(parsed.query)
            msg = qs.get('msg', [''])[0].strip()
            if not msg:
                self._json({'error': 'no message'}, 400)
                return
            ids = tok.encode(msg.lower())
            if len(ids) > 64:
                ids = ids[:64]
            probs = router.predict(ids)
            result = {EXPERT_NAMES[i]: float(probs[i]) for i in range(len(EXPERT_NAMES))}
            self._json({'probs': result})
            return

        if parsed.path == '/chat':
            qs = parse_qs(parsed.query)
            msg = qs.get('msg', [''])[0].strip()
            expert_name = qs.get('expert', [''])[0].strip()
            if not msg:
                self._json({'error': 'no message'}, 400)
                return

            try:
                history = json.loads(qs.get('history', ['[]'])[0])
            except (json.JSONDecodeError, TypeError):
                history = []

            if expert_name and expert_name in experts:
                model = experts[expert_name]
                prompt = build_prompt(history, msg)
                reply = ''.join(generate_stream(model, prompt))
                self._json({'reply': reply, 'routed_to': [expert_name]})
            elif router is not None:
                selected = route_message(msg)
                prompt = build_prompt(history, msg)
                if len(selected) == 1:
                    model = experts[selected[0][0]]
                    reply = ''.join(generate_stream(model, prompt))
                else:
                    models_weights = [(experts[n], w) for n, w in selected]
                    reply = ''.join(generate_blended_stream(models_weights, prompt))
                self._json({'reply': reply, 'routed_to': [n for n, _ in selected]})
            else:
                self._json({'error': f'unknown expert: {expert_name}'}, 400)
            return

        path = parsed.path.lstrip('/')
        if path == '':
            path = 'index.html'
        if any(part.startswith('.') for part in path.split('/') if part):
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b'Forbidden')
            return

        root = os.path.realpath(os.path.dirname(__file__))
        filepath = os.path.realpath(os.path.join(root, path))
        allowed_files = {os.path.realpath(os.path.join(root, f))
                         for f in ('index.html', 'favicon.svg')}
        allowed = filepath in allowed_files
        if not allowed:
            for dirname in ('js',):
                dreal = os.path.realpath(os.path.join(root, dirname))
                if filepath.startswith(dreal + os.sep):
                    allowed = True
                    break
        if not allowed:
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b'Forbidden')
            return
        if not os.path.exists(filepath) or not os.path.isfile(filepath):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not found')
            return

        ext = os.path.splitext(filepath)[1]
        types = {
            '.html': 'text/html',
            '.js': 'application/javascript',
            '.css': 'text/css',
            '.json': 'application/json',
            '.svg': 'image/svg+xml',
        }
        ctype = types.get(ext, 'application/octet-stream')

        with open(filepath, 'rb') as f:
            data = f.read()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', len(data))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        ensure_fresh()
        parsed = urlparse(self.path)
        if parsed.path == '/chat':
            try:
                length = int(self.headers.get('Content-Length', 0))
            except (TypeError, ValueError):
                self._json({'error': 'invalid Content-Length'}, 400)
                return
            if length > 10 * 1024 * 1024:
                self.send_error(413)
                return
            body = self.rfile.read(length) if length > 0 else b''
            try:
                data = json.loads(body)
            except Exception:
                self._json({'error': 'invalid json'}, 400)
                return
            msg = (data.get('msg') or '').strip()
            expert_name = (data.get('expert') or '').strip()
            if not msg:
                self._json({'error': 'no message'}, 400)
                return

            history = data.get('history', [])
            max_new = int(data.get('max_new', 120))
            prompt = build_prompt(history, msg)

            temperature = float(data.get('temperature', 1.0))
            # Route: if expert specified, use it; otherwise router auto-selects
            if expert_name and expert_name in experts:
                selected = [(expert_name, 1.0)]
                model = experts[expert_name]
                gen_func = lambda p, mn: generate_stream(model, p, mn, temperature)
            elif router is not None:
                selected = route_message(msg)
                if len(selected) == 1:
                    model = experts[selected[0][0]]
                    gen_func = lambda p, mn: generate_stream(model, p, mn, temperature)
                else:
                    models_weights = [(experts[n], w) for n, w in selected]
                    gen_func = lambda p, mn: generate_blended_stream(models_weights, p, mn, temperature)
            else:
                selected = [('cot', 1.0)]
                model = experts['cot']
                gen_func = lambda p, mn: generate_stream(model, p, mn, temperature)

            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()

            routed_to = [n for n, _ in selected]
            reply = ''
            try:
                status_data = json.dumps({
                    'status': 'generating',
                    'routed_to': routed_to,
                })
                self.wfile.write(f'data: {status_data}\n\n'.encode())
                self.wfile.flush()

                for ch in gen_func(prompt, max_new):
                    reply += ch
                    msg_data = json.dumps({'char': ch})
                    self.wfile.write(f'data: {msg_data}\n\n'.encode())
                    self.wfile.flush()

                done_data = json.dumps({'done': True, 'reply': reply, 'routed_to': routed_to})
                self.wfile.write(f'data: {done_data}\n\n'.encode())
                self.wfile.flush()
            except Exception as e:
                self.wfile.write(f'data: {json.dumps({"error": str(e)})}\n\n'.encode())
                self.wfile.flush()
                return
            return
        self._json({'error': 'not found'}, 404)

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', len(data))
        self.end_headers()
        self.wfile.write(data)

if __name__ == '__main__':
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print(f"Joe Brain running at http://localhost:{PORT}")
    print("Open that URL in your browser. Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
