#!/usr/bin/env python3
"""
panel_merge_review.py — review & stage multi-turn candidate blocks.

Ports the exact dedup/merge logic from merge_mt.py (blocks split on blank
lines; a block is ACCEPTED only when its index is accepted in BOTH v1 and v2;
dedup on the block's first question against the expert's existing train.txt
plus within the new set using SequenceMatcher ratio > 0.82). Do not reinvent:
this file mirrors merge_mt.py line-for-line where behavior overlaps.

Paths:
  chunks:    data/_gen/prompts_mt/{chunk}.txt
  verdicts:  data/_gen/prompts_review_mt/{chunk}_v1.txt / {chunk}_v2.txt
  output:    data/experts/{expert}/dirty-data.txt (appended)

Actions (mutually exclusive):
  --list                      list reviewable chunks + v1/v2 verdict status
  --show CHUNK                show per-index blocks + current v1/v2 verdicts
  --verdict CHUNK INDEX V     record VERDICT (ACCEPT|REJECT) for a block index
  --merge EXPERT              stage dual-accepted blocks into dirty-data.txt

Flags:
  --reviewer {v1,v2}   verdict file to write via --verdict (default v1)
  --json               machine-readable output (default human text)

Usage:
  python3 training/panel_merge_review.py --list
  python3 training/panel_merge_review.py --show reptiles_mt_07
  python3 training/panel_merge_review.py --verdict reptiles_mt_07 12 ACCEPT
  python3 training/panel_merge_review.py --verdict reptiles_mt_07 12 ACCEPT --reviewer v2
  python3 training/panel_merge_review.py --merge reptiles --json
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from difflib import SequenceMatcher

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(REPO, 'data', '_gen')
BASE = os.path.join(REPO, 'data', 'experts')
CHUNK_DIR = os.path.join(GEN, 'prompts_mt')
REVIEW_DIR = os.path.join(GEN, 'prompts_review_mt')
EXPERTS = ['tree', 'reptiles', 'fish', 'knowledge', 'greeting', 'emotion',
           'coding', 'python', 'cot', 'horse']
NAME_RE = re.compile(r'^[a-z_][a-z0-9_]*$')
VERDICT_LINE = re.compile(r'^(\d+):(ACCEPT|REJECT)(?::.*)?$')


# --- ported from merge_mt.py (verbatim where behavior matters) ---------------

def norm(s):
    s = s.lower()
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def load_blocks(path):
    """Return list of blocks (each a list of stripped lines), split by blank lines."""
    blocks = []
    if not os.path.exists(path):
        return blocks
    cur = []
    with open(path) as f:
        for line in f:
            line = line.rstrip()
            if not line.strip():
                if cur:
                    blocks.append(cur)
                    cur = []
            else:
                cur.append(line.strip())
    if cur:
        blocks.append(cur)
    return blocks


def first_q(block):
    for line in block:
        if line.startswith('User: '):
            return line[6:]
    return ''


def validate_name(value, kind='name'):
    if not isinstance(value, str) or not NAME_RE.fullmatch(value):
        raise ValueError(f'invalid {kind} name: {value!r}')
    return value


def _safe_path(base, *parts):
    root = os.path.realpath(base)
    full = os.path.realpath(os.path.join(root, *parts))
    if full == root or not full.startswith(root + os.sep):
        raise ValueError(f'path escapes {base}: {parts!r}')
    return full


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_verdict_file(path):
    """Return (chunk_sha256_or_None, {index: verdict}); REJECT overrides ACCEPT."""
    digest = None
    verdicts = {}
    if not os.path.exists(path):
        return digest, verdicts
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line.startswith('SHA256:'):
                digest = line.partition(':')[2].strip().lower() or None
                continue
            m = VERDICT_LINE.match(line)
            if not m:
                continue
            idx = int(m.group(1))
            kind = m.group(2)
            if kind == 'REJECT':
                verdicts[idx] = 'REJECT'
            elif verdicts.get(idx) != 'REJECT':
                verdicts[idx] = 'ACCEPT'
    return digest, verdicts


def read_verdict(path, expected_digest=None):
    """Return (accepted_indices, reject_count) using anchored latest/reject parsing.

    When expected_digest is supplied, a missing or mismatched SHA256 binding
    rejects the verdict file (returns no accepts).
    """
    if not os.path.exists(path):
        return set(), 0
    digest, verdicts = _parse_verdict_file(path)
    if expected_digest is not None and digest != expected_digest:
        return set(), 0
    accepts = {idx for idx, verdict in verdicts.items() if verdict == 'ACCEPT'}
    reject_count = sum(1 for verdict in verdicts.values() if verdict == 'REJECT')
    return accepts, reject_count


def sim(a, b):
    return SequenceMatcher(None, a, b).ratio()


# --- panel helpers ------------------------------------------------------------

def index_verdicts(path, expected_digest=None):
    """Return {index: 'ACCEPT'|'REJECT'} for a verdict file."""
    if not os.path.exists(path):
        return {}
    digest, verdicts = _parse_verdict_file(path)
    if expected_digest is not None and digest != expected_digest:
        return {}
    return verdicts


def chunk_path(chunk):
    validate_name(chunk, 'chunk')
    return _safe_path(CHUNK_DIR, f'{chunk}.txt')


def verdict_path(chunk, reviewer):
    validate_name(chunk, 'chunk')
    if reviewer not in ('v1', 'v2'):
        raise ValueError(f'invalid reviewer: {reviewer!r}')
    return _safe_path(REVIEW_DIR, f'{chunk}_{reviewer}.txt')


def list_chunks():
    """[{chunk, blocks, v1_exists, v2_exists, v1_accept, v1_reject, v2_accept, v2_reject}]"""
    out = []
    if not os.path.isdir(CHUNK_DIR):
        return out
    for f in sorted(os.listdir(CHUNK_DIR)):
        if not f.endswith('.txt'):
            continue
        chunk = f[:-len('.txt')]
        if not NAME_RE.fullmatch(chunk):
            continue
        cp = chunk_path(chunk)
        if not os.path.isfile(cp):
            continue
        v1p, v2p = verdict_path(chunk, 'v1'), verdict_path(chunk, 'v2')
        a1, r1 = read_verdict(v1p)
        a2, r2 = read_verdict(v2p)
        out.append({
            'chunk': chunk,
            'blocks': len(load_blocks(cp)),
            'v1_exists': os.path.exists(v1p),
            'v2_exists': os.path.exists(v2p),
            'v1_accept': len(a1), 'v1_reject': r1,
            'v2_accept': len(a2), 'v2_reject': r2,
        })
    return out


def show_chunk(chunk):
    """[{index, first_question, turns, lines, v1, v2}]"""
    cp = chunk_path(chunk)
    blocks = load_blocks(cp)
    iv1 = index_verdicts(verdict_path(chunk, 'v1'))
    iv2 = index_verdicts(verdict_path(chunk, 'v2'))
    out = []
    for i, b in enumerate(blocks):
        out.append({
            'index': i,
            'first_question': first_q(b),
            'turns': sum(1 for ln in b if ln.startswith('User: ')),
            'lines': len(b),
            'v1': iv1.get(i, 'CLEAR'),
            'v2': iv2.get(i, 'CLEAR'),
        })
    return out


def record_verdict(chunk, index, verdict, reviewer):
    """Append (or overwrite) `index:VERDICT` in the chosen reviewer file."""
    if verdict not in ('ACCEPT', 'REJECT'):
        return None
    try:
        cp = chunk_path(chunk)
        vp = verdict_path(chunk, reviewer)
    except ValueError:
        return None
    blocks = load_blocks(cp)
    if index < 0 or index >= len(blocks):
        return None
    digest = file_sha256(cp)
    kept = []
    if os.path.exists(vp):
        old_digest, _old_verdicts = _parse_verdict_file(vp)
        if old_digest == digest:
            with open(vp) as f:
                for line in f:
                    m = VERDICT_LINE.match(line.strip())
                    if m and int(m.group(1)) != index:
                        kept.append(line if line.endswith('\n') else line + '\n')
    kept.append(f'{index}:{verdict}\n')
    os.makedirs(os.path.dirname(vp), exist_ok=True)
    content = f'SHA256: {digest}\n' + ''.join(kept)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(vp), prefix='.verdict-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(content)
        os.replace(tmp, vp)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {'chunk': chunk, 'index': index, 'verdict': verdict,
            'reviewer': reviewer, 'file': vp}


def merge_expert(name):
    """Port of merge_mt.py's merge loop for one expert."""
    try:
        validate_name(name, 'expert')
    except ValueError:
        return {'expert': name, 'error': f'invalid expert name: {name!r}'}
    if not os.path.isdir(CHUNK_DIR):
        return {'expert': name, 'error': f'no chunk dir {CHUNK_DIR}'}
    train_path = _safe_path(BASE, name, f'{name}_train.txt')
    if not os.path.exists(train_path):
        return {'expert': name, 'error': f'no train file {train_path}'}
    dirty_path = _safe_path(BASE, name, 'dirty-data.txt')
    with open(train_path) as _tf:
        train_qs = set(norm(q) for q in (l[6:] for l in _tf if l.startswith('User: ')))

    missing_chunks = []
    stale_chunks = []
    accepted = []
    for f in sorted(os.listdir(CHUNK_DIR)):
        if not f.endswith('.txt'):
            continue
        chunk = f[:-len('.txt')]
        if not NAME_RE.fullmatch(chunk):
            continue
        if not (chunk == name or chunk.startswith(name + '_')):
            continue
        cp = chunk_path(chunk)
        v1p = verdict_path(chunk, 'v1')
        v2p = verdict_path(chunk, 'v2')
        if not os.path.exists(v1p) or not os.path.exists(v2p):
            missing_chunks.append(chunk)
            continue
        digest = file_sha256(cp)
        v1_digest, v1_verdicts = _parse_verdict_file(v1p)
        v2_digest, v2_verdicts = _parse_verdict_file(v2p)
        if v1_digest != digest or v2_digest != digest:
            stale_chunks.append(chunk)
            continue
        blocks = load_blocks(cp)
        for i, block in enumerate(blocks):
            if v1_verdicts.get(i) == 'ACCEPT' and v2_verdicts.get(i) == 'ACCEPT':
                accepted.append((chunk, i, block))

    kept, removed_train, removed_self = [], 0, 0
    seen = set()
    for chunk, i, block in accepted:
        nq = norm(first_q(block))
        if nq in train_qs or (kept and any(sim(nq, norm(first_q(b))) > 0.82 for _, _, b in kept)):
            removed_train += 1
            continue
        if nq in seen:
            removed_self += 1
            continue
        seen.add(nq)
        kept.append((chunk, i, block))

    added = 0
    if kept:
        text = ''.join('\n'.join(block) + '\n\n' for _, _, block in kept)
        os.makedirs(os.path.dirname(dirty_path), exist_ok=True)
        needs_newline = False
        if os.path.exists(dirty_path) and os.path.getsize(dirty_path) > 0:
            with open(dirty_path, 'rb') as rf:
                rf.seek(-1, os.SEEK_END)
                needs_newline = rf.read(1) != b'\n'
        with open(dirty_path, 'a') as tf:
            if needs_newline:
                tf.write('\n')
            tf.write(text)
        added = len(kept)

    return {
        'expert': name,
        'dual_accepted': len(accepted),
        'staged': added,
        'removed_train': removed_train,
        'removed_self': removed_self,
        'missing_chunks': missing_chunks,
        'stale_chunks': stale_chunks,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--list', action='store_true', help='List reviewable chunks')
    ap.add_argument('--show', metavar='CHUNK', help='Show chunk blocks + verdict status')
    ap.add_argument('--verdict', metavar=('CHUNK', 'INDEX', 'VERDICT'), nargs=3,
                    help='Record a verdict: CHUNK INDEX ACCEPT|REJECT')
    ap.add_argument('--merge', metavar='EXPERT', help='Stage accepted blocks into expert dirty-data.txt')
    ap.add_argument('--reviewer', choices=['v1', 'v2'], default='v1',
                    help='Reviewer file to write for --verdict (default v1)')
    ap.add_argument('--json', action='store_true', help='Machine-readable JSON output')
    args = ap.parse_args()

    selected = sum(1 for x in (args.list, args.show, args.verdict, args.merge) if x)
    if selected != 1:
        ap.error('exactly one of --list / --show / --verdict / --merge required')

    if args.list:
        data = list_chunks()
        if args.json:
            json.dump(data, sys.stdout)
            sys.stdout.write('\n')
        else:
            for c in data:
                status = 'v1' if c['v1_exists'] else '  '
                status += '/'
                status += 'v2' if c['v2_exists'] else '  '
                print(f"{c['chunk']:<40} blocks={c['blocks']:<4} [{status}] "
                      f"v1 {c['v1_accept']}+{c['v1_reject']}- v2 {c['v2_accept']}+{c['v2_reject']}-")
        return

    if args.show:
        try:
            data = show_chunk(args.show)
        except ValueError as exc:
            if args.json:
                json.dump({'error': str(exc)}, sys.stdout)
                sys.stdout.write('\n')
            else:
                print(f"ERROR: {exc}")
            sys.exit(1)
        if args.json:
            json.dump(data, sys.stdout)
            sys.stdout.write('\n')
        else:
            for b in data:
                print(f"{b['index']:>3}  {b['v1']:<6} {b['v2']:<6} turns={b['turns']:<2} lines={b['lines']:<3} {b['first_question'][:70]}")
        return

    if args.verdict:
        chunk, idx_s, verdict = args.verdict
        try:
            index = int(idx_s)
        except ValueError:
            print(f"index must be an integer: {idx_s!r}")
            sys.exit(1)
        res = record_verdict(chunk, index, verdict, args.reviewer)
        if res is None:
            if args.json:
                json.dump({'error': 'cannot record verdict (check chunk file & index range)'}, sys.stdout)
                sys.stdout.write('\n')
            else:
                print(f"cannot record verdict (check chunk file & index range, chunk={chunk!r})")
            sys.exit(0)
        if args.json:
            json.dump(res, sys.stdout)
            sys.stdout.write('\n')
        else:
            print(f"{chunk}[{index}] {verdict} written to {res['file']}")
        return

    if args.merge:
        res = merge_expert(args.merge)
        if args.json:
            json.dump(res, sys.stdout)
            sys.stdout.write('\n')
        else:
            if 'error' in res:
                print(f"ERROR: {res['error']}")
                sys.exit(1)
            print(f"expert {res['expert']}: dual_accepted={res['dual_accepted']} -> "
                  f"staged={res['staged']} (dropped {res['removed_train']} train / "
                  f"{res['removed_self']} self)")
            if res['missing_chunks']:
                print(f"missing reviews: {res['missing_chunks']}")
            stale = res.get('stale_chunks') or []
            if stale:
                print(f"stale/mismatched reviews: {stale}")
        return


if __name__ == '__main__':
    main()