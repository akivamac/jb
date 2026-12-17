"""
Train the RouterNet classifier — v5.

The default dataset is raw-first: real lowercased ``User:`` messages from each
expert's training file are split (and cross-class exact duplicates resolved)
before any augmentation. Each class targets TARGET_PER_CLASS unique examples,
mostly raw messages plus a small share of clean, class-specific keyword
augmentation (AUGMENT_TARGET_SHARE). Generic cross-class augmentation
templates are no longer used; generated strings that collide with another
class's raw or augmented strings are dropped.

Recency priority is opt-in: pass --recent-blocks N to prioritize raw messages
from the last N lines of each file. Mixed-intent rows combine greeting prefixes
with real raw User: messages from each non-greeting expert and use soft labels
(0.5 greeting + 0.5 other expert) so prompts like "hi, what is something?" can
route to both experts. Control their count per non-greeting expert with
--mixed-samples (default 100; 0 disables).

The default train() split holds out RAW_VAL_FRAC of raw messages per class
(before augmentation) and evaluates on them after training; pass
--val-frac 0 to train on all raw messages.
"""
import argparse
import random
import sys
import os
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from router import RouterNet
from tokenizer import Tokenizer

EXPERTS = ['greeting', 'emotion', 'knowledge', 'coding', 'cot', 'python', 'horse', 'fish', 'reptiles', 'tree']
EXPERT_DIR = os.path.join(os.path.dirname(__file__), '..', 'data', 'experts')
ROUTER_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'router', 'router.npz')
SEQ_LEN = 64
PAD_ID = -1  # explicit sentinel; token ID 0 is the real newline token
TARGET_PER_CLASS = 1500
DEFAULT_RECENT_BLOCKS = 0
RECENT_TARGET_SHARE = 0.5
MAX_RECENT_SOURCE_SHARE = 0.25
MAX_EXAMPLE_LEN = 80
DEFAULT_MIXED_SAMPLES_PER_EXPERT = 100
DEFAULT_STEPS = 3000
RAW_VAL_FRAC = 0.2
AUGMENT_TARGET_SHARE = 0.1
GREETING_PREFIXES = (
    'hi, ', 'hi ', 'hi! ',
    'hey, ', 'hey ', 'hey! ',
    'hey joe, ', 'hey joe ',
    'hello, ', 'hello ', 'hello! ',
    'good morning, ', 'good afternoon, ', 'good evening, ',
)

# Generic fallback prompts for broad "what is ..." questions. They are
# intentionally short and topic-free so the router learns to send unknown
# content questions to knowledge instead of a random domain expert.
GENERIC_KNOWLEDGE_FALLBACKS = (
    'what is something',
    'what is something?',
    'what is that',
    'what is that?',
    'what is this',
    'what is this?',
    'what is it',
    'what is it?',
    'what is that thing',
    'what is that thing?',
    'what is this thing',
    'what is this thing?',
    'what are those',
    'what are those?',
    'what are these',
    'what are these?',
    "what's that",
    "what's that?",
    "what's this",
    "what's this?",
    "what's it",
    "what's it?",
    "what's something",
    "what's something?",
)

# Targeted greeting+content probes. These complement real raw-message mixed
# rows so generic questions do not collapse to pure greeting when prefixed.
TARGETED_MIXED_PREFIXES = (
    'hi, ', 'hey, ', 'hello, ', 'hello! ', 'hey joe, ',
    'good morning, ', 'good afternoon, ', 'good evening, ',
)

GENERIC_MIXED_PROBES = (
    ('knowledge', 'what is something?'),
    ('knowledge', 'what is that?'),
    ('knowledge', 'what is this?'),
    ('knowledge', 'what is it?'),
    ('knowledge', 'what is that thing?'),
    ('knowledge', 'what is this thing?'),
    ('knowledge', 'what are those?'),
    ('knowledge', 'what are these?'),
    ('reptiles', 'what are scales?'),
    ('fish', 'what is a fish?'),
    ('fish', 'how do fish breathe?'),
    ('coding', 'how do i use git?'),
    ('python', 'how do i use python?'),
    ('cot', 'what is 2+2?'),
    ('emotion', 'i feel sad'),
    ('horse', 'what is a horse?'),
    ('tree', 'what is a tree?'),
)


def load_expert_messages(expert):
    path = os.path.join(EXPERT_DIR, expert, f'{expert}_train.txt')
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [l.strip()[6:].strip().lower() for l in f
                if l.strip().startswith('User: ') and l.strip()[6:].strip()]


def _dedupe_preserve_latest(messages):
    seen = set()
    kept = []
    for msg in reversed(messages):
        if msg in seen:
            continue
        seen.add(msg)
        kept.append(msg)
    kept.reverse()
    return kept


def _normalize_raw_messages(messages):
    out = []
    for msg in messages or []:
        msg = str(msg).strip().lower()
        if msg:
            out.append(msg)
    return _dedupe_preserve_latest(out)


def _resolve_raw_conflicts(raw_by_expert):
    """Dedupe raw messages per class and resolve exact cross-class duplicates.

    Later experts in EXPERTS are treated as more specific and keep an exact
    duplicate (for example emotion over greeting, fish over knowledge, python
    over coding). This prevents the same raw prompt from receiving two labels.
    """
    deduped = {
        expert: _normalize_raw_messages(raw_by_expert.get(expert, ()))
        for expert in EXPERTS
    }
    owner = {}
    for expert in EXPERTS:
        for msg in deduped[expert]:
            owner[msg] = expert
    return {
        expert: [msg for msg in deduped[expert] if owner.get(msg) == expert]
        for expert in EXPERTS
    }


def split_raw_messages(raw_by_expert, seed=42, val_frac=RAW_VAL_FRAC):
    """Split conflict-resolved raw messages into train/val before augmentation.

    Returns ``(train_by_expert, val_by_expert)``. The same seed produces the
    same split, and the two sides have disjoint raw strings.
    """
    if val_frac < 0 or val_frac >= 1:
        raise ValueError('val_frac must be in [0, 1)')
    cleaned = _resolve_raw_conflicts(raw_by_expert)
    rng = random.Random(seed)
    train, val = {}, {}
    for expert in EXPERTS:
        msgs = list(cleaned.get(expert, []))
        rng.shuffle(msgs)
        n_val = int(round(len(msgs) * float(val_frac))) if val_frac else 0
        if val_frac and msgs and n_val == 0:
            n_val = 1
        if n_val >= len(msgs):
            n_val = max(0, len(msgs) - 1)
        val[expert] = msgs[:n_val]
        train[expert] = msgs[n_val:]
    return train, val


def _sample_unique(items, n, rng):
    items = list(items)
    n = int(n)
    if n <= 0 or not items:
        return []
    if n >= len(items):
        return items
    idx = rng.choice(len(items), size=n, replace=False)
    return [items[int(i)] for i in idx]


def _select_raw_messages(raw, n, recent_blocks, rng):
    """Pick n raw messages; when enabled, recent tail gets priority."""
    if n <= 0 or not raw:
        return []
    raw = _dedupe_preserve_latest(raw)
    recent_blocks = int(recent_blocks or 0)
    if recent_blocks <= 0:
        return _sample_unique(raw, n, rng)
    tail = _dedupe_preserve_latest(raw[-recent_blocks:])
    older = raw[:-recent_blocks]
    tail_quota = min(len(tail), max(1, int(round(n * RECENT_TARGET_SHARE))))
    chosen = _sample_unique(tail, tail_quota, rng)
    chosen_set = set(chosen)
    remaining = n - len(chosen)
    if remaining > 0:
        older_unique = [m for m in _dedupe_preserve_latest(older)
                        if m not in chosen_set]
        picks = _sample_unique(older_unique, remaining, rng)
        chosen.extend(picks)
        chosen_set.update(picks)
    if len(chosen) < n:
        rest = [m for m in tail if m not in chosen_set]
        chosen.extend(_sample_unique(rest, n - len(chosen), rng))
    return chosen


def evaluate_model_raw(model, tokenizer, raw_by_expert, per_class=None, seed=0):
    """Evaluate top-1 accuracy on raw messages (optionally sampled per class)."""
    rng = random.Random(seed)
    total = correct = 0
    confusion = {}
    per = {}
    for expert in EXPERTS:
        msgs = list(raw_by_expert.get(expert, ()))
        if per_class and len(msgs) > per_class:
            msgs = rng.sample(msgs, per_class)
        for msg in msgs:
            ids = tokenizer.encode(msg)[:SEQ_LEN]
            if not ids:
                continue
            probs = model.predict(ids)
            pred = EXPERTS[int(np.argmax(probs))]
            confusion[(expert, pred)] = confusion.get((expert, pred), 0) + 1
            per[expert] = per.get(expert, 0) + 1
            total += 1
            correct += pred == expert
    return {
        'correct': correct,
        'total': total,
        'accuracy': (correct / total) if total else 0.0,
        'confusion': confusion,
        'per_class_total': per,
    }


def _valid_augmentations(msg, expert, augment_fn):
    out = set()
    for a in augment_fn(msg, expert):
        a = a.strip().lower()
        if a and len(a) < MAX_EXAMPLE_LEN:
            out.add(a)
    return out


def select_examples_for_class(raw_messages, expert, recent_blocks, rng,
                              target_per_class=TARGET_PER_CLASS,
                              augment_fn=None,
                              recent_share=RECENT_TARGET_SHARE,
                              max_recent_source_share=MAX_RECENT_SOURCE_SHARE):
    """Select up to target_per_class unique examples for one router class.

    The last ``recent_blocks`` raw messages are the "recent tail": augmented
    examples derived from them are chosen first (up to a share of the class
    quota and a per-source cap), then older examples fill the rest. With
    ``recent_blocks <= 0`` (the default) all messages are treated identically:
    raw messages are deduplicated and the unique valid augmentations are
    sampled uniformly at random without replacement, so duplicate source
    messages do not inflate their weight.
    """
    if augment_fn is None:
        augment_fn = augment
    target = int(target_per_class)
    if target <= 0:
        return []

    raw = []
    for msg in raw_messages:
        msg = (msg or '').strip().lower()
        if msg:
            raw.append(msg)
    if not raw:
        return []

    if recent_blocks is None or int(recent_blocks) <= 0:
        recent_raw, older_raw = [], raw
    else:
        split = max(0, len(raw) - int(recent_blocks))
        older_raw, recent_raw = raw[:split], raw[split:]

    recent_raw = _dedupe_preserve_latest(recent_raw)
    older_raw = _dedupe_preserve_latest(older_raw)

    recent_sources = []
    recent_union = set()
    for msg in recent_raw:
        augs = _valid_augmentations(msg, expert, augment_fn)
        if augs:
            recent_sources.append(augs)
            recent_union.update(augs)

    old_pool = set()
    for msg in older_raw:
        old_pool.update(_valid_augmentations(msg, expert, augment_fn))
    old_pool -= recent_union

    max_per_source = max(1, int(target * max_recent_source_share))
    recent_quota = max(1, int(round(target * recent_share))) if recent_sources else 0

    # Round-robin across the tail's source messages so one message's
    # augmentations cannot crowd out the rest of the recent tail.
    source_order = [int(i) for i in rng.permutation(len(recent_sources))]
    candidates = []
    for augs in recent_sources:
        items = sorted(augs)
        rng.shuffle(items)
        candidates.append(items)
    positions = [0] * len(recent_sources)
    counts = [0] * len(recent_sources)
    selected = []
    selected_set = set()

    def fill_recent(limit):
        progress = True
        while len(selected) < limit and progress:
            progress = False
            for idx in source_order:
                if counts[idx] >= max_per_source:
                    continue
                items = candidates[idx]
                while positions[idx] < len(items) and items[positions[idx]] in selected_set:
                    positions[idx] += 1
                if positions[idx] < len(items):
                    example = items[positions[idx]]
                    positions[idx] += 1
                    selected.append(example)
                    selected_set.add(example)
                    counts[idx] += 1
                    progress = True
                    if len(selected) >= limit:
                        break

    fill_recent(recent_quota)

    remaining = target - len(selected)
    old_candidates = sorted(old_pool - selected_set)
    if remaining > 0 and old_candidates:
        n_old = min(remaining, len(old_candidates))
        if n_old == len(old_candidates):
            picks = old_candidates
        else:
            picks = [str(x) for x in rng.choice(old_candidates, n_old, replace=False)]
        selected.extend(picks)
        selected_set.update(picks)

    # If older data was too small (e.g. a new-only corpus), spend leftover
    # slots on the tail while still respecting the per-source cap.
    if len(selected) < target and recent_sources:
        fill_recent(target)

    return selected


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Train the RouterNet classifier')
    parser.add_argument(
        '--recent-blocks',
        type=int,
        default=DEFAULT_RECENT_BLOCKS,
        help=(
            'Prioritize raw User: messages from the last N lines of each expert '
            'train file (up to RECENT_TARGET_SHARE of the class target) '
            f'(default: {DEFAULT_RECENT_BLOCKS}; 0 disables recency priority).'
        ),
    )
    parser.add_argument(
        '--mixed-samples',
        type=int,
        default=DEFAULT_MIXED_SAMPLES_PER_EXPERT,
        help=(
            'Mixed-intent rows per non-greeting expert, built from a greeting '
            'prefix plus a real raw User: message from that expert and labeled '
            '0.5 greeting + 0.5 expert '
            f'(default: {DEFAULT_MIXED_SAMPLES_PER_EXPERT}; 0 disables).'
        ),
    )
    parser.add_argument(
        '--steps',
        type=int,
        default=DEFAULT_STEPS,
        help=f'Training steps (default: {DEFAULT_STEPS}).',
    )
    parser.add_argument(
        '--target-per-class',
        type=int,
        default=TARGET_PER_CLASS,
        help=(
            'Target label mass per expert (single-label plus mixed soft-label '
            f'mass; default: {TARGET_PER_CLASS}).'
        ),
    )
    parser.add_argument(
        '--val-frac',
        type=float,
        default=RAW_VAL_FRAC,
        help=(
            'Fraction of raw messages held out per expert before augmentation '
            f'for validation (default: {RAW_VAL_FRAC}; 0 disables).'
        ),
    )
    parser.add_argument(
        '--init-from',
        default=None,
        help='Optional router checkpoint to warm-start from (Adam state is reset).',
    )
    parser.add_argument(
        '--lr',
        type=float,
        default=1e-3,
        help='Adam learning rate (default: 1e-3).',
    )
    parser.add_argument(
        '--weight-decay',
        type=float,
        default=1e-4,
        help='L2 weight decay on weights/embeddings (default: 1e-4).',
    )
    parser.add_argument(
        '--label-smoothing',
        type=float,
        default=0.0,
        help='Optional label smoothing epsilon in [0, 1) (default: 0).',
    )
    args = parser.parse_args(argv)
    if args.recent_blocks < 0:
        parser.error('--recent-blocks must be >= 0')
    if args.mixed_samples < 0:
        parser.error('--mixed-samples must be >= 0')
    if args.steps < 1:
        parser.error('--steps must be >= 1')
    if args.target_per_class < 1:
        parser.error('--target-per-class must be >= 1')
    if not (0 <= args.val_frac < 1):
        parser.error('--val-frac must be in [0, 1)')
    if args.lr <= 0:
        parser.error('--lr must be > 0')
    if args.weight_decay < 0:
        parser.error('--weight-decay must be >= 0')
    if not (0 <= args.label_smoothing < 1):
        parser.error('--label-smoothing must be in [0, 1)')
    return args


_KEYWORD_AUGMENTATIONS = {
    'greeting': ((), ()),
    'emotion': (
        ('sad', 'happy', 'angry', 'anxious', 'stressed', 'lonely', 'tired',
         'overwhelmed', 'grief', 'afraid', 'excited', 'frustrated', 'guilty',
         'ashamed', 'proud', 'nervous', 'confused', 'burned out',
         'heartbroken'),
        ('i feel {k}', 'i am {k}', 'i am feeling {k}', 'i feel so {k}',
         'feeling {k} today'),
    ),
    'knowledge': (
        ('gravity', 'photosynthesis', 'electricity', 'evolution', 'climate',
         'volcano', 'ecosystem', 'democracy', 'ancient history', 'black hole',
         'solar system', 'human body', 'chemical reaction', 'plate tectonics',
         'magnetism', 'genetics', 'economics', 'glacier', 'desert',
         'the ocean', 'the atmosphere'),
        ('what is {k}', 'what causes {k}', 'why does {k} happen',
         'explain {k}', 'tell me about {k}'),
    ),
    'coding': (
        ('api', 'sql', 'git', 'database', 'algorithm', 'debugger', 'compiler',
         'function', 'variable', 'loop', 'array', 'dictionary', 'server',
         'http', 'regex', 'cache', 'thread', 'authentication', 'encryption',
         'deployment', 'unit test'),
        ('how do i use {k}', 'how do i debug {k}',
         'write code for {k}', 'explain {k} in programming'),
    ),
    'cot': ((), ()),
    'python': (
        ('python', 'pip', 'venv', 'pytest', 'pandas', 'numpy', 'asyncio',
         'dataclass', 'decorator', 'generator', 'iterator', 'list comprehension',
         'type hint', 'lambda', 'exception', 'coroutine', 'module', 'package',
         'dictionary', 'set'),
        ('how do i use {k} in python', 'what is {k} in python', 'python {k}',
         'explain {k} in python', 'write a python example using {k}'),
    ),
    'horse': (
        ('horse', 'pony', 'foal', 'mare', 'stallion', 'hoof', 'canter', 'trot',
         'gallop', 'saddle', 'tack', 'hay', 'stable', 'colic', 'thoroughbred',
         'arabian', 'withers'),
        ('how do i care for a {k}', 'my horse {k}', 'horse {k}'),
    ),
    'fish': (
        ('fish', 'goldfish', 'betta', 'guppy', 'cichlid', 'angelfish', 'tetra',
         'aquarium', 'gills', 'fins', 'tank', 'salmon', 'trout',
         'bass', 'cod', 'shark', 'eel', 'reef', 'koi'),
        ('how do i care for a {k}', 'my {k} is sick', 'fish {k}'),
    ),
    'reptiles': (
        ('reptile', 'snake', 'lizard', 'gecko', 'turtle', 'tortoise',
         'chameleon', 'bearded dragon', 'iguana', 'python', 'boa', 'terrarium',
         'scales', 'shedding', 'basking', 'crocodile', 'alligator'),
        ('how do i care for a {k}', 'my {k} is sick', 'reptile {k}'),
    ),
    'tree': (
        ('tree', 'oak', 'maple', 'pine', 'birch', 'willow', 'sequoia',
         'redwood', 'leaves', 'roots', 'trunk', 'bark', 'sap', 'acorn',
         'conifer', 'forest', 'pruning', 'mulch'),
        ('how do i plant a {k}', 'my {k} tree is dying', 'tree {k}'),
    ),
}


def class_keyword_augmentations(expert):
    """Return clean, class-specific keyword prompts (never generic topics)."""
    keywords, patterns = _KEYWORD_AUGMENTATIONS.get(expert, ((), ()))
    out = set()
    for kw in keywords:
        for pattern in patterns:
            candidate = pattern.format(k=kw).strip().lower()
            if candidate and len(candidate) < MAX_EXAMPLE_LEN:
                out.add(candidate)
    if expert == 'knowledge':
        for candidate in GENERIC_KNOWLEDGE_FALLBACKS:
            candidate = candidate.strip().lower()
            if candidate and len(candidate) < MAX_EXAMPLE_LEN:
                out.add(candidate)
    return sorted(out)


def augment(msg, expert):
    """Return the raw message plus clean, class-specific keyword prompts."""
    low = (msg or '').strip().lower()
    msgs = set(class_keyword_augmentations(expert))
    if low:
        msgs.add(low)
    return sorted(msgs)


def build_mixed_examples(raw_by_expert, samples_per_expert, rng,
                         prefixes=GREETING_PREFIXES):
    """Build deterministic mixed-intent prompts from real raw User messages.

    For each non-greeting expert, combine randomly chosen greeting prefixes
    with that expert's existing (deduplicated) raw User messages. Returns
    ``(prompt, other_expert_index)`` pairs; the caller adds the 0.5 greeting +
    0.5 other-expert soft label. No expert content is invented here; generic
    targeted probes are added by ``build_targeted_mixed_examples()``.
    """
    n = int(samples_per_expert or 0)
    if n <= 0 or not prefixes:
        return []
    mixed = []
    seen_prompts = set()
    for other_idx, expert in enumerate(EXPERTS):
        if expert == 'greeting':
            continue
        seen_msgs = set()
        msgs = []
        for msg in raw_by_expert.get(expert, []):
            msg = (msg or '').strip().lower()
            if msg and msg not in seen_msgs:
                seen_msgs.add(msg)
                msgs.append(msg)
        if not msgs:
            continue
        candidates = []
        for msg in msgs:
            for prefix in prefixes:
                prompt = f"{prefix}{msg}".strip()
                if prompt and prompt not in seen_prompts:
                    seen_prompts.add(prompt)
                    candidates.append(prompt)
        order = rng.permutation(len(candidates))
        for pos in order[:n]:
            mixed.append((candidates[int(pos)], other_idx))
    return mixed


def _question_variants(prompt):
    """Return the prompt and a no-trailing-punctuation variant."""
    prompt = (prompt or '').strip().lower()
    if not prompt:
        return ()
    base = prompt.rstrip('?!.')
    if base and base != prompt:
        return (prompt, base)
    return (prompt,)


def build_targeted_mixed_examples(prefixes=TARGETED_MIXED_PREFIXES,
                                  probes=GENERIC_MIXED_PROBES):
    """Build deterministic greeting + generic-content mixed probes.

    These small, topic-free probes teach the router that a greeting prefix
    followed by a content question (for example "hi, what is something?")
    should keep both greeting and the content expert, even when the content
    wording was not seen verbatim in the raw corpus.
    """
    mixed = []
    seen = set()
    for expert, question in probes:
        if expert not in EXPERTS or expert == 'greeting':
            continue
        other_idx = EXPERTS.index(expert)
        for prefix in prefixes:
            for variant in _question_variants(question):
                prompt = f"{prefix}{variant}".strip()
                if not prompt or prompt in seen:
                    continue
                seen.add(prompt)
                mixed.append((prompt, other_idx))
    return mixed


def build_dataset(tokenizer, recent_blocks=DEFAULT_RECENT_BLOCKS, seed=42,
                  mixed_samples=DEFAULT_MIXED_SAMPLES_PER_EXPERT,
                  target_per_class=TARGET_PER_CLASS,
                  raw_by_expert=None,
                  augment_share=AUGMENT_TARGET_SHARE,
                  augment_fn=None, exclude_messages=None):
    """Build a raw-first, class-balanced router dataset.

    Raw messages are deduplicated and cross-class exact duplicates are resolved
    before augmentation. Augmented strings that collide across classes (or with
    another class's raw message) are dropped. Keyword augmentation supplies a
    small AUGMENT_TARGET_SHARE of each class target; the rest is real raw User:
    messages. Mixed greeting+expert rows use soft labels as before, and
    targeted greeting + generic content probes are merged in when
    ``mixed_samples > 0``.
    """
    if augment_fn is None:
        augment_fn = augment
    exclude = set(exclude_messages or ())
    rng = np.random.RandomState(seed)
    if raw_by_expert is None:
        raw_by_expert = {expert: load_expert_messages(expert) for expert in EXPERTS}
    cleaned = _resolve_raw_conflicts(raw_by_expert)
    if exclude:
        cleaned = {
            expert: [m for m in cleaned.get(expert, []) if m not in exclude]
            for expert in EXPERTS
        }

    raw_sets = {}
    aug_sets = {}
    for expert in EXPERTS:
        raw = cleaned.get(expert, [])
        raw_sets[expert] = set(raw)
        aug = set()
        for msg in raw:
            aug.update(_valid_augmentations(msg, expert, augment_fn))
        aug_sets[expert] = aug - raw_sets[expert] - exclude

    # Drop generated strings that conflict with another class's raw message or
    # that are generated by more than one class.
    raw_owner = {msg: expert for expert in EXPERTS for msg in raw_sets[expert]}
    aug_owners = {}
    for expert in EXPERTS:
        for msg in aug_sets[expert]:
            aug_owners.setdefault(msg, []).append(expert)
    for expert in EXPERTS:
        aug_sets[expert] = {
            msg for msg in aug_sets[expert]
            if raw_owner.get(msg, expert) == expert and len(aug_owners[msg]) == 1
        }

    greeting_idx = EXPERTS.index('greeting')
    if int(mixed_samples or 0) > 0:
        raw_mixed = build_mixed_examples(cleaned, mixed_samples, rng)
        targeted_mixed = build_targeted_mixed_examples()
        mixed = []
        seen_mixed_prompts = set()
        for item in raw_mixed + targeted_mixed:
            if item[0] not in seen_mixed_prompts:
                seen_mixed_prompts.add(item[0])
                mixed.append(item)
    else:
        mixed = []
    mixed = [(msg, other_idx) for msg, other_idx in mixed
             if msg not in raw_owner and msg not in exclude]
    mixed_mass = [0.0] * len(EXPERTS)
    for _, other_idx in mixed:
        mixed_mass[greeting_idx] += 0.5
        mixed_mass[other_idx] += 0.5

    by_class = {i: [] for i in range(len(EXPERTS))}
    for i, expert in enumerate(EXPERTS):
        raw = cleaned.get(expert, [])
        target = int(target_per_class)
        if target <= 0:
            by_class[i] = []
            continue
        # Keep total label mass (single-label + mixed soft-label mass) balanced
        # across experts, so mixed greeting+expert rows do not make greeting
        # dominate the class distribution.
        single_target = max(1, int(round(target - mixed_mass[i])))
        recent_count = min(len(raw), max(0, int(recent_blocks))) if recent_blocks else 0
        print(f"  {expert}: {len(raw)} raw messages (recent tail: {recent_count})")
        aug_pool = sorted(aug_sets[expert])
        n_aug = int(round(single_target * float(augment_share or 0.0)))
        n_aug = max(0, min(n_aug, len(aug_pool)))
        n_raw = min(single_target - n_aug, len(raw))
        chosen_raw = _select_raw_messages(raw, n_raw, recent_blocks, rng)
        needed_aug = max(0, single_target - len(chosen_raw))
        n_aug = max(n_aug, needed_aug)
        n_aug = min(n_aug, len(aug_pool))
        if n_aug > 0 and expert == 'knowledge':
            fallback_set = set(GENERIC_KNOWLEDGE_FALLBACKS)
            priority = [m for m in aug_pool if m in fallback_set]
            if priority:
                priority = _sample_unique(priority, n_aug, rng)
                priority_set = set(priority)
                rest_pool = [m for m in aug_pool if m not in priority_set]
                chosen_aug = priority + _sample_unique(
                    rest_pool, n_aug - len(priority), rng)
            else:
                chosen_aug = _sample_unique(aug_pool, n_aug, rng)
        else:
            chosen_aug = _sample_unique(aug_pool, n_aug, rng)
        examples = list(dict.fromkeys(chosen_raw + chosen_aug))
        by_class[i] = examples
        raw_count = sum(1 for m in examples if m in raw_sets[expert])
        print(f"    selected single target={single_target}: raw={raw_count}, "
              f"augmented={len(examples)-raw_count}")

    all_examples = []
    for i in range(len(EXPERTS)):
        for m in sorted(by_class[i]):
            label = np.zeros(len(EXPERTS), dtype=np.float32)
            label[i] = 1.0
            all_examples.append((m, label))

    known_single = {m for i in range(len(EXPERTS)) for m in by_class[i]}
    seen_mixed = set()
    kept_mixed = []
    for msg, other_idx in mixed:
        if msg in seen_mixed or msg in known_single:
            continue
        seen_mixed.add(msg)
        kept_mixed.append((msg, other_idx))
        label = np.zeros(len(EXPERTS), dtype=np.float32)
        label[greeting_idx] = 0.5
        label[other_idx] = 0.5
        all_examples.append((msg, label))
    mixed = kept_mixed

    order = rng.permutation(len(all_examples))
    all_examples = [all_examples[int(i)] for i in order]

    X, Y = [], []
    for msg, label in all_examples:
        ids = tokenizer.encode(msg)
        if not ids:
            continue
        if len(ids) > SEQ_LEN:
            ids = ids[:SEQ_LEN]
        padded = ids + [PAD_ID] * (SEQ_LEN - len(ids))
        X.append(padded)
        Y.append(label)

    X = np.array(X, dtype=np.int32)
    Y = np.array(Y, dtype=np.float32)

    print(f"\nTotal: {len(X)} examples (mixed-intent: {len(mixed)})")
    for i, name in enumerate(EXPERTS):
        count = Y[:, i].sum()
        print(f"  {name:10s}: {count:g}")

    return X, Y


def softmax(x):
    x = x - np.max(x)
    e = np.exp(x)
    return e / e.sum()


def train(recent_blocks=DEFAULT_RECENT_BLOCKS,
          mixed_samples=DEFAULT_MIXED_SAMPLES_PER_EXPERT,
          steps=DEFAULT_STEPS,
          target_per_class=TARGET_PER_CLASS,
          val_frac=RAW_VAL_FRAC,
          seed=42,
          init_from=None,
          lr=1e-3,
          wd=1e-4,
          label_smoothing=0.0):
    tokenizer = Tokenizer()
    tokenizer.load(os.path.join(os.path.dirname(__file__), '..', 'data', 'tokenizer.json'))

    raw_all = {expert: load_expert_messages(expert) for expert in EXPERTS}
    raw_train, raw_val = split_raw_messages(raw_all, seed=seed, val_frac=val_frac)
    print(f"Raw split: train={sum(len(v) for v in raw_train.values())}, "
          f"held-out val={sum(len(v) for v in raw_val.values())} (val_frac={val_frac})")
    val_exclude = {m for msgs in raw_val.values() for m in msgs}
    X, Y = build_dataset(tokenizer, recent_blocks=recent_blocks,
                         mixed_samples=mixed_samples, seed=seed,
                         target_per_class=target_per_class,
                         raw_by_expert=raw_train,
                         exclude_messages=val_exclude)
    X_train, Y_train = X, Y
    print(f"Train: {len(X_train)}, held-out raw val: "
          f"{sum(len(v) for v in raw_val.values())}")

    np.random.seed(seed)
    if init_from:
        model = RouterNet.load(init_from)
        if model.N != len(EXPERTS) or model.T != SEQ_LEN:
            raise ValueError(
                f"init checkpoint {init_from} has incompatible shape "
                f"N={model.N}, T={model.T}")
        model.t = 0
        for name in model.m:
            model.m[name] = np.zeros_like(model.m[name])
            model.v[name] = np.zeros_like(model.v[name])
        print(f"Initialized from {init_from}")
    else:
        model = RouterNet(vocab_size=2000, embed_dim=128, n_experts=len(EXPERTS), seq_len=SEQ_LEN, pad_id=PAD_ID)
    print(f"Router params: {model.count_params():,}")

    batch_size = 32
    batch_rng = np.random.RandomState(seed)
    n_classes = len(EXPERTS)

    print(f"\nTraining {steps} steps, lr={lr}, wd={wd}, "
          f"label_smoothing={label_smoothing}, batch={batch_size}\n")

    for step in range(1, steps + 1):
        idx = batch_rng.randint(0, len(X_train), size=batch_size)
        x_batch = X_train[idx]
        y_batch = Y_train[idx]

        total_loss = 0
        grads = {k: np.zeros_like(v) for k, v in model.p.items()}

        for i in range(batch_size):
            logits = model.forward(x_batch[i])
            probs = softmax(logits)
            target = y_batch[i]
            if label_smoothing:
                target = (target * (1.0 - label_smoothing)
                          + label_smoothing / n_classes)
            loss = -np.sum(target * np.log(probs + 1e-8))
            total_loss += loss

            d_logits = probs - target

            # Backward
            T = len(x_batch[i])
            seq = x_batch[i]
            mask_bool = (seq != PAD_ID)
            safe_ids = np.where(mask_bool, seq, 0).astype(np.int32)
            x_emb = model.p['wte'][safe_ids] + model.p['wpe'][:T]
            # Masked mean + max pooling (must mirror forward)
            C = model.C
            if mask_bool.any() and mask_bool.all():
                h_mean = x_emb.mean(axis=0)
                h_max = x_emb.max(axis=0)
                x_masked = x_emb
            elif mask_bool.any():
                mask = mask_bool.astype(np.float32)
                n = mask.sum()
                h_mean = (x_emb * mask[:, None]).sum(axis=0) / n
                x_masked = np.where(mask[:, None] > 0, x_emb, -1e9)
                h_max = x_masked.max(axis=0)
            else:
                h_mean = np.zeros(C, dtype=np.float32)
                h_max = np.zeros(C, dtype=np.float32)
                x_masked = x_emb
            h = np.concatenate([h_mean, h_max])

            mean1 = h.mean(); var1 = h.var()
            h1n = (h - mean1) / np.sqrt(var1 + 1e-5) * model.p['ln1_g'] + model.p['ln1_b']
            z1 = np.maximum(h1n @ model.p['fc1_w'] + model.p['fc1_b'], 0)
            h_pre2 = h + z1

            mean2 = h_pre2.mean(); var2 = h_pre2.var()
            h2n = (h_pre2 - mean2) / np.sqrt(var2 + 1e-5) * model.p['ln2_g'] + model.p['ln2_b']
            z2 = np.maximum(h2n @ model.p['fc2_w'] + model.p['fc2_b'], 0)
            h_out = h_pre2 + z2

            grads['out_w'] += np.outer(h_out, d_logits) / batch_size
            grads['out_b'] += d_logits / batch_size

            d_h = d_logits @ model.p['out_w'].T
            grads['fc2_w'] += np.outer(h2n, d_h * (z2 > 0)) / batch_size
            grads['fc2_b'] += d_h * (z2 > 0) / batch_size

            # d_h2n is grad of LN2 OUTPUT (h2n)
            ln2_input = h_pre2
            m2b = ln2_input.mean(); v2b = ln2_input.var()
            xhat2 = (ln2_input - m2b) / np.sqrt(v2b + 1e-5)
            d_h2n = d_h * (z2 > 0) @ model.p['fc2_w'].T
            grads['ln2_g'] += (d_h2n * xhat2).sum() / batch_size
            grads['ln2_b'] += d_h2n / batch_size

            # residual 2: h_out = h_pre2 + z2
            # layer-norm backward of LN2 into its input h_pre2 (= h + z1)
            d_xhat2 = d_h2n * model.p['ln2_g']
            dvar2 = (d_xhat2 * (ln2_input - m2b) * -0.5 * (v2b + 1e-5)**-1.5).sum()
            dmean2 = (d_xhat2 * -1 / np.sqrt(v2b + 1e-5)).sum() + dvar2 * (-2 * (ln2_input - m2b)).mean()
            d_ln2_in = d_xhat2 / np.sqrt(v2b + 1e-5) + dvar2 * 2 * (ln2_input - m2b) / len(ln2_input) + dmean2 / len(ln2_input)
            d_h_pre2 = d_h + d_ln2_in

            # block 1: h_pre2 = h + z1
            d_z1 = d_h_pre2
            d_h_accum = d_h_pre2.copy()
            d_pre_fc1 = d_z1 * (z1 > 0)
            d_h1n = d_pre_fc1 @ model.p['fc1_w'].T
            ln1_input = h
            m1b = ln1_input.mean(); v1b = ln1_input.var()
            xhat1 = (ln1_input - m1b) / np.sqrt(v1b + 1e-5)
            grads['fc1_w'] += np.outer(h1n, d_pre_fc1) / batch_size
            grads['fc1_b'] += d_pre_fc1 / batch_size
            grads['ln1_g'] += (d_h1n * xhat1).sum() / batch_size
            grads['ln1_b'] += d_h1n / batch_size

            # layer-norm backward of LN1 into its input h (pooled)
            d_xhat1 = d_h1n * model.p['ln1_g']
            dvar1 = (d_xhat1 * (ln1_input - m1b) * -0.5 * (v1b + 1e-5)**-1.5).sum()
            dmean1 = (d_xhat1 * -1 / np.sqrt(v1b + 1e-5)).sum() + dvar1 * (-2 * (ln1_input - m1b)).mean()
            d_ln1_in = d_xhat1 / np.sqrt(v1b + 1e-5) + dvar1 * 2 * (ln1_input - m1b) / len(ln1_input) + dmean1 / len(ln1_input)
            d_h_pool = d_h_accum + d_ln1_in

            # Split pooled gradient into mean and max halves
            d_h_mean = d_h_pool[:C]
            d_h_max = d_h_pool[C:]

            # Masked mean-pool backward: d_x += d_h_mean / n for real rows only
            d_x = np.zeros_like(x_emb)
            if mask_bool.any():
                if mask_bool.all():
                    d_x += d_h_mean / T
                else:
                    mask = mask_bool.astype(np.float32)
                    n = mask.sum()
                    d_x += (mask[:, None] / n) * d_h_mean
                # Masked max-pool backward: d_x at the argmax row among real tokens, per dim
                amax = np.argmax(x_masked, axis=0)
                d_x[amax, np.arange(C)] += d_h_max

            np.add.at(grads['wte'], safe_ids, d_x)
            grads['wpe'][:T] += d_x

        # Gradient clipping by total norm
        total_norm = np.sqrt(sum((g ** 2).sum() for g in grads.values()))
        if total_norm > 1.0:
            scale = 1.0 / (total_norm + 1e-8)
            for k in grads:
                grads[k] *= scale

        model.t += 1
        beta1, beta2, eps = 0.9, 0.999, 1e-8
        for k in model.p:
            grad = grads[k]
            # L2 weight decay on weights (not biases)
            if k.endswith('_w') or k == 'wte':
                grad = grad + wd * model.p[k]
            model.m[k] = beta1 * model.m[k] + (1 - beta1) * grad
            model.v[k] = beta2 * model.v[k] + (1 - beta2) * grad ** 2
            m_hat = model.m[k] / (1 - beta1 ** model.t)
            v_hat = model.v[k] / (1 - beta2 ** model.t)
            model.p[k] -= lr * m_hat / (np.sqrt(v_hat) + eps)

        if step % 500 == 0:
            avg_loss = total_loss / batch_size
            n_sample = min(100, len(X_train))
            sample_idx = batch_rng.choice(len(X_train), n_sample, replace=False)
            train_correct = sum(1 for i in sample_idx if np.argmax(model.forward(X_train[i])) == np.argmax(Y_train[i]))
            msg = f"  step {step:5d}/{steps} | loss {avg_loss:.4f} | train {train_correct/n_sample:.1%}"
            if any(raw_val.values()):
                val_result = evaluate_model_raw(model, tokenizer, raw_val,
                                                per_class=50, seed=seed)
                msg += f" | raw_val {val_result['accuracy']:.1%}"
            print(msg, flush=True)
            lr *= 0.95

    os.makedirs(os.path.dirname(ROUTER_PATH), exist_ok=True)
    model.save(ROUTER_PATH)
    print(f"\nSaved to {ROUTER_PATH}")
    if any(raw_val.values()):
        val_result = evaluate_model_raw(model, tokenizer, raw_val,
                                        per_class=80, seed=seed)
        print(f"Held-out raw accuracy (80/class): "
              f"{val_result['correct']}/{val_result['total']} = "
              f"{val_result['accuracy']:.1%}")


if __name__ == '__main__':
    args = parse_args()
    train(recent_blocks=args.recent_blocks, mixed_samples=args.mixed_samples,
          steps=args.steps, target_per_class=args.target_per_class,
          val_frac=args.val_frac, init_from=args.init_from, lr=args.lr,
          wd=args.weight_decay, label_smoothing=args.label_smoothing)
