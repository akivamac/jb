#!/usr/bin/env python3
"""Interactive, stateless terminal chat for Mini Joe."""

import random
import sys

from mini_model import MiniBigramModel


def stream_reply(model, question, emit, seed=None):
    if not question.strip():
        raise ValueError("A current question is required")
    if model.max_context_tokens is None:
        raise ValueError("Model has no trained context window")

    tokenizer = model.tokenizer
    history = tokenizer.encode(question) or [
        tokenizer.token_to_id["input:<unk>"]
    ]
    max_question_tokens = max(1, model.max_context_tokens - 3)
    history = history[-max_question_tokens:]
    max_new_tokens = model.max_context_tokens - len(history)
    reply = tokenizer.token_to_id["<reply>"]
    eos = tokenizer.token_to_id["<eos>"]
    rng = random.Random(seed)
    output_ids = []

    for _ in range(max_new_tokens):
        context = history[-model.max_context_tokens:]
        logits = model._context_logits(context)
        token_id = model._sample_next(logits, rng)
        if token_id == eos:
            break
        history.append(token_id)
        if token_id == reply:
            continue
        piece = tokenizer.decode([token_id])
        if piece:
            emit((" " if output_ids else "") + piece)
            output_ids.append(token_id)

    return tokenizer.decode(output_ids)


def main():
    model = MiniBigramModel.load()
    print(
        "Mini Joe is ready. Each turn uses only its current question; "
        "type /quit to exit."
    )

    def emit(text):
        sys.stdout.write(text)
        sys.stdout.flush()

    while True:
        try:
            question = input("You: ")
        except EOFError:
            print()
            return
        if question.strip().lower() in {"/quit", "/exit"}:
            return
        if not question.strip():
            continue

        print("Mini Joe: ", end="", flush=True)
        stream_reply(model, question, emit)
        print()


if __name__ == "__main__":
    main()
