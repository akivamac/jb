# Generation Brief Template (Low-Reasoning)

Use this template for a narrow candidate-generation task. Keep it small and factual. Follow `data/experts/BRIEF_WRITING_STANDARDS.md`.

```text
Create exactly [N] [expert] training [pairs/examples] about [one narrow topic].

## Purpose and scope
- Teach: [specific behavior/pattern].
- In scope: [short list].
- Out of scope: [short list].

## Audience and level
- For: [who]. Assumes: [basic knowledge].

## Deliverable and format
- Count: exactly [N] complete pairs in this batch (batch [X] of [Y], pairs [start]-[end] of [total]).
- Format: `User: ...` and `Joe: ...` lines only. No blank lines. Newline separators only.
- Structure: [one-turn only / or explicit multi-turn rule]. Each multi-turn turn counts as one pair.
- Line limits: question <= 5 lines; answer <= 11 lines (15 max only when genuinely needed). Keep multi-turn answers shorter.
- Batch limit: at most 300 pairs per append; this batch must not exceed that limit.
- Output only the requested corpus lines for this batch.

## Quality requirements
- Correct, relevant, self-contained, direct answers; meaningful variety; no duplicates/filler.
- No invented facts, APIs, execution results, or unsupported claims.
- Joe ends every response with a brief, relevant follow-up question.
- All `User:` and `train:` targets have complete, balanced markup/syntax. No unclosed fences/delimiters/tags/quotes in targets.

## Constraints
- [Version/environment/safety/factual constraints, if any.]
- Use `prev:`/`train:` only when prior context materially helps; only `train:` pairs count toward [N]. Keep `prev:` context minimal.
- Candidates are staged in `data/experts/<expert>/dirty-data.txt`, reviewed, then merged only after approval. No direct writes to `*_train.txt`.

## Positive examples (2-3)
User: [short example]
Joe: [short correct answer ending with a brief follow-up question]

## Avoid
- [Common wrong pattern 1]
- [Common wrong pattern 2]
- [Vague/off-topic/invented content]
```

## Notes for the requester
- Fill every bracket before generation.
- For low-reasoning models, prefer 25-50 pairs per batch and one narrow pattern.
- Provide a tiny format sample from the target expert when helpful; do not provide large unrelated context.
