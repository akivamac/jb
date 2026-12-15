# Low-Reasoning Generation Kit

Use this skill when generating candidate training data with a low-reasoning model (for example, a smaller or fast model used through an API). The goal is to get narrow, correct candidates that can pass the normal review pipeline.

## Purpose
- Produce small batches of candidate `User:`/`Joe:` pairs for one expert and one narrow topic.
- Prefer simple, checkable patterns over broad or creative tasks.
- Output is candidate data only; it must go through the mandatory dirty-data review pipeline before any training file is touched.

## Required inputs (minimum useful context)
Provide only what the model needs:
- **Target expert** name (e.g., `python`).
- **Exact topic/scope** (one narrow behavior or pattern).
- **Exact deliverable**: count of complete pairs, what counts as one pair, and any multi-turn split.
- **Output format**: `User: ...` / `Joe: ...`, no blank lines, separators as newline only.
- **Constraints**: audience/level, line limits, factual/safety limits, "do not guess" rules.
- **2-3 concrete positive examples** in the target format (short).
- **2-3 negative examples / avoid list** (what not to produce).

If the topic depends on existing style, include a tiny sample of approved-format lines from that expert (a few pairs max), not whole training files.

## Standard file bundle to provide
Give the generator a small bundle, not the repo:
1. **Filled generation brief** (use `data/experts/GENERATION_BRIEF_TEMPLATE.md`, aligned with `data/experts/BRIEF_WRITING_STANDARDS.md`).
2. **Format sample**: 2-5 existing approved-format pairs from the target expert (or a minimal synthetic sample if none are safe to share).
3. **Topic constraints note** (only if needed): short facts/rules the model must follow.
4. **This task's batch instruction**: "Generate only batch N of M, pairs X-Y, and stop."

Do not include unrelated code, full logs, whole corpora, secrets, or `.env.local` / `data/api_key`.

## Brief structure rules (low-reasoning friendly)
- Start with the required first line from `BRIEF_WRITING_STANDARDS.md`: expert, exact count, content type, topic.
- Keep one topic per brief/batch. Split mixed topics into separate briefs.
- Use short, checkable rules. Prefer bullets over paragraphs.
- State what is in scope and out of scope.
- Define the exact output shape (one-turn only, or explicit multi-turn rules). For low-reasoning generation, prefer one-turn pairs unless multi-turn is required.
- Set hard limits: max pairs per batch, max question/answer lines, no blank lines.
- Require complete markup/syntax in `User:` and `train:` targets.
- For `prev:`/`train:` blocks, state explicitly that only `train:` pairs count and `prev:` is context only.
- Require every answer to end with a brief, relevant follow-up question (project convention).

## Batching and size limits
- Generate at most 300 complete pairs per append/batch; smaller is better for low-reasoning models (e.g., 25-50 pairs).
- Split large requests into numbered batches with explicit ranges (e.g., 1-50, 51-100).
- Count complete `User:`/`Joe:` pairs, not text lines. Each multi-turn turn counts as one pair.
- Keep questions <= 5 lines and answers <= 11 lines where practical; 15 max for a genuinely long answer.
- No blank lines in candidate content.
- If quality drops, stop and reduce batch size or narrow scope; do not push through with sloppy output.

## Quality checks (before staging/review)
- **Format**: every block is valid `User:` / `Joe:` dialogue; no blank lines; no missing `Joe:` response.
- **Count**: pair count matches the requested batch exactly.
- **Scope**: every pair teaches the requested topic; no off-topic drift.
- **Correctness**: answers are technically correct for the stated language/version/context; no invented APIs, outputs, or facts.
- **Completeness**: quotes/brackets/fences/tags are balanced in `User:` and `train:` targets; no truncated answers.
- **Variety**: meaningful variation, not repetitive paraphrases.
- **Safety/pipeline**: candidates are written to `data/experts/<expert>/dirty-data.txt` for review; no direct write to `*_train.txt`.

## Example use case (good fit)
Simple Python expert syntax patterns:
- Topic: closing opened quotes/brackets/strings and basic Python formatting rules.
- Why it fits: narrow, rule-based, easy to verify, low ambiguity.
- Positive example shape: user shows a broken snippet (`print("hi`) and asks what is wrong; Joe explains the missing quote/bracket, shows the fixed line, gives one short rule, and ends with a brief follow-up question.
- Negative: do not ask for complex algorithms, library trivia, or subjective style debates in the same batch.

## Do not do this
- Do not give too much context (whole repo, long docs, many unrelated examples). It overwhelms low-reasoning models and causes drift.
- Do not use vague asks ("make some Python data", "be creative", "cover everything"). Give one narrow target.
- Do not invent facts, APIs, outputs, benchmarks, or "tested" results. If uncertain, the brief must require an explicit uncertainty/caveat pattern.
- Do not bypass the dirty-data review pipeline. AI/human-created candidates go to `data/experts/<expert>/dirty-data.txt`, are cleaned/reviewed, then only approved blocks may be merged into `*_train.txt`.
- Do not write unreviewed candidates directly to `*_train.txt`.
- Do not use scripts to invent training questions or answers.
- Do not mix multiple topics, formats, or difficulty levels in one small batch.
- Do not ask for huge one-shot outputs; split into batches.
- Do not include secrets or inspect `.env.local` / `data/api_key`.
