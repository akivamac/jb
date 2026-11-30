#!/usr/bin/env python3
"""Standalone, trainable greeting model for isolated top-k experiments."""

import argparse
import json
import math
import random
import re
from pathlib import Path
from time import perf_counter


ROOT = Path(__file__).resolve().parent
CORPUS_PATH = ROOT / "corpus.txt"
MODEL_PATH = ROOT / "model.json"
TOP_K = 15
INPUT_WORDS = (
    "hi", "hello", "hey", "thanks", "what", "is", "your", "name", "how",
    "are", "you", "good", "morning", "bye", "who", "please", "say", "tell",
    "me", "can", "where", "why",
)
OUTPUT_VOCAB_WORDS = tuple(word for word in INPUT_WORDS if word != "where") + (
    "hoohaha",
)


class MiniTokenizer:
    WORDS = INPUT_WORDS
    INPUT_WORDS = ("<unk>", *WORDS)
    OUTPUT_WORDS = ("<unk>", *OUTPUT_VOCAB_WORDS)
    SPECIAL = ("<pad>", "<eos>", "<reply>")
    TOKENS = (
        *SPECIAL,
        *(f"input:{word}" for word in INPUT_WORDS),
        *(f"output:{word}" for word in OUTPUT_WORDS),
    )

    def __init__(self):
        self.token_to_id = {token: i for i, token in enumerate(self.TOKENS)}

    def encode(self, text):
        return [
            self.token_to_id[f"input:{token if token in self.WORDS else '<unk>'}"]
            for token in re.findall(r"[a-z]+|[^\w\s]", text.lower())
        ]

    def encode_output(self, text):
        return [
            self.token_to_id[f"output:{token if token in self.OUTPUT_WORDS else '<unk>'}"]
            for token in re.findall(r"[a-z]+|[^\w\s]", text.lower())
        ]

    def decode(self, token_ids):
        words = [
            self.TOKENS[token_id].removeprefix("output:")
            for token_id in token_ids
            if self.TOKENS[token_id].startswith("output:")
            and self.TOKENS[token_id] != "output:<unk>"
        ]
        return re.sub(r"\s+([.!?,])", r"\1", " ".join(words))


class MiniBigramModel:
    def __init__(self, tokenizer, weights=None, max_context_tokens=None):
        self.tokenizer = tokenizer
        size = len(tokenizer.TOKENS)
        self.weights = (
            weights if weights is not None else [[0.0] * size for _ in range(size)]
        )
        if len(self.weights) != size or any(len(row) != size for row in self.weights):
            raise ValueError("Checkpoint dimensions do not match the mini vocabulary")
        self.max_context_tokens = max_context_tokens

    def train(self, pairs, epochs=100, learning_rate=0.1):
        reply = self.tokenizer.token_to_id["<reply>"]
        eos = self.tokenizer.token_to_id["<eos>"]
        examples = []
        self.max_context_tokens = 0
        for question, answer in pairs:
            question_ids = self.tokenizer.encode(question)
            answer_ids = self.tokenizer.encode_output(answer)
            if not question_ids or not answer_ids:
                raise ValueError(
                    "Each training pair must have a non-empty question and answer"
                )
            self.max_context_tokens = max(
                self.max_context_tokens, len(question_ids) + len(answer_ids) + 2
            )
            examples.append((question_ids, answer_ids))
        if not examples:
            raise ValueError("Training data must contain at least one Q/A pair")

        for _ in range(epochs):
            for question_ids, answer_ids in examples:
                history = list(question_ids)
                response = [reply, *answer_ids, eos]
                for target in response:
                    self._train_context(
                        history[-self.max_context_tokens:], target, learning_rate
                    )
                    history.append(target)

    def _context_logits(self, context_ids):
        return [
            sum(self.weights[token_id][output_id] for token_id in context_ids)
            / len(context_ids)
            for output_id in range(len(self.tokenizer.TOKENS))
        ]

    def _train_context(self, context_ids, target, learning_rate):
        logits = self._context_logits(context_ids)
        peak = max(logits)
        exp_logits = [math.exp(value - peak) for value in logits]
        total = sum(exp_logits)
        scale = learning_rate / len(context_ids)
        for context_id in context_ids:
            row = self.weights[context_id]
            for token_id, value in enumerate(exp_logits):
                probability = value / total
                row[token_id] -= scale * (probability - (token_id == target))

    def _top_k_candidates(self, logits):
        return sorted(
            range(len(logits)), key=logits.__getitem__, reverse=True
        )[:TOP_K]

    def _sample_next(self, logits, rng):
        candidates = self._top_k_candidates(logits)
        peak = max(logits[token_id] for token_id in candidates)
        probabilities = [
            math.exp(logits[token_id] - peak) for token_id in candidates
        ]
        return rng.choices(candidates, weights=probabilities, k=1)[0]

    def generate(self, question="", max_new_tokens=None, seed=None):
        if not question.strip():
            raise ValueError("A current question is required")
        if self.max_context_tokens is None:
            raise ValueError("Model has no trained context window")
        rng = random.Random(seed)
        token_ids = []
        question_ids = self.tokenizer.encode(question) or [
            self.tokenizer.token_to_id["input:<unk>"]
        ]
        max_question_tokens = max(1, self.max_context_tokens - 3)
        question_ids = question_ids[-max_question_tokens:]
        if max_new_tokens is None:
            max_new_tokens = self.max_context_tokens - len(question_ids)
        history = list(question_ids)
        reply = self.tokenizer.token_to_id["<reply>"]
        eos = self.tokenizer.token_to_id["<eos>"]
        for _ in range(max_new_tokens):
            logits = self._context_logits(history[-self.max_context_tokens:])
            token_id = self._sample_next(logits, rng)
            if token_id == eos:
                break
            history.append(token_id)
            if token_id != reply:
                token_ids.append(token_id)
        return self.tokenizer.decode(token_ids)

    def save(self, path=MODEL_PATH):
        data = {
            "tokens": self.tokenizer.TOKENS,
            "weights": self.weights,
            "max_context_tokens": self.max_context_tokens,
        }
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    @classmethod
    def load(cls, path=MODEL_PATH):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if tuple(data["tokens"]) != MiniTokenizer.TOKENS:
            raise ValueError("Checkpoint vocabulary does not match the mini tokenizer")
        return cls(
            MiniTokenizer(), data["weights"], data["max_context_tokens"]
        )


def load_pairs(path=CORPUS_PATH):
    pairs = []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        fields = line.split("|")
        if len(fields) != 2:
            raise ValueError(f"{path}:{line_number}: expected question|answer")
        pairs.append((fields[0], fields[1]))
    return pairs


def benchmark(model, pairs, iterations=100, top_k_iterations=20000):
    if not pairs:
        raise ValueError("Benchmark requires at least one Q/A pair")
    if iterations < 1 or top_k_iterations < 1:
        raise ValueError("Benchmark iteration counts must be positive")

    for question, _ in pairs[:10]:
        model.generate(question, seed=0)

    generated_tokens = 0
    started = perf_counter()
    for _ in range(iterations):
        for question, _ in pairs:
            output = model.generate(question, seed=0)
            generated_tokens += len(model.tokenizer.encode_output(output))
    generation_seconds = perf_counter() - started

    question_ids = model.tokenizer.encode(pairs[0][0])
    logits = model._context_logits(question_ids)
    rng = random.Random(0)
    started = perf_counter()
    for _ in range(top_k_iterations):
        model._top_k_candidates(logits)
    top_k_selection_seconds = perf_counter() - started

    started = perf_counter()
    for _ in range(top_k_iterations):
        model._sample_next(logits, rng)
    top_k_sampler_seconds = perf_counter() - started
    return {
        "generated_tokens": generated_tokens,
        "generation_seconds": generation_seconds,
        "tokens_per_second": generated_tokens / generation_seconds,
        "top_k_iterations": top_k_iterations,
        "top_k_selection_seconds": top_k_selection_seconds,
        "top_k_selection_ms_per_step": (
            1000 * top_k_selection_seconds / top_k_iterations
        ),
        "top_k_selection_steps_per_second": (
            top_k_iterations / top_k_selection_seconds
        ),
        "top_k_sampler_seconds": top_k_sampler_seconds,
        "top_k_steps_per_second": top_k_iterations / top_k_sampler_seconds,
        "max_context_tokens": model.max_context_tokens,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("train", help="train and save the isolated mini model")
    chat = commands.add_parser("chat", help="generate one stateless greeting")
    chat.add_argument("question")
    chat.add_argument("--seed", type=int)
    bench = commands.add_parser(
        "benchmark", help="measure fixed top-k and generation throughput"
    )
    bench.add_argument("--iterations", type=int, default=100)
    bench.add_argument("--top-k-iterations", type=int, default=20000)
    args = parser.parse_args()

    if args.command == "train":
        model = MiniBigramModel(MiniTokenizer())
        pairs = load_pairs()
        model.train(pairs)
        model.save()
        print(
            f"Saved {len(model.tokenizer.TOKENS)}-token model "
            f"(context={model.max_context_tokens}) to {MODEL_PATH}"
        )
    elif args.command == "chat":
        print(MiniBigramModel.load().generate(args.question, seed=args.seed))
    else:
        result = benchmark(
            MiniBigramModel.load(),
            load_pairs(),
            iterations=args.iterations,
            top_k_iterations=args.top_k_iterations,
        )
        print(f"top_k={TOP_K}; context={result['max_context_tokens']} tokens")
        print(
            f"top-15 selection only: "
            f"{result['top_k_selection_ms_per_step']:.6f} ms/step "
            f"({result['top_k_selection_steps_per_second']:.0f} rankings/s)"
        )
        print(
            f"top-k sampler: {result['top_k_steps_per_second']:.0f} steps/s "
            f"({1000 * result['top_k_sampler_seconds'] / result['top_k_iterations']:.3f} ms/step)"
        )
        print(
            f"generation: {result['tokens_per_second']:.0f} tokens/s "
            f"({result['generated_tokens']} tokens in "
            f"{result['generation_seconds']:.3f}s)"
        )


if __name__ == "__main__":
    main()
