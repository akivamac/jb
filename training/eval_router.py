"""Evaluate a RouterNet checkpoint on held-out raw User: messages.

The raw messages of each expert are conflict-resolved and split before any
augmentation or mixed-intent rows are built, so the reported validation set is
never used by train_router.py's default training split. ``route_message_like_server``
calls the shared ``training/routing.py`` helper so greeting-prefix, generic
content-question, punctuation, top-1/top-2 threshold, and squared-weight
behavior match server.py without restarting it.

Usage:
    python3 training/eval_router.py --per-class 80
    python3 training/eval_router.py --json
"""
import argparse
import json
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from router import RouterNet
from tokenizer import Tokenizer
import routing
import train_router as tr

EDGE_CASES = (
    {'prompt': 'what is reddit', 'expect': ['knowledge']},
    {'prompt': 'what causes gallstones', 'expect': ['knowledge']},
    {'prompt': 'what is a fish?', 'expect': ['fish']},
    {'prompt': 'what is 2+2?', 'expect': ['cot']},
    {'prompt': "what's shakin joe?", 'expect': ['greeting']},
    {'prompt': 'Hey, what is a fish?', 'expect': ['greeting', 'fish']},
    {'prompt': 'hi, what is something?', 'expect': ['greeting', 'knowledge']},
    {'prompt': 'Hey, what are scales?', 'expect': ['greeting', 'reptiles']},
    {'prompt': 'hi, how do fish breathe?', 'expect': ['greeting', 'fish']},
    {'prompt': 'hey, how do i use git?', 'expect': ['greeting', 'coding']},
    {'prompt': 'hey, what is 2+2?', 'expect': ['greeting', 'cot']},
    {'prompt': 'hey joe, what is gravity?', 'expect': ['greeting', 'knowledge']},
    {'prompt': 'hello, how do i use python?', 'expect': ['greeting', 'python']},
    {'prompt': 'good morning, what is a horse?', 'expect': ['greeting', 'horse']},
    {'prompt': 'hi, i feel sad', 'expect': ['greeting', 'emotion']},
    {'prompt': 'hi, what is that?', 'expect': ['greeting', 'knowledge']},
    {'prompt': 'what is something?', 'expect': ['knowledge']},
    {'prompt': 'what is that?', 'expect': ['knowledge']},
    {'prompt': 'what is this?', 'expect': ['knowledge']},
    {'prompt': 'what is it?', 'expect': ['knowledge']},
    {'prompt': 'what are scales?', 'expect': ['reptiles']},
    {'prompt': '...', 'expect': ['knowledge']},
    {'prompt': '???', 'expect': ['knowledge']},
    {'prompt': 'hello!', 'expect': ['greeting']},
    {'prompt': 'hey joe, how are you?', 'expect': ['greeting']},
)


def route_message_like_server(model, tokenizer, msg, expert_names=None):
    """Simulate server.py route_message for one message.

    Returns ``(selected, probs)`` where selected is ``[(name, weight), ...]``
    after the shared greeting/punctuation fallbacks, top<=0.7 / second>0.15
    selection, and squared-weight normalization.
    """
    names = list(expert_names or tr.EXPERTS)
    selected, top, _ = routing.route_message_details(
        model, tokenizer, msg, expert_names=names)
    return selected, top


def evaluate_raw(model, tokenizer, raw_by_expert, per_class=None, seed=0):
    """Return accuracy/confusion for raw messages (optionally sampled per class)."""
    return tr.evaluate_model_raw(model, tokenizer, raw_by_expert,
                                 per_class=per_class, seed=seed)


def format_eval(result):
    lines = [f"raw accuracy: {result['correct']}/{result['total']} = {result['accuracy']:.1%}"]
    for expert in tr.EXPERTS:
        row = {b: result['confusion'].get((expert, b), 0)
               for b in tr.EXPERTS if result['confusion'].get((expert, b), 0)}
        if row:
            lines.append(f"  {expert:10s}: {row}")
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Evaluate a router on held-out raw prompts')
    parser.add_argument('--model', default=os.path.join(os.path.dirname(__file__), '..',
                                                        'data', 'router', 'router.npz'))
    parser.add_argument('--per-class', type=int, default=80,
                        help='Sample this many held-out raw messages per expert (0 = all).')
    parser.add_argument('--split-seed', type=int, default=42)
    parser.add_argument('--val-frac', type=float, default=tr.RAW_VAL_FRAC)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)

    tokenizer = Tokenizer()
    tokenizer.load(os.path.join(os.path.dirname(__file__), '..', 'data', 'tokenizer.json'))
    model = RouterNet.load(args.model)
    raw = {e: tr.load_expert_messages(e) for e in tr.EXPERTS}
    _, heldout = tr.split_raw_messages(raw, seed=args.split_seed, val_frac=args.val_frac)
    result = evaluate_raw(model, tokenizer, heldout,
                          per_class=args.per_class or None, seed=args.seed)
    edges = []
    for case in EDGE_CASES:
        selected, top = route_message_like_server(model, tokenizer, case['prompt'])
        edges.append({'prompt': case['prompt'], 'selected': selected,
                      'weights': {n: round(w, 4) for n, w in selected},
                      'top': top, 'case': case})
    if args.json:
        print(json.dumps({
            'result': {
                'correct': result['correct'],
                'total': result['total'],
                'accuracy': result['accuracy'],
                'confusion': {f'{a}->{b}': n for (a, b), n in result['confusion'].items()},
            },
            'edges': [{'prompt': e['prompt'], 'selected': e['selected'], 'top': e['top']}
                      for e in edges],
        }, indent=2))
        return
    print(format_eval(result))
    print('\nEdge prompts:')
    for e in edges:
        names = [n for n, _ in e['selected']]
        print(f"  {e['prompt']!r} -> {e['selected']} top={e['top']}")


if __name__ == '__main__':
    main()
