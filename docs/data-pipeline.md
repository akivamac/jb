# Data Pipeline Guide

Date: 2026-12-16
Scope: operational behavior of `generate_dirty_data.py`,
`review_dirty_data.py`, and `merge_dirty_data.py`, based on the current code and
tests. The mandatory rules in `README.md` and `AGENTS.md` still apply.

## Mandatory flow

```text
brief -> generate_dirty_data.py -> dirty-data.txt
      -> prep_data.py (clean, optional) -> review_dirty_data.py
      -> dirty-data.review.txt (+ dirty-data.review_v2.txt)
      -> merge_dirty_data.py -> <expert>_train.txt
```

- Candidates are staged in `data/experts/<expert>/dirty-data.txt`.
- Review verdicts bind to the exact bytes and SHA-256 of `dirty-data.txt`.
- Only `merge_dirty_data.py` appends reviewed blocks to
  `<expert>_train.txt`; the generator and reviewer never write training files.
- Do not hand-write `*_train.txt` or bypass the dirty-data review and merge.

## Generator (`generate_dirty_data.py`)

```bash
python3 generate_dirty_data.py --brief data/experts/coding/training_briefs/<brief>.md
python3 generate_dirty_data.py --all-briefs --expert coding
python3 generate_dirty_data.py --dry-run --brief data/experts/coding/training_briefs/<brief>.md
python3 generate_dirty_data.py --transport openai --base-url https://host/v1 --model <id> --brief <brief.md>
```

Targets come from `--brief` (repeatable), `--all-briefs`, and `--expert`
(repeatable, validated against `data/experts.json`). Brief paths must stay
inside their expert directory. `--dry-run` lists selected briefs without API
requests or writes.

### Options and defaults

| Option | Default / environment behavior |
|---|---|
| `--model` | `opencode/big-pickle` (`OPENCODE_MODEL`) |
| `--fallback-model` | `opencode/deepseek-v4.1-flash-free` (`OPENCODE_FALLBACK_MODEL`); used when the primary model is reported unavailable |
| `--transport` | `opencode` CLI by default; `openai` uses streaming `/chat/completions` (`OPENCODE_TRANSPORT`) |
| `--base-url` | Required for `openai` transport (`OPENCODE_BASE_URL`) |
| `--target-lines` / `--hard-lines` | `200` / `260`; Qwen auto-cap `40` / `60` |
| `--max-total-tokens` | `3000`; Qwen auto-cap `10000` (`DIRTY_DATA_MAX_TOTAL_TOKENS`) |
| `--max-prompt-tokens` | `1800`; Qwen auto-cap `4000` (oversized briefs are trimmed with a marker) |
| `--max-output-tokens` | `1200`; Qwen auto-cap `6000` (streaming stops cleanly) |
| `--target-pairs` | Overrides the brief target; else `DIRTY_DATA_TARGET_PAIRS`; else parsed brief target |
| `--fresh-progress` | Ignores/resets saved ledger entries for selected briefs (`DIRTY_DATA_FRESH_PROGRESS=1`) |
| `--max-workers`, `--max-cpu-pct`, `--max-ram-pct`, `--per-worker-ram-gb` | Auto worker estimate; defaults `85%`, `85%`, `1.1 GB` per worker |

Token estimates are conservative `ceil(chars / 4)`. A model id containing
`qwen` (case-insensitive) applies the Qwen auto-caps independently to any line
or token budget not explicitly set by CLI or environment. The applied caps are
announced at startup.

### Target pairs and block quotas

- Pair target: `parse_target_pairs()` recognizes
  `Create exactly N ... pairs` (at most three word/identifier tokens between
  `N` and `pairs`). Priority is `--target-pairs` > `DIRTY_DATA_TARGET_PAIRS` >
  brief > none.
- Block quotas are parsed from the brief (no CLI override):
  `N correction blocks` and `N multi-turn blocks`, with digits or spelled-out
  numbers (`one`..`twenty`, `thirty`, `forty`). The first match per quota wins.
- `prev:`/`train:` blocks are classified structurally: a **correction** block
  has exactly 2 training pairs under `train:`; other valid `prev:`/`train:`
  blocks are **general multi-turn** blocks (typically 1, 3, or 4 pairs; 2 is
  reserved for the correction shape and is trimmed to 1 when not a correction
  quota item). Only `train:` pairs count toward targets and quotas; correction
  blocks also count as multi-turn blocks.
- Existing valid `prev:`/`train:` blocks in `dirty-data.txt` seed the quota
  baseline, so a resumed brief continues from what is already staged.

### Exact batch budgeting and enforcement

Before each request, the worker computes an exact plan from remaining pairs
and missing quota blocks:

- Correction blocks cost 2 pairs each; general multi-turn blocks are planned
  at 1, 3, or 4 pairs each; ordinary one-turn pairs fill the remaining pair
  budget.
- The prompt states the exact new pair count and required block shapes for
  that request (and the next request can be smaller after retries; retry level
  scales the pair budget down and halves output token limits up to twice).
- Hard parser caps are applied per request: `max_saved_pairs_total`, total
  multi-turn/correction quotas, general context block counts, and max general
  pairs. General context blocks can be trimmed to fit remaining pairs; blocks
  outside the plan or over budget are skipped. Extra plain pairs after the
  target is reached are dropped.
- If the pair target is reached but quota blocks are missing, the prompt
  requests only the missing blocks with zero extra pairs. If remaining pairs
  are below the minimum required by the missing block shapes, the prompt asks
  only for those blocks with minimal overshoot.
- A run stops incomplete on shortfall quota/target instead of silently
  overshooting; if the multi-turn quota is already full while correction
  blocks are still missing, it stops with an explanatory error.

### Streaming, cutoffs, and truncation

- Only text inside `<append>...</append>` is parsed; text outside wrappers is
  ignored. Split tags across stream chunks are reassembled.
- Complete blocks are separated by blank lines; plain consecutive
  `User:`/`Joe:` pairs without blank lines are split into individual blocks.
- Reaching `--hard-lines` (on a newline) or the output token budget raises an
  append cutoff. Complete valid blocks already received are saved; invalid or
  incomplete trailing blocks are discarded. A `prev:`/`train:` block is never
  sliced mid-stream at the line cap: cutoff happens after the blank separator.
- An unclosed `<append>` at the normal end of a response is discarded rather
  than finalized, and partial state is reset after API errors. Context
  overflow errors salvage complete blocks and then retry with reduced prompt,
  output, and line limits (down to floors).
- `prev:`/`train:` validation requires standalone markers, `prev:` first,
  non-empty dialogue sections, and a complete `train:` section.

### Meta-narration and deduplication

- The prompt and `.opencode/agents/dirty-data.md` forbid questions, plans, and
  meta commentary. Regex checks drop meta-narration/question lines, stray text
  outside wrappers, and blocks containing them; CLI stderr lines matching the
  same filter are not echoed.
- Duplicate detection normalizes whitespace in training `User:` questions
  (only questions under `train:` for context blocks). Questions already present
  in valid `dirty-data.txt` blocks or earlier in the current append are skipped;
  a block with duplicate/empty question keys is discarded.
- Saving is atomic under a per-path lock plus `fcntl` file lock, guarantees a
  separating newline, and fsyncs. This prevents concurrent workers/processes
  from interleaving blocks.

### Progress ledger and resume

When a brief has a pair target or block quotas, progress is stored in
`data/experts/<expert>/dirty-data.progress.json` (git-ignored sidecar, version
1). Each entry is keyed by brief filename and stores:

- the byte offset and SHA-256 of the `dirty-data.txt` prefix at the last
  update, so any rewrite/truncation before that offset invalidates the entry;
- counts: `pairs`, `plain_pairs`, `context_blocks`, `multi_turn_blocks`,
  `correction_blocks`.

Entries update after each saved batch (atomic temp file + fsync + replace).
Another brief's later append does not invalidate an earlier brief's prefix
hash. On resume:

- Prior plain pairs come from the ledger entry; context blocks are re-counted
  from existing valid `prev:`/`train:` blocks in `dirty-data.txt`.
- Rerunning the same command resumes automatically. `--fresh-progress`
  (or env `DIRTY_DATA_FRESH_PROGRESS=1`) resets the selected briefs' ledger
  entries and starts their counts from the existing context-block baseline.
- Repairing or rewriting `dirty-data.txt` invalidates affected prefix-bound
  entries; use `--fresh-progress` if you intentionally want to ignore a valid
  ledger and recount.

### Retry bounds and zero progress

- Invalid/no-block output: up to 3 invalid attempts (`MAX_INVALID_OUTPUT_ATTEMPTS
  = 3`); target runs also stop after 3 zero-progress rounds
  (`MAX_TARGET_ZERO_PROGRESS_ROUNDS = 3`).
- Target/quota runs are capped at 24 requests (`MAX_TARGET_REQUESTS = 24`).
- API errors: `MAX_API_ERROR_RETRIES = 5`; context overflow retries: 8;
  model-not-loaded retries: 2 (`30s` wait). Usage-limit waits follow a bounded
  schedule; auth errors wait 60s and reload supported credentials. The retry
  prompt uses the smaller exact batch budget so a dumped full batch is capped
  by parser limits.
- `Enter` during a wait retries immediately; `Ctrl+C` stops scheduling new
  work and makes the run exit incomplete.

### Exit codes and per-request speed logging

| Code | Meaning |
|---|---|
| `0` | All requested briefs completed successfully (or `--dry-run`) |
| `1` | Any brief incomplete, stopped/failed, or run interrupted |
| `2` | Configuration/setup error (invalid selection, missing CLI/API setup, bad limit) |

Every request logs a compact `Speed` status line (including after cutoff/error
paths): elapsed seconds, estimated received output tokens, estimated saved
tokens and pairs, and effective saved throughput
`saved_tokens / elapsed_seconds`. Formatting uses compact local-time status
lines with nesting indentation; color is disabled by `NO_COLOR` or non-TTY.

## Reviewer (`review_dirty_data.py`)

```bash
python3 review_dirty_data.py --expert coding --dry-run
python3 review_dirty_data.py --expert coding
python3 review_dirty_data.py --expert coding --require-v2
```

- Selection mirrors generator brief/expert validation; without `--brief` or
  `--all-briefs`, it uses `--expert` selections or enabled experts and their
  training briefs for context. `--dry-run` reports block count and SHA for each
  target without API calls or writes.
- Reads exact candidate bytes once (`read_candidate_state`), computes the file
  SHA-256, and parses blocks with the same boundaries as the merge loader.
- Files up to `--max-blocks-per-request` (default `40`) are reviewed in a
  single request. Larger files are split into contiguous chunks carrying their
  global block indices and per-block SHA-256 headers in the prompt. Chunks run
  in parallel with `--chunk-workers` (default `2`).
- Output must contain `Reviewer: <name>`, `SHA256: <current file digest>` (64
  lowercase hex), and exactly one `index:ACCEPT` or `index:REJECT: reason` line
  per supplied block, in ascending order, with no extra/duplicate lines. Mixed
  reviewers across chunks are rejected; all chunks must agree on one reviewer
  and the exact digest. Combined output is re-validated against the full block
  count.
- Writes only `dirty-data.review.txt` or, with `--require-v2`,
  `dirty-data.review_v2.txt` (atomic write; refuses `*_train.txt`). With
  `--require-v2`, if a primary review exists, the second reviewer identity must
  differ case-insensitively (checkpoints from the primary reviewer are
  discarded).
- SHA binding is checked after each chunk and immediately before writing the
  final file. If `dirty-data.txt` changes mid-review, returned verdicts are
  discarded as stale and the review restarts with a fresh SHA (up to 3
  attempts).
- Chunk checkpoints live under `/data/data/com.termux/files/usr/tmp/opencode/review-checkpoints`
  by default (override with `JB_REVIEW_CHECKPOINT_DIR`) as
  `<expert>.<output>.<digest>.<max_blocks>.chunk-NNN.json`. Writes are atomic;
  loads validate version, expert/output, digest, max block size, chunk number,
  global indices, reviewer, and verdicts (malformed/mismatched checkpoints are
  deleted). Completed chunks are reused after interruption for the same digest
  and settings; remaining chunks are retried. Partial results stay cached after
  a chunk failure; all checkpoints for that output are cleared after a
  successful review.
- Transient API failures include HTTP `408, 500, 502, 503, 504, 529` and known
  transient error text (bad gateway, gateway timeout, connection reset,
  timeout, model unavailable, etc.). They retry on a `2, 5, 10, 20, 30s`
  schedule (up to five transient waits) with partial response text discarded;
  exhausted transient retries or the `MAX_API_ERROR_RETRIES = 5` cap fail
  cleanly without writing a review file. Other errors follow the same
  usage/auth/fallback/stop policy as the generator.
- Exit codes: `0` all targets reviewed, `1` one or more review failures, `2`
  configuration/setup error.

## Merge (`merge_dirty_data.py`)

```bash
python3 merge_dirty_data.py coding
python3 merge_dirty_data.py --require-v2 coding
```

- Requires `dirty-data.txt`, `<expert>_train.txt`, and
  `dirty-data.review.txt`; `--require-v2` also requires
  `dirty-data.review_v2.txt`. If a v2 review file exists it is always checked,
  and its reviewer name must differ case-insensitively from the primary
  reviewer.
- Reads `dirty-data.txt` bytes once for SHA and block parsing. Review parsing
  is strict: `Reviewer:` then `SHA256:` (64 lowercase hex matching the exact
  candidate digest), then ordered verdict lines matching
  `^index:(ACCEPT|REJECT)(?::reason)?$`, exactly one per block starting at 0,
  no blank lines inside, no duplicates/extra lines. Stale or malformed reviews
  refuse the merge without touching the training file.
- Blocks are validated with the same block rules as the generator, including
  `prev:`/`train:` context blocks. Only blocks accepted by every required
  reviewer (primary, and v2 when present) are merged.
- Deduplication uses the first training `User:` question (skipping `prev:`
  context for context blocks): exact normalized matches against existing
  `<expert>_train.txt` `User:` lines are skipped, and near-duplicates within
  the newly accepted set (>0.82 `SequenceMatcher` similarity) are skipped with
  `skipped_intra`. Context blocks are appended with their `prev:`/`train:`
  lines intact, and the training append guarantees a separating newline, uses
  an `fcntl` lock, and fsyncs.
- Each run appends a log line to `data/experts/<expert>/merge_dirty_data.log`
  with `accepted`, `skipped_train`, `skipped_intra`, and `sha256`. Merge does
  not clear `dirty-data.txt`; the candidate file remains until you replace or
  clean it deliberately.

## Validation

- `python3 -m unittest test_generate_dirty_data.py`
- `python3 -m unittest test_review_dirty_data.py`

These cover wrapper/truncation handling, quotas and exact budgets, progress
ledger resume, Qwen caps, meta/dedupe, chunking/checkpoints, 502 retries, SHA
binding, and strict merge/context-block behavior.
