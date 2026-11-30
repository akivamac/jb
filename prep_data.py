"""prep_data.py — deduplicate and format candidate data before review.
Reads a raw file, dedupes internally, checks format, dedupes against train.txt.
Output: data/experts/{name}/dirty-data.txt (ready for review only).
Usage: python3 prep_data.py --name emotion --input raw_emotion.txt
"""
import hashlib, os, re, sys, argparse
from difflib import SequenceMatcher

REPO = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(REPO, 'data', 'experts')

def norm(s):
    s = s.lower()
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()

def parse_pairs(path):
    """Parse a file into (question, answer) pairs. Supports multi-line answers.
    Skips lines that don't follow User:/Joe: format."""
    with open(path) as f:
        lines = f.read().splitlines()
    pairs, skipped_format = [], 0
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line or line.startswith('#'):
            i += 1
            continue
        if not line.startswith('User: '):
            skipped_format += 1
            i += 1
            continue

        question = line[6:].strip()
        i += 1
        while i < len(lines) and (not lines[i].strip() or lines[i].strip().startswith('#')):
            i += 1
        if i >= len(lines) or not lines[i].strip().startswith('Joe: '):
            skipped_format += 1
            continue

        answer_lines = [lines[i].strip()[5:]]
        i += 1
        malformed = False
        while i < len(lines):
            continuation = lines[i].strip()
            if not continuation or continuation.startswith('#') or continuation.startswith('User: '):
                break
            if continuation.startswith('Joe: '):
                malformed = True
            else:
                answer_lines.append(continuation)
            i += 1
        answer = '\n'.join(answer_lines).strip()
        if question and answer and not malformed:
            pairs.append((question, answer))
        else:
            skipped_format += 1
        if malformed:
            while i < len(lines) and not lines[i].strip().startswith('User: '):
                i += 1
    return pairs, skipped_format

STOPWORDS = {'what', 'is', 'a', 'an', 'the', 'do', 'does', 'can', 'how', 'why', 'when',
             'where', 'who', 'which', 'this', 'that', 'these', 'those', 'it', 'they',
             'we', 'you', 'i', 'define', 'tell', 'explain', 'describe', 'make', 'got',
             'get', 'may', 'might', 'will', 'shall', 'could', 'would', 'should'}

def content_words(s):
    s = s.lower()
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return set(w for w in s.split() if w not in STOPWORDS and len(w) > 1)

def dedupe_pairs(pairs):
    """Remove duplicates within the set. Returns deduped list and count of removed."""
    kept = []
    removed = 0
    seen_content = []
    for q, a in pairs:
        cw = content_words(q)
        if not cw:
            removed += 1
            continue
        is_dup = False
        for sc in seen_content:
            if cw and sc:
                overlap = len(cw & sc) / max(len(cw), len(sc))
                if overlap > 0.70:
                    is_dup = True
                    break
        if is_dup:
            removed += 1
            continue
        seen_content.append(cw)
        kept.append((q, a))
    return kept, removed

def sim(a, b):
    return SequenceMatcher(None, a, b).ratio()

def load_train_pairs(train_path):
    pairs, _ = parse_pairs(train_path)
    return pairs, set(norm(q) for q, _ in pairs)

def prep(name, input_path):
    train_path = os.path.join(BASE, name, f'{name}_train.txt')
    dirty_path = os.path.join(BASE, name, 'dirty-data.txt')

    if not os.path.exists(train_path):
        print(f'ERROR: {train_path} not found')
        return

    # Parse raw input
    raw_pairs, skipped_format = parse_pairs(input_path)
    print(f'Raw pairs parsed: {len(raw_pairs)} (skipped format: {skipped_format})')

    # Internal dedupe
    deduped, intra_removed = dedupe_pairs(raw_pairs)
    print(f'After internal dedupe: {len(deduped)} (removed {intra_removed} duplicates)')

    # Load train.txt for dedupe
    train_pairs, train_norm = load_train_pairs(train_path)
    print(f'Train.txt has {len(train_pairs)} pairs')

    # Dedupe against train.txt
    kept = []
    removed_train = 0
    removed_intra = 0
    seen = set()
    for q, a in deduped:
        nq = norm(q)
        if nq in train_norm:
            removed_train += 1
            continue
        if kept and any(sim(nq, norm(q2)) > 0.82 for q2, _ in kept):
            removed_train += 1
            continue
        if nq in seen:
            removed_intra += 1
            continue
        seen.add(nq)
        kept.append((q, a))

    # Write dirty-data.txt. It must pass review before anything is merged
    # into the expert's *_train.txt file.
    with open(dirty_path, 'w') as f:
        f.write(f'# dirty training data for the {name} expert\n')
        f.write(f'# Generated from {os.path.basename(input_path)} via prep_data.py\n')
        f.write(f'# {len(kept)} pairs after dedupe\n')
        f.write('# Format: "User: <question>" / "Joe: <answer>" pairs.\n')
        for q, a in kept:
            f.write(f'User: {q}\n')
            a_lines = a.split('\n')
            f.write(f'Joe: {a_lines[0]}\n')
            for line in a_lines[1:]:
                f.write(f'{line}\n')
            f.write('\n')

    # Stats
    print(f'\n=== {name} ===')
    print(f'Raw input:           {len(raw_pairs)} pairs')
    print(f'Format skipped:      {skipped_format}')
    print(f'Internal dedupe:     -{intra_removed}')
    print(f'Train dedupe:        -{removed_train}')
    print(f'Intra new dedupe:    -{removed_intra}')
    print(f'Output:              {len(kept)} pairs → {dirty_path}')
    with open(dirty_path, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    print(f'SHA256:              {digest}')
    print('Review every block, then record dirty-data.review.txt with this SHA256.')
    print(f'After review:        python3 merge_dirty_data.py {name}')
    print(f'If a second review was requested, run: python3 merge_dirty_data.py --require-v2 {name}')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Prepare raw data for expert review')
    parser.add_argument('--name', required=True, help='Expert name (emotion, knowledge, etc.)')
    parser.add_argument('--input', required=True, help='Path to raw data file')
    args = parser.parse_args()
    prep(args.name, args.input)
