"""Merge explicitly reviewed dirty data into expert training files.

Each expert needs dirty-data.review.txt with a reviewer name, the SHA-256 of
dirty-data.txt, and a verdict for every block. An optional _v2 review requires
both reviewers to accept a block.
Usage: python3 merge_dirty_data.py [expert ...]  (default: all)
"""
import argparse
import hashlib
import os
import re
from difflib import SequenceMatcher

REPO = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(REPO, 'data', 'experts')
EXPERTS = ['tree', 'reptiles', 'fish', 'knowledge', 'greeting', 'emotion',
           'coding', 'python', 'cot', 'horse']


def norm(text):
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()

def sim(left, right):
    return SequenceMatcher(None, left, right).ratio()


def load_blocks(path):
    blocks, current = [], []
    with open(path) as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#'):
                if current:
                    blocks.append(current)
                    current = []
            else:
                current.append(line)
    if current:
        blocks.append(current)
    return blocks


def valid_block(block):
    if not block:
        return False
    state = 'user'
    for line in block:
        if line.startswith('User: '):
            if state not in ('user', 'continuation') or not line[6:].strip():
                return False
            state = 'joe'
        elif line.startswith('Joe: '):
            if state != 'joe' or not line[5:].strip():
                return False
            state = 'continuation'
        elif state != 'continuation':
            return False
    return state == 'continuation'


def read_review(path, digest, block_count):
    reviewer = None
    source_digest = None
    verdicts = {}
    with open(path) as f:
        for raw in f:
            line = raw.strip()
            if line.startswith('Reviewer:'):
                reviewer = line.partition(':')[2].strip()
            elif line.startswith('SHA256:'):
                source_digest = line.partition(':')[2].strip().lower()
            else:
                match = re.fullmatch(r'(\d+):(ACCEPT|REJECT)(?::.*)?', line)
                if match:
                    index = int(match.group(1))
                    if index in verdicts:
                        raise ValueError(f'{path}: duplicate verdict for block {index}')
                    verdicts[index] = match.group(2)
    if not reviewer:
        raise ValueError(f'{path}: missing Reviewer: <name>')
    if source_digest != digest:
        raise ValueError(f'{path}: SHA256 does not match dirty-data.txt; review is stale')
    if set(verdicts) != set(range(block_count)):
        raise ValueError(f'{path}: need exactly one verdict per block (0-{block_count - 1})')
    return reviewer, verdicts


def merge(name, require_v2=False):
    expert_dir = os.path.join(BASE, name)
    dirty_path = os.path.join(expert_dir, 'dirty-data.txt')
    train_path = os.path.join(expert_dir, f'{name}_train.txt')
    review_path = os.path.join(expert_dir, 'dirty-data.review.txt')
    review_v2_path = os.path.join(expert_dir, 'dirty-data.review_v2.txt')

    if not os.path.isfile(dirty_path):
        print(f'{name}: no dirty-data.txt, skip')
        return
    if not os.path.isfile(train_path):
        print(f'{name}: no {name}_train.txt, refusing to merge')
        return
    if not os.path.isfile(review_path):
        print(f'{name}: missing dirty-data.review.txt; refusing to merge')
        return
    if require_v2 and not os.path.isfile(review_v2_path):
        print(f'{name}: second review required but dirty-data.review_v2.txt is missing')
        return

    with open(dirty_path, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    blocks = load_blocks(dirty_path)
    invalid = [i for i, block in enumerate(blocks) if not valid_block(block)]
    if invalid:
        print(f'{name}: invalid formatting at block indices {invalid[:10]}; refusing to merge')
        return

    try:
        reviewer, verdicts = read_review(review_path, digest, len(blocks))
        if os.path.isfile(review_v2_path):
            second_reviewer, second = read_review(review_v2_path, digest, len(blocks))
            if second_reviewer == reviewer:
                raise ValueError(f'{review_v2_path}: second review must be independent')
            verdicts = {
                index: 'ACCEPT' if verdicts[index] == second[index] == 'ACCEPT' else 'REJECT'
                for index in verdicts
            }
    except ValueError as exc:
        print(f'{name}: {exc}; refusing to merge')
        return

    with open(train_path) as f:
        train_qs = {norm(line[6:]) for line in f if line.startswith('User: ')}
    accepted = []
    seen = []
    skipped_train = skipped_intra = 0
    for index, block in enumerate(blocks):
        if verdicts[index] != 'ACCEPT':
            continue
        question = next(line[6:] for line in block if line.startswith('User: '))
        normalized = norm(question)
        if normalized in train_qs:
            skipped_train += 1
        elif any(sim(normalized, previous) > 0.82 for previous in seen):
            skipped_intra += 1
        else:
            seen.append(normalized)
            accepted.append(block)

    if accepted:
        needs_newline = False
        if os.path.exists(train_path) and os.path.getsize(train_path) > 0:
            with open(train_path, 'rb') as rf:
                rf.seek(-1, os.SEEK_END)
                needs_newline = rf.read(1) != b'\n'
        with open(train_path, 'a') as f:
            if needs_newline:
                f.write('\n')
            for block in accepted:
                f.write('\n'.join(block) + '\n\n')

    log_path = os.path.join(expert_dir, 'merge_dirty_data.log')
    with open(log_path, 'a') as f:
        f.write(f'accepted={len(accepted)} skipped_train={skipped_train} '
                f'skipped_intra={skipped_intra} sha256={digest}\n')
    print(f'{name}: merged={len(accepted)} (skipped train={skipped_train}, intra={skipped_intra})')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-v2', action='store_true',
                        help='require an independent second review')
    parser.add_argument('experts', nargs='*', help='expert names (default: all)')
    args = parser.parse_args()
    for expert in args.experts or EXPERTS:
        merge(expert, require_v2=args.require_v2)
