# Low-Reasoning Generation Kit

Use this skill when generating candidate training data with a low-reasoning model (for example Qwen4-35B-A3B through the OpenCode/lemonade route). The goal is small, correct candidate batches that pass the normal review pipeline.

## Purpose
- Produce narrow candidate `User:`/`Joe:` pairs for one expert and one topic pattern.
- Optimize for checkability, not creativity. One pattern per batch.
- Output is candidate data only. It must go through the dirty-data review pipeline before any training file is touched.

## When this fits
- Good: rule-based syntax/format fixes, small API usage patterns, short debugging explanations, guided Markdown/code formatting.
- Bad: broad "cover Python", open-ended design advice, mixed topics, long multi-step reasoning tasks.

## Required inputs (minimum context bundle)
Provide only these items, in this order:
1. **Filled brief** based on `data/experts/GENERATION_BRIEF_TEMPLATE.md` (aligned with `data/experts/BRIEF_WRITING_STANDARDS.md`).
2. **2-3 positive examples** in exact target format (short, same pattern as the batch).
3. **2-3 negative/avoid examples** (short; show the mistake and why to avoid it).
4. **Tiny format sample** from the target expert (2-5 existing approved-format pairs) only when style/format is unclear.
5. **Batch instruction**: "Generate only batch X of Y: pairs START-END of TOTAL. Stop after this batch."

Do not include: whole repo, long docs, unrelated code, full corpora/logs, secrets, `.env.local`, or `data/api_key`.

## Prompt assembly rules (for low-reasoning models)
- Keep the brief self-contained; the model should not need to infer missing rules.
- Use one narrow pattern per batch. Split mixed patterns into separate batches/briefs.
- Put hard rules before examples. Use bullets and numbers, not long prose.
- Repeat the exact output shape near the end of the brief.
- Prefer 25-50 pairs per batch. Use 10-20 if the model drifts or makes format errors.
- Never ask for "as many as you can" or broad coverage.

## Format rules (must match repo/corpus)
- Corpus format is `User: ...` then `Joe: ...` lines.
- Separate complete blocks with one blank line. **No blank lines inside a block** (including inside code fences or multi-line answers). A blank line ends the block.
- For `prev:`/`train:` context blocks: use standalone `prev:` and `train:` lines inside one block; keep `prev:` minimal; only `train:` pairs count as deliverable pairs.
- Keep quotes/brackets/fences/tags balanced in `User:` and `train:` targets. Unclosed syntax is allowed only in explicitly marked `prev:` context when the task is to correct it.
- Every `Joe:` answer ends with a brief, relevant follow-up question.
- Output only corpus blocks: no preamble, no commentary, no numbering, no markdown headings, no outer code fence.

Exact shape (two blocks separated by one blank line):
```text
User: Why does `print("hello')` fail?
Joe: The string starts with a double quote but ends with a single quote, so Python cannot match the delimiters. Use matching quotes, like `print("hello")`. What broken line are you looking at?

User: What is wrong with `print("hi"`?
Joe: It is missing the closing parenthesis and has an unclosed string. The fixed line is `print("hi")`. Do you want another example with brackets?
```

## Batching and size limits
- Hard cap: at most 300 complete pairs per append/batch.
- Default for low-reasoning: 25-50 pairs per batch; 10-20 for fragile formats (multi-line code, corrections).
- Count complete `User:`/`Joe:` pairs, not text lines. Each multi-turn turn counts as one pair.
- Prefer one-turn pairs. Use multi-turn only when requested; max 4 turns per multi-turn block and shorter answers.
- Target: question <= 5 lines, answer <= 11 lines (15 max only when genuinely needed).

## Pre-flight checklist (before generation)
- [ ] Brief first line names expert, exact count, content type, and one narrow topic.
- [ ] Scope is one pattern; out-of-scope items are listed.
- [ ] Batch size/count/range are explicit.
- [ ] Format rules include "blank line separates blocks; no blank lines inside blocks".
- [ ] 2-3 positive and 2-3 avoid examples are included.
- [ ] Constraints say "no invented APIs/facts/outputs" and "end with brief follow-up question".
- [ ] Output target is `data/experts/<expert>/dirty-data.txt` (review required), not `*_train.txt`.

## Run the generator
- OpenCode route (OpenCode holds the provider key/auth): `python3 generate_dirty_data.py --transport opencode --model lemonade/Qwen4-35B-A3B --brief <brief.md> --max-workers 1`
- Direct API mode (no `opencode run`): `python3 generate_dirty_data.py --transport openai --base-url "https://<host>/v1" --model "<model-id>" --brief <brief.md> --max-workers 1`
- Or set `OPENCODE_MODEL`, `OPENCODE_TRANSPORT`, and route-specific settings in `.env.local` (do not inspect/print it).
- Use `--dry-run` to preview selection only. For Qwen, keep `--max-workers 1` and let the Qwen auto-cap apply (target/hard lines `40/60`, token caps); pass explicit `--target-lines`/`--hard-lines` only intentionally to override it.
- Run one Qwen model instance at a time: check for existing generator/review/OpenCode `dirty-data` runs first (`pgrep -af ...`); the Qwen server rejects multiple model loads. Run draft generation/review in the background so it does not block the main conversation. Rerun the same command to resume from `dirty-data.progress.json`; the full flow is in `skills/data-pipeline-operations.md`.

## Quality checks (before staging/review)
- **Format**: valid `User:`/`Joe:` blocks; no blank lines inside blocks; no missing `Joe:`; block separator is one blank line.
- **Count**: exact requested pair count for this batch.
- **Scope**: every pair matches the requested pattern; no drift.
- **Correctness**: technically correct for stated language/version/context; no invented APIs, outputs, or facts.
- **Completeness**: balanced quotes/brackets/fences/tags in `User:` and `train:`; no truncated answers.
- **Variety**: meaningfully different cases, not paraphrases of the same example.
- **Pipeline**: candidates staged in `data/experts/<expert>/dirty-data.txt`; reviewed before any merge into `*_train.txt`.

## Good example use case
Simple Python syntax-fix pattern:
- Topic: missing closing quote/bracket/parenthesis in one-line Python snippets.
- Why it fits: narrow, rule-based, easy to verify.
- Positive pattern: user shows broken snippet and asks what's wrong; Joe names the missing symbol, shows the fixed line, gives one short rule, ends with a brief follow-up question.
- Avoid in same batch: algorithms, library trivia, style debates, multi-file projects.

## Do not do this
- Do not give the model the whole repo or large unrelated context.
- Do not use vague asks ("make some Python data", "cover everything", "be creative").
- Do not mix topics/formats/difficulty in one batch.
- Do not ask for huge one-shot outputs.
- Do not invent facts, APIs, execution results, or "tested" claims.
- Do not write unreviewed candidates directly to `*_train.txt`.
- Do not use scripts to invent training questions or answers.
- Do not include secrets or inspect `.env.local` / `data/api_key`.
