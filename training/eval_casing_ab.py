#!/usr/bin/env python3
"""Compare held-out answers for cased vs casual lowercase/unpunctuated prompts.

Reads one-turn blocks from data/experts/<expert>/<expert>_test.txt and compares
the same question with natural capitalization/punctuation vs lowercase/no
sentence punctuation. Reports reference-answer NLL (lower is better) and
keyword-F1 overlap between the generated reply and the reference answer.
"""

import argparse
import re
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from training.model import JoeBrain
from training.tokenizer import Tokenizer

EXPERTS = [
    "greeting", "emotion", "knowledge", "coding", "python",
    "cot", "horse", "fish", "reptiles", "tree",
]
EARLY = ["greeting", "emotion", "knowledge", "coding", "python"]
STOPWORDS = set(
    "the a an is are was were be been being have has had do does did will "
    "would could should may might must can to of in on at by for with about "
    "as from up down out over under again further then once here there when "
    "where why how all any both each few more most other some such only own "
    "same so than too very s t just don now i me my we our you your he him "
    "his she her it its they them their what which who whom this that these "
    "those am".split()
)


def content_words(text):
    return {
        word for word in re.findall(r"[a-z0-9]+", text.lower())
        if word not in STOPWORDS and len(word) > 1
    }


def cased(question):
    question = question.strip()
    if question and question[0].isalpha():
        question = question[0].upper() + question[1:]
    if question and question[-1] not in "?!.":
        question += "?"
    return question


def casual(question):
    question = question.strip().lower()
    question = re.sub(r"[?!,;:]", "", question)
    question = re.sub(r"\.(?!\w)", "", question)
    return re.sub(r"\s+", " ", question).strip()


def load_one_turn_test(expert, limit):
    path = REPO / "data" / "experts" / expert / f"{expert}_test.txt"
    blocks = [b for b in path.read_text(encoding="utf-8").strip().split("\n\n") if b.strip()]
    pairs = []
    for block in blocks:
        lines = [line for line in block.strip().splitlines() if line.strip()]
        if len(lines) == 2 and lines[0].startswith("User: ") and lines[1].startswith("Joe: "):
            pairs.append((lines[0][6:].strip(), lines[1][5:].strip()))
            if len(pairs) >= limit:
                break
    return pairs


def answer_nll(tok, model, prompt, answer):
    prompt_ids = tok.encode(prompt)
    full_ids = tok.encode(prompt + " " + answer)
    if len(full_ids) <= len(prompt_ids):
        return None
    if len(full_ids) > model.T + 1:
        full_ids = full_ids[-model.T:]
    inputs = np.array(full_ids[:-1], dtype=np.int32)
    logits, _ = model.forward(inputs)
    logits = logits.astype(np.float64)
    logits -= logits.max(axis=-1, keepdims=True)
    logp = logits - np.log(np.exp(logits).sum(axis=-1, keepdims=True))
    start = len(prompt_ids)
    losses = [-logp[i - 1, full_ids[i]] for i in range(start, len(full_ids))]
    return float(np.mean(losses)) if losses else None


def reply_f1(reply, expected):
    exp = content_words(expected)
    act = content_words(reply)
    if not exp and not act:
        return 1.0
    if not exp or not act:
        return 0.0
    return 2 * len(exp & act) / (len(exp) + len(act))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20, help="one-turn questions per expert")
    parser.add_argument("--max-new", type=int, default=30)
    parser.add_argument("--experts", nargs="+", default=EXPERTS)
    args = parser.parse_args()

    tok = Tokenizer()
    tok.load(str(REPO / "data" / "tokenizer.json"))
    rows = {}
    for expert in args.experts:
        model_path = REPO / "data" / "experts" / expert / f"{expert}.npz"
        model = JoeBrain.load(str(model_path))
        pairs = load_one_turn_test(expert, args.limit)
        res = {}
        for style, transform in (("cased", cased), ("casual", casual)):
            nlls, f1s = [], []
            for question, expected in pairs:
                prompt = f"User: {transform(question)}\nJoe:"
                nll = answer_nll(tok, model, prompt, expected)
                if nll is not None:
                    nlls.append(nll)
                out = model.generate_fast(tok, prompt, max_new=args.max_new, temperature=0.0)
                reply = out[len(prompt):] if out.startswith(prompt) else out
                for stop in ("\nUser:", "\nJoe:"):
                    if stop in reply:
                        reply = reply[:reply.index(stop)]
                f1s.append(reply_f1(reply.strip(), expected))
            res[style] = (float(np.mean(nlls)), float(np.mean(f1s)))
        rows[expert] = res
        print(
            f"{expert:10} cased_nll={res['cased'][0]:6.2f} casual_nll={res['casual'][0]:6.2f} "
            f"cased_f1={res['cased'][1]:.3f} casual_f1={res['casual'][1]:.3f}",
            flush=True,
        )

    groups = [("early5", EARLY)]
    if len(args.experts) == len(EXPERTS):
        groups.append(("later5", [e for e in EXPERTS if e not in EARLY]))
    for label, group in groups:
        sub = [rows[e] for e in group if e in rows]
        if not sub:
            continue
        c_nll = float(np.mean([r["cased"][0] for r in sub]))
        s_nll = float(np.mean([r["casual"][0] for r in sub]))
        c_f1 = float(np.mean([r["cased"][1] for r in sub]))
        s_f1 = float(np.mean([r["casual"][1] for r in sub]))
        print(
            f"{label}: cased_nll={c_nll:.2f} casual_nll={s_nll:.2f} | "
            f"cased_f1={c_f1:.3f} casual_f1={s_f1:.3f}",
            flush=True,
        )


if __name__ == "__main__":
    main()
