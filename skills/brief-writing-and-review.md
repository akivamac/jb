# Brief Writing and Review

## When to use
Before creating candidates from a new or materially revised brief in `data/experts/<expert>/training_briefs/`.

## Steps
1. Pick one expert and one narrow, coherent topic. Follow `data/experts/BRIEF_WRITING_STANDARDS.md`; use `data/experts/GENERATION_BRIEF_TEMPLATE.md` for low-reasoning generation and inspect existing briefs in the same expert for local format.
2. Start with one exact line: `Create exactly [N] [expert] training pairs about [topic].` Keep counts parser-visible: `parse_target_pairs` expects `Create exactly N ... pairs` with at most three word/identifier tokens between `N` and `pairs`; block quotas use `N correction blocks` / `N multi-turn blocks` (digits or one..twenty/thirty/forty).
3. Include concise sections for purpose/scope (in and out), audience/level, deliverable/format, quality requirements, and constraints/safety. Define one pair as one `User:` turn plus its `Joe:` reply; state `User:`/`Joe:` format, one blank line between blocks, no blank lines inside blocks, batch limit `<=300` pairs, line targets (question `<=5`, answer `<=11`, max `15` only when needed), balanced markup, and a brief relevant follow-up question ending every `Joe:` answer.
4. Add depth within scope: specify concrete subtopics and overlapping coverage quotas as subsets of the total (never extra pairs); vary phrasing, tone, and cases (for example casual lowercase/unpunctuated vs capitalized/punctuated prompts, concrete examples, follow-ups). Require meaningful variety, not repeated paraphrases or filler.
5. For multi-turn/context blocks, state exact block counts and shapes. Only `train:` pairs count; `prev:` is context only. Correction blocks use exactly 2 `train:` pairs; general multi-turn blocks use 1, 3, or 4 pairs (not 2 when quotas are used). Require standalone `prev:`/`train:` markers and use this format only when prior dialogue materially helps.
6. State checkable safety/factual limits: no invented APIs, libraries, facts, versions, outputs, or test results; respect stated environment/version; avoid secrets, private data, destructive advice; add topic-specific safety or crisis guidance where needed.
7. Save only instructions in the brief; never include candidate pairs, review verdicts, or training data. Note the mandatory pipeline (`dirty-data.txt` -> agent review -> merge) and that the brief never authorizes bypassing it.
8. **Mandatory independent agent brief review before generation:** have an agent review the saved brief for expert fit, scope, counts/quotas, format, safety/factual constraints, and conflicts with `BRIEF_WRITING_STANDARDS.md`. Fix confirmed errors or ambiguities and recheck before generating. This brief review is separate from, and does not replace, candidate-data review.
9. Validate the brief text manually (first-line count, quota wording, scope, no candidate pairs) and confirm the expert folder/brief path is correct; there is no separate brief-validator script. Keep a brief review note in your report, not as candidate data.

## Good points
- Narrow, checkable patterns with explicit counts and block shapes generate cleaner candidates.
- Overlapping coverage quotas plus varied phrasing/tone deepen coverage without inflating total pairs or inviting paraphrase padding.
- Fixing the brief before generation prevents repeated review failures and wasted Qwen runs.

## Do not do this
- Do not generate from an unreviewed brief or skip re-review after a material edit.
- Do not use vague counts ("large set"), mix experts/topics, or request more than 300 pairs in one append.
- Do not use scripts to invent training questions or answers, or put candidate pairs/verdicts in the brief.
- Do not confuse brief review with the required independent review of cleaned candidate data.
