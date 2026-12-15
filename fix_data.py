"""
Stage legacy conversation pairs as review candidates (never writes train files).

1. Reads existing convos from training/make_conversations.py
2. Formats them as "User: Q\nJoe: A" blocks
3. Stages them into candidate intake (data/experts/<expert>/dirty-data.txt
   with --expert, or data/candidates/fix_data_candidates.txt by default) so
   they must pass through cleaning and agent review before merge.
"""

import argparse
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TRAIN_PATH = os.path.join(BASE_DIR, 'data', 'train.txt')
SCRIPT_PATH = os.path.join(BASE_DIR, 'training', 'make_conversations.py')
CONVOS_PATH = os.path.join(BASE_DIR, 'data', 'conversations.txt')
EXPERTS_DIR = os.path.join(BASE_DIR, 'data', 'experts')
DEFAULT_CANDIDATE_PATH = os.path.join(BASE_DIR, 'data', 'candidates', 'fix_data_candidates.txt')
NAME_RE = re.compile(r'^[a-z_][a-z0-9_]*$')


def extract_convos(script_path):
    """Extracts the convos list from make_conversations.py"""
    if not os.path.exists(script_path):
        print(f"Warning: {script_path} not found")
        return []

    with open(script_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Regex to find the convos list: convos = [ ... ]
    # This handles multi-line tuples and comments
    match = re.search(r'convos\s*=\s*\[(.*?)\]', content, re.DOTALL)

    if not match:
        print("Could not find 'convos = [...] ' in make_conversations.py")
        return []

    list_str = match.group(1)

    # Parse the list manually to handle comments and newlines
    # We look for ("...", "...") patterns
    pairs = re.findall(r'\(\s*"([^"]*)"\s*,\s*"([^"]*)"\s*\)', list_str)

    return pairs


def _is_protected_train_path(path):
    real = os.path.realpath(path)
    if real == os.path.realpath(TRAIN_PATH):
        return True
    base = os.path.basename(real)
    return base == 'train.txt' or base.endswith('_train.txt')


def candidate_path_for_expert(expert):
    if not isinstance(expert, str) or not NAME_RE.fullmatch(expert):
        raise ValueError(f"invalid expert name: {expert!r}")
    root = os.path.realpath(EXPERTS_DIR)
    path = os.path.realpath(os.path.join(root, expert, 'dirty-data.txt'))
    if not path.startswith(root + os.sep):
        raise ValueError(f"expert path escapes experts directory: {expert!r}")
    return path


def _append_candidate(path, content):
    if _is_protected_train_path(path):
        raise ValueError(f"refusing to write unreviewed candidates to train file: {path}")
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    needs_newline = False
    if os.path.exists(path) and os.path.getsize(path) > 0:
        with open(path, 'rb') as rf:
            rf.seek(-1, os.SEEK_END)
            needs_newline = rf.read(1) != b'\n'
    with open(path, 'a', encoding='utf-8') as f:
        if needs_newline:
            f.write('\n')
        f.write(content)


def format_and_append(pairs, train_path, convos_path, candidate_path=None):
    """Format pairs and stage them as candidates; never modifies train_path.

    `train_path` and `convos_path` are accepted for backwards compatibility but
    are not written. Candidates go to candidate_path (default: a safe staging
    file under data/candidates/) and still require review + merge_dirty_data.py.
    """
    if not pairs:
        print("❌ Error: No conversation pairs found.")
        return None

    new_content = ''.join(f"User: {q}\nJoe: {a}\n\n" for q, a in pairs)
    target = candidate_path or os.path.join(
        os.path.dirname(os.path.abspath(convos_path)),
        'fix_data_candidates.txt',
    )
    if _is_protected_train_path(target):
        raise ValueError(f"refusing to write unreviewed candidates to train file: {target}")
    _append_candidate(target, new_content)
    print(f"✅ Staged {len(pairs)} candidate pairs in {target} (review required before merge).")
    print(f"   {train_path} was not modified.")
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--expert', help='Expert whose dirty-data.txt receives staged candidates')
    args = ap.parse_args()

    print("🔍 Scanning make_conversations.py for conversation pairs...")
    pairs = extract_convos(SCRIPT_PATH)

    if not pairs:
        print("❌ Failed to extract pairs. Check the script content.")
        sys.exit(1)

    candidate_path = None
    if args.expert:
        try:
            candidate_path = candidate_path_for_expert(args.expert)
        except ValueError as exc:
            print(f"❌ Error: {exc}")
            sys.exit(1)

    print(f"📝 Found {len(pairs)} pairs. Staging candidates...")
    format_and_append(pairs, TRAIN_PATH, CONVOS_PATH, candidate_path=candidate_path)
    print("✅ Done! Candidates still require cleaning, review, and merge_dirty_data.py.")
