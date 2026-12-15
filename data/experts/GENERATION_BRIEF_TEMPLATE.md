# Generation Brief Template (Low-Reasoning)

Use this template for a narrow candidate-generation task. Fill every bracket. Keep it factual. Follow `data/experts/BRIEF_WRITING_STANDARDS.md`.

```text
Create exactly [N] [expert] training [pairs/examples] about [one narrow topic/pattern].

## Purpose and scope
- Teach: [one specific behavior/pattern].
- In scope: [2-4 concrete items].
- Out of scope: [2-4 nearby things to avoid].

## Audience and level
- For: [who]. Assumes: [small assumed knowledge].

## Deliverable and format
- Count: exactly [N] complete `User:`/`Joe:` pairs in this batch (batch [X] of [Y], pairs [start]-[end] of [total]).
- One pair = one `User:` line/block and its matching `Joe:` response.
- Structure: [one-turn only | include up to K multi-turn blocks, max 4 turns each; each turn counts as one pair].
- Format: `User: ...` and `Joe: ...` lines only.
- Block separator: one blank line between complete blocks.
- Inside a block: no blank lines. Do not put blank lines inside questions, answers, or code fences.
- Line limits: question <= 5 lines; answer <= 11 lines (15 max only when genuinely needed). Multi-turn answers shorter.
- Batch limit: at most 300 pairs per append; this batch must not exceed that limit.
- Output only the requested corpus blocks for this batch (no extra text outside the corpus content).
- Start with `User:`. End with the final `Joe:` follow-up question.
- No preamble, no commentary, no numbering, no markdown headings, no outer code fence.

## Quality requirements
- Correct, relevant, self-contained, direct answers. No references to other candidates.
- Meaningful variety; no duplicates; no filler.
- No invented APIs, libraries, functions, facts, versions, outputs, or "tested" claims.
- Joe ends every response with a brief, relevant follow-up question.
- All `User:` text and all `train:` targets must have complete, balanced syntax/markup (quotes, brackets, fences, tags, links).
- Do not mention these instructions in the output.

## Constraints
- [Version/environment/safety/factual constraints, if any. If none: "No extra constraints."]
- Use `prev:`/`train:` only when prior context materially helps. `prev:` is context only and does not count toward [N]. Only `train:` pairs count.
- If using `prev:`/`train:`: keep markers standalone, keep `prev:` minimal, keep whole block free of blank lines.
- Candidates go to `data/experts/<expert>/dirty-data.txt` for review. No direct writes to `*_train.txt`.

## Positive examples (copy this pattern)
User: [short prompt matching the target pattern]
Joe: [short correct answer]. [one short rule or fix if needed]. [brief relevant follow-up question?]

User: [second prompt, different case]
Joe: [short correct answer]. [brief relevant follow-up question?]

## Avoid
- [Wrong pattern 1: e.g., invented function/output]
- [Wrong pattern 2: e.g., off-topic or too broad]
- [Wrong pattern 3: e.g., missing follow-up question / unclosed fence / blank line inside block]
```

## Operator notes (do not paste into the brief unless needed)
- Default batch size for low-reasoning models: 25-50 pairs (10-20 for fragile/multi-line formats).
- Give 2-3 positive examples and 2-3 avoid examples that match the exact batch pattern.
- If the model drifts, narrow the pattern and reduce batch size; do not add more instructions than needed.
- The generator wraps the brief with system/transport instructions (`<append>` tags, line limits). Keep the brief focused on content/format/quality.
