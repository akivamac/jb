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

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platform
    fcntl = None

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


def parse_blocks(text):
    """Split corpus text into blocks, ignoring leading comment lines only."""
    blocks, current = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if current:
                blocks.append(current)
                current = []
        elif line.startswith('#') and not current:
            # Comment/header lines outside a block are ignored. A '#' line
            # after a block has started is content (e.g. an answer continuation).
            continue
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def load_blocks(path):
    with open(path, encoding='utf-8') as f:
        return parse_blocks(f.read())


def _context_markers(block):
    return [
        (index, line.lower())
        for index, line in enumerate(block)
        if line.lower().startswith(('prev:', 'train:'))
    ]


def _valid_dialogue(lines, allow_start_joe=False, require_complete=True):
    if not lines:
        return False
    state = 'start'
    turns = 0
    for line in lines:
        if line.lower().startswith(('prev:', 'train:')):
            return False
        if line.startswith('User:'):
            if not line.startswith('User: ') or not line[6:].strip():
                return False
            if state not in ('start', 'continuation'):
                return False
            state = 'joe'
            turns += 1
        elif line.startswith('Joe:'):
            if not line.startswith('Joe: ') or not line[5:].strip():
                return False
            if state == 'start' and allow_start_joe:
                state = 'continuation'
                turns += 1
            elif state == 'joe':
                state = 'continuation'
                turns += 1
            else:
                return False
        elif state == 'continuation':
            continue
        else:
            return False
    if require_complete:
        return state == 'continuation' and turns >= 1
    return state in ('joe', 'continuation') and turns >= 1


def valid_block(block):
    if not block:
        return False
    markers = _context_markers(block)
    if markers:
        if any(line not in ('prev:', 'train:') for _, line in markers):
            return False
        if len(markers) != 2 or markers[0][1] != 'prev:' or markers[1][1] != 'train:':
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


def append_reviewed_blocks(train_path, blocks):
    """Append reviewed blocks with a guaranteed separator newline and lock."""
    text = ''.join('\n'.join(block) + '\n\n' for block in blocks)
    with open(train_path, 'a+b') as f:
        if fcntl is not None:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            prefix = b''
            if size:
                f.seek(size - 1)
                if f.read(1) != b'\n':
                    prefix = b'\n'
            f.seek(0, os.SEEK_END)
            f.write(prefix + text.encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())
        finally:
            if fcntl is not None:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass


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
        raw = f.read()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        blocks = parse_blocks(raw.decode('utf-8'))
    except UnicodeDecodeError as exc:
        print(f'{name}: dirty-data.txt is not valid UTF-8 ({exc}); refusing to merge')
        return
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
        append_reviewed_blocks(train_path, accepted)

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
