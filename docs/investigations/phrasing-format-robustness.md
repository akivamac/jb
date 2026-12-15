# Phrasing / Format Robustness (Issue #10) — Investigation Note

## Problem summary

Issue #10 asks for better robustness to varied user phrasings and better teaching of output format (example: fenced code blocks), without over-deepening low-priority topics.

Today the experts are small, format-sensitive models trained on `User:`/`Joe:` corpora. Robustness risk is mainly data-shape risk:

- **Phrasing robustness:** if training questions use narrow templates, the model can memorize surface forms and fail on paraphrases, reordered wording, shorter/longer requests, or casual phrasing with the same intent.
- **Format robustness:** if only some answers demonstrate a format (code fences, lists, steps), the model may answer correctly but miss the requested structure, or emit malformed structure.
- **Depth control:** adding many deep examples for a low-priority or narrow topic can consume limited corpus/parameter budget and displace core behaviors. Priority/order already exists in config (`data/experts.json` has `priority` per expert), so data growth should respect scope.

This note is investigation-only (no code/data changes).

## Current data / eval behavior

### Corpus format and training signal

- Training corpora are plain text files at `data/experts/<name>/<name>_train.txt` (README "File groups"). Blocks are blank-line delimited `User:` / `Joe:` turns.
- `training/corpus.py` parses blocks and encodes training tokens (`_split_blocks`, `encode_training_data`). 
  - Legacy blocks (no markers): every token is loss-bearing (`mask` all 1s).
  - Context-only blocks: standalone `prev:` then `train:` markers are allowed; `prev:` and marker/prefix tokens get mask 0, only `train:` tokens get mask 1 (`corpus.py:24-97`). Mixed legacy/context blocks are supported; separators adjacent to context blocks are masked out (`corpus.py:86-93`).
- `training/test_corpus.py` covers the masking/marker contract (context-only loss mask, mixed blocks, malformed marker rejection).
- `training/train_expert.py` loads raw text, encodes with `encode_training_data`, and trains on random contiguous slices (`train_expert.py:270-447`). It does not do paraphrase augmentation, format normalization, or format-aware loss. Conversation grouping is optional for multi-turn block windows (`detect_conversation_format`, `build_conversation_groups`, `train_expert.py:120-159`, `306-319`).
- Sampling uses random start positions over the full token stream (`x_batch`/`y_batch` slices, `train_expert.py:431-447`); `batch_mask` is applied only when context-only markers are present.

### Real serving format

- `server.py` builds prompts as `User: ...` / `Joe:` with sliding history budgeted by model seq len (`build_prompt`, `server.py:69+`; generation stops on `\nUser:` / `\nJoe:` in the streaming path). This means training format and stop markers must match serving format.
- The training dashboard test chat uses the same `User:`/`Joe:` prompt shape (`training_server.py:build_test_prompt` 1358-1366, `build_prompt` 248-297, generation stops on `\nUser:`/`\nJoe:` 1489-1524).

### Current evaluation / test-suite behavior

- Dashboard API exposes test suite (`GET /api/test`, `/api/test-stream`) and persisted eval history (`/api/evals`) (`training_server.py:1506-1533`, `2542+`).
- Suite config comes from `data/experts.json` per expert (`suite.n_questions`, `suite.pass_pct`; default 30/70) via `suite_config_for` (`training_server.py:192-208`). Current experts all use `n_questions=30`, `pass_pct=70` (`data/experts.json`).
- QA source selection: `_load_qa_pairs(name)` prefers `data/experts/<name>/<name>_test.txt`, else falls back to `<name>_train.txt` (`training_server.py:1368-1409`). It parses `User:`/`Joe:` turns, keeps preceding turns in the same blank-line-delimited block as history, and returns `(history, question, expected)`.
- In this workspace there are currently no `*_test.txt` files under `data/experts/*/` (only `*_train.txt` files were present during investigation). That means suites normally evaluate against training-file questions (in-distribution / seen data), not held-out paraphrases.
- Prompt for each suite item: `build_prompt(history, question, window=..., seq_len=model.T)` when history exists, else `build_test_prompt` (`training_server.py:2376`, `2479`). History window default is 4 in handlers.
- Generation defaults are sampling-oriented: temperature `1.0`, `top_k=40`, `max_new=150` (`test_generation_options`, `training_server.py:1594-1617`; handlers pass those defaults). Greedy is only used when temperature is exactly 0.
- Scoring is keyword overlap, not exact/semantic/format grading: `_keyword_match` lowercases, strips punctuation, removes a fixed stopword list, then passes when overlap >= 50% of expected keywords (`training_server.py:1323-1336`). It returns true on exact string match first.
- The suite records per-question `question/expected/actual/correct/history_turns` in the response, but persists only aggregate result (`ts, seed, correct, total, accuracy, source`) to `data/_eval/<name>.json` (`training_server.py:2409-2421`, `2527-2540`). There is no stored paraphrase category, format pass/fail, or per-item diff history.
- There is no automated check for Markdown/code-fence validity, requested format adherence, or "same intent, different phrasing" coverage.

### Observed corpus signals (small sample)

- `data/experts/greeting/greeting_train.txt` is mostly short canonical greeting Q/A pairs.
- `data/experts/coding/coding_train.txt` contains mostly direct definitional Q/A near the top; fenced code blocks do appear later in the file (e.g. fenced Python examples around lines ~8062+). `python` also contains fenced blocks. This suggests format examples exist in some corpora, but coverage is not measured and may be uneven.
- Expert sizes vary (~4.9k to ~16.2k lines in current train files), so adding depth indiscriminately has real opportunity cost.

## Recommended data strategy

### 1) Varied phrasings (intent-preserving)

Use controlled paraphrase families, not random near-duplicates:

- For each target intent/behavior, keep one canonical form plus a small set of natural variants (short, polite, casual, indirect, different word order, "how do I..." vs "what's the way to...").
- Keep the answer semantically consistent with the expert's scope and voice; vary question phrasing more than answer meaning.
- Include occasional noisy-but-clear user phrasing (minor casing/punctuation/colloquial wording) only when the intended meaning stays unambiguous.
- Prefer meaningful diversity over volume. Do not add repetitive paraphrases just to hit a count (also required by brief standards).
- For multi-turn robustness, vary follow-up phrasing in later turns ("can you show that again?", "same thing but shorter", "what about in Python?") while keeping blocks <= 4 turns and answers shorter.

Suggested micro-pattern per intent (smallest useful unit):

1. canonical question
2. paraphrase (different syntax)
3. paraphrase (casual/indirect)
4. optional format-constrained variant ("show as a code block" / "give steps")

For low-priority experts, cap this to the core intents only.

### 2) Format-teaching examples

Teach format explicitly and narrowly:

- Add examples where the user asks for a format and the answer demonstrates it correctly: fenced code block, short bullet list, numbered steps, or "code then one-line explanation".
- Keep formatting well-formed: balanced triple backticks, complete Markdown delimiters, no blank lines inside candidate content (blank line separates corpus blocks). This matches existing brief/corpus constraints.
- Include "format + content" pairs where format is necessary (code example) and pairs where plain text is better, so the model learns when format is appropriate.
- Use `prev:`/`train:` only for repair/context cases that materially help (example shape: `prev:` shows an earlier malformed/incomplete exchange; `train:` gives the corrected, well-formed answer). Do not force apology/repair patterns into unrelated topics. Only `train:` pairs count toward deliverable totals.
- For code-block teaching, keep examples short and self-contained; prefer one concept per answer to avoid deep detours.

### 3) Depth control (avoid over-deepening low-priority topics)

- Define scope by expert responsibility first; do not add advanced subtopics to an expert outside its job.
- Use priority as a budget signal (`data/experts.json` `priority`): higher-priority experts get broader paraphrase/format coverage first; low-priority experts get a small "core intents x few phrasings" set.
- Set a per-intent cap before authoring (example: max 4-6 examples per intent unless a gap is proven by eval failures).
- Prefer breadth of common phrasings/formats over deep rare edge cases. If a topic needs depth, split into a focused brief with explicit exclusions.
- Avoid adding long answers just to show format; keep code fences minimal and answers within brief line limits (target <=11 answer lines, <=15 only when genuinely needed).

## How to evaluate phrasing robustness

### A. Held-out paraphrase eval set (recommended)

- Create `data/experts/<name>/<name>_test.txt` with held-out QA pairs that are paraphrases/format variants of trained intents but not copied from train.
- Keep test data authored/reviewed as evaluation data; do not generate by script. (If promoted into training later, it must go through the mandatory dirty-data pipeline.)
- Include metadata in an adjacent note or naming convention outside the corpus format if needed; corpus itself must remain parseable by existing loader.
- Cover at least: canonical phrasing, paraphrase, casual phrasing, format-request phrasing ("show a Python example in a code block"), and one multi-turn follow-up where relevant.

### B. Use existing suite with controlled runs

- Run dashboard suite on the held-out test file (suite already prefers `*_test.txt`).
- Use a fixed seed for comparability. Also run a few seeds or temp=0/low-temp checks because default temp=1.0/top_k=40 makes results noisy (`training_server.py` test generation options/handlers).
- Record baseline before and after data changes using `/api/evals` history and the per-question response.

### C. Add format-specific scoring (next code change, not done here)

Current `_keyword_match` cannot tell whether format was correct. A small evaluator should additionally check:

- requested code block present when prompt asks for code (````...``` balanced)
- no unclosed fence in response
- optional language tag when requested (` ```python `)
- list/step structure when requested
- response still answers the question (keyword/semantic proxy)

This can be reported alongside keyword accuracy, not as a replacement.

### D. Regression slice

Maintain a tiny manual "robustness slice" per expert:

- 5-10 paraphrase prompts
- 3-5 format prompts
- 2-3 low-priority/out-of-scope guard prompts (to detect over-deepening/drift)

Track pass/fail per slice so improvements in phrasing/format do not come from overfitting one topic.

## Pipeline implications (must follow existing rules)

- **No direct training writes:** new candidate Q/A data (including paraphrases and format examples) goes to `data/experts/<name>/dirty-data.txt`, not `<name>_train.txt`.
- **No script-generated content:** scripts may only dedupe/clean/validate/audit/stage existing candidates. AI/human authors create candidates.
- **Review gate required:** cleaned candidates need agent review (`dirty-data.review.txt`, SHA-256, per-block verdicts). Second review only when requested (`review_v2` + `--require-v2`). Only accepted blocks merge into `*_train.txt`.
- **Brief first for non-trivial batches:** any substantial generation brief goes in `data/experts/<name>/training_briefs/` and must follow `data/experts/BRIEF_WRITING_STANDARDS.md` (exact count, scope, batch limits, line limits, no blank lines, well-formed markup, prev/train rules). Review the brief before using it.
- **Context-only rule:** if `prev:`/`train:` is used, only `train:` pairs count toward requested pair totals; `prev:` is context-only.
- **Eval data:** `*_test.txt` / `data/_eval/` are validation data, not training candidates unless explicitly merged through the same pipeline.

## Smallest next actions

1. **Audit one expert (coding or greeting) for coverage gaps.** Count how many intents have paraphrase variants and how many answers demonstrate requested formats (code fences/lists). Use existing train file only; no edits.
2. **Define a tiny robustness target.** For that expert, pick 10-20 core intents and specify desired paraphrase/format coverage caps (breadth-first, low depth).
3. **Author a held-out eval set first.** Create `*_test.txt` (agent/human authored, small) with paraphrase + format prompts for those intents so baseline is measurable.
4. **Run baseline suite with fixed seed.** Record accuracy and manually inspect format failures; note sampling noise from temp=1.0.
5. **Draft a reviewed brief for a small candidate batch (<=300 pairs).** Include paraphrase diversity, format requirements, out-of-scope/depth cap, and `prev:`/`train:` rules only if needed.
6. **After user approval of data workflow, generate candidates into `dirty-data.txt` and run the normal clean/review/merge pipeline.** Do not train until the user explicitly approves training.

## Evidence / file references

- `README.md` — mandatory data pipeline, `prev:`/`train:` rule, running services, file groups, validation commands.
- `data/experts/BRIEF_WRITING_STANDARDS.md` — brief structure, batch/line/markup limits, review rules.
- `training/corpus.py` — block parsing and context-only mask encoding (`_split_blocks`, `_context_parts`, `encode_training_data`).
- `training/train_expert.py` — data load/encode, random slice sampling, conversation window grouping, training loop (`encode_training_data` call at ~274-277, sampling at ~431-447, conversation mode at ~306-319).
- `training/test_corpus.py` — confirms context-mask semantics and malformed marker rejection.
- `training_server.py` — prompt building (`build_prompt`/`build_test_prompt`), QA loading (`_load_qa_pairs`, prefers `*_test.txt` then train), keyword scoring (`_keyword_match`), suite handlers/default sampling params (`_handle_test_suite` / `_handle_test_stream`), eval persistence (`_append_eval`, `/api/evals`).
- `server.py` — runtime prompt format and serving path (`build_prompt`, `User:`/`Joe:` turns).
- `data/experts.json` — per-expert priority/loss/suite config (all suites currently 30 questions, 70% pass).
- `data/experts/*/*_train.txt` — current corpora (no `*_test.txt` present during investigation; coding/python contain fenced code block examples later in file).
