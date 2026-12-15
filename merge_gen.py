"""merge_gen.py — stage author chunks accepted by both reviewers.
Keeps whole blocks ACCEPTED by BOTH reviewers (block-indexed like
panel_merge_review.py/merge_mt.py), dedups on the block's first question against
train + within new set, appends to data/experts/{name}/dirty-data.txt.
Logs to data/_gen/prompts_mt/merge.log.
Usage: python3 merge_gen.py [expert ...]  (default: all)
"""
import hashlib
import os
import re
import sys
from difflib import SequenceMatcher

REPO = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.join(REPO, 'data', '_gen')
BASE = os.path.join(REPO, 'data', 'experts')
EXPERTS = ['tree', 'reptiles', 'fish', 'knowledge', 'greeting', 'emotion',
           'coding', 'python', 'cot', 'horse']
VERDICT_LINE = re.compile(r'^(\d+):(ACCEPT|REJECT)(?::.*)?$')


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


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_verdict(path):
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


def read_verdict(path):
    _digest, verdicts = _parse_verdict(path)
    return {idx for idx, verdict in verdicts.items() if verdict == 'ACCEPT'}


def sim(a, b):
    return SequenceMatcher(None, a, b).ratio()


def merge_for(name):
    edir = os.path.join(GEN, 'prompts_mt')
    if not os.path.isdir(edir):
        return 0
    train_path = os.path.join(BASE, name, f'{name}_train.txt')
    dirty_path = os.path.join(BASE, name, 'dirty-data.txt')
    train_qs = set()
    if os.path.exists(train_path):
        with open(train_path) as _tf:
            train_qs = set(norm(q) for q in (l[6:] for l in _tf if l.startswith('User: ')))
    review_dir = os.path.join(GEN, 'prompts_review_mt')

    # gather accepted whole blocks across all chunks (need BOTH verdict files)
    accepted = []   # (chunk, index, block)
    for f in sorted(os.listdir(edir)):
        if not f.endswith('.txt'):
            continue
        chunk = f[:-len('.txt')]
        if not (chunk == name or chunk.startswith(name + '_')):
            continue
        cand_path = os.path.join(edir, f)
        v1_path = os.path.join(review_dir, f'{chunk}_v1.txt')
        v2_path = os.path.join(review_dir, f'{chunk}_v2.txt')
        if not os.path.exists(v1_path) or not os.path.exists(v2_path):
            continue
        digest = file_sha256(cand_path)
        v1_digest, v1_verdicts = _parse_verdict(v1_path)
        v2_digest, v2_verdicts = _parse_verdict(v2_path)
        if v1_digest is not None and v1_digest != digest:
            continue
        if v2_digest is not None and v2_digest != digest:
            continue
        for i, block in enumerate(load_blocks(cand_path)):
            if (v1_verdicts.get(i) == 'ACCEPT'
                    and v2_verdicts.get(i) == 'ACCEPT'):
                accepted.append((chunk, i, block))

    kept = []
    removed_train = removed_self = 0
    seen = set()
    for chunk, i, block in accepted:
        nq = norm(first_q(block))
        if nq in train_qs or (kept and any(
                sim(nq, norm(first_q(b))) > 0.82 for _, _, b in kept)):
            removed_train += 1
            continue
        if nq in seen:
            removed_self += 1
            continue
        seen.add(nq)
        kept.append((chunk, i, block))

    # Stage candidate blocks; only merge_dirty_data.py may write train files.
    added = 0
    if kept:
        os.makedirs(os.path.dirname(dirty_path), exist_ok=True)
        text = ''.join('\n'.join(block) + '\n\n' for _, _, block in kept)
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

    with open(os.path.join(edir, 'merge.log'), 'a') as lf:
        lf.write(f"[{name}] dual-accepted={len(accepted)} dropped(train)={removed_train} "
                 f"dropped(intra)={removed_self} STAGED={added}\n")
    print(f"{name}: accepted={len(accepted)} -> staged={added} "
          f"(dup vs {removed_train}+{removed_self})")
    return added


def main():
    names = sys.argv[1:] or EXPERTS
    for name in names:
        merge_for(name)


if __name__ == '__main__':
    main()
