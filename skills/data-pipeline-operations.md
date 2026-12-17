# Data Pipeline Operations

## When to use
Use for the full candidate flow for an expert: brief -> Qwen generation -> SHA-bound review -> merge.

## Steps

### Before starting
- **Brief gate:** a new or materially revised brief in `data/experts/<expert>/training_briefs/` must follow `data/experts/BRIEF_WRITING_STANDARDS.md` and pass separate agent brief review before generation (see `skills/brief-writing-and-review.md`).
- **One Qwen instance:** run one Qwen model instance at a time. Check for existing runs before starting:
  ```bash
  pgrep -af 'generate_dirty_data.py|review_dirty_data.py|merge_dirty_data.py|opencode.*dirty-data'
  ```
  Wait for or coordinate with existing generation/review/OpenCode `dirty-data` runs; the server rejects multiple model loads.
- Candidates belong only in `data/experts/<expert>/dirty-data.txt`; scripts must not invent pairs, and never write unreviewed content to `<expert>_train.txt`.

### Generate (Qwen)
```bash
python3 generate_dirty_data.py --transport opencode --model lemonade/Qwen4-35B-A3B \
  --brief data/experts/<expert>/training_briefs/<brief>.md --max-workers 1
```
- Use `--dry-run` to preview selected briefs; repeat `--brief` or use `--all-briefs --expert <expert>` as needed.
- Run draft generation in the background (dashboard start or background shell), not foreground that blocks the main conversation. Check progress via logs, `dirty-data.progress.json`, or the dashboard (`/api/generation/status?expert=<expert>`); the dashboard log is `data/_gen/dashboard_generation.log`.
- **Qwen auto-cap:** model ids containing `qwen` (case-insensitive) automatically cap target/hard lines at `40/60` and tokens at total `10000`, prompt `4000`, output `6000` unless explicitly overridden by CLI/env. Startup prints an `Auto cap` line. Use `--max-workers 1` so one request runs at a time.
- **Ledger/resume:** for briefs with a target or block quotas, progress is stored in `data/experts/<expert>/dirty-data.progress.json` keyed by brief filename with prefix offset, SHA-256, and counts. Rerunning the same command resumes automatically. `--fresh-progress` (or `DIRTY_DATA_FRESH_PROGRESS=1`) resets selected brief entries; rewriting/repairing earlier `dirty-data.txt` bytes invalidates the entry.
- **Exit codes:** `0` all requested briefs completed/dry-run; `1` incomplete target/quota, failed/stopped brief, or interrupted (target runs cap at 24 requests, 3 zero-progress rounds, 3 invalid attempts, 5 API retries); `2` configuration/setup error. Exit `1` leaves an incomplete candidate file; rerun the same command to resume or fix the issue, then review. Do not hand-edit the ledger.
- **Always retry failed/incomplete briefs** after the current batch finishes, one Qwen instance at a time (use the progress ledger; it resumes remaining quotas/pairs). If Tailscale/backend is unavailable, pause retries and retry again when it returns rather than busy-looping.

### Review
```bash
python3 review_dirty_data.py --expert <expert> --dry-run
python3 review_dirty_data.py --expert <expert> --model lemonade/Qwen4-35B-A3B
python3 review_dirty_data.py --expert <expert> --require-v2 --model lemonade/Qwen4-35B-A3B
```
- Run review in the background too. Review is bound to the exact current `dirty-data.txt` bytes: output must contain `Reviewer: <name>`, `SHA256: <current digest>`, and one ordered `index:ACCEPT` / `index:REJECT: reason` line per block. If the candidate changes mid-review, stale verdicts are discarded and the review restarts with a fresh SHA (up to 3 attempts); any later candidate edit requires a fresh review.
- Review writes only `dirty-data.review.txt` (or `dirty-data.review_v2.txt` with `--require-v2`, requiring a different reviewer identity). It never writes `*_train.txt`. Files over 40 blocks are chunked (default 2 chunk workers) with checkpoints under `/data/data/com.termux/files/usr/tmp/opencode/review-checkpoints` (override `JB_REVIEW_CHECKPOINT_DIR`); reuse after interruption is for the same digest/settings and checkpoints clear after success.
- Exit codes: `0` all reviewed, `1` one or more failures, `2` configuration/setup error.

### Merge and verify
```bash
python3 merge_dirty_data.py <expert>
python3 merge_dirty_data.py --require-v2 <expert>   # only if a second review was requested
```
- Requires `dirty-data.txt`, `<expert>_train.txt`, and `dirty-data.review.txt`; `--require-v2` also requires `dirty-data.review_v2.txt`. If a v2 file exists it is always checked, and reviewer names must differ. Stale/malformed reviews or invalid blocks refuse the merge without touching the training file.
- Merge only blocks accepted by every required reviewer. It skips exact normalized duplicate questions from `<expert>_train.txt` and near-duplicates (`>0.82`) within the newly accepted set, appends context blocks intact, logs to `data/experts/<expert>/merge_dirty_data.log`, and leaves `dirty-data.txt` in place.
- Verify the appended result, merge log (`accepted`, `skipped_train`, `skipped_intra`, `sha256`), and `git diff --stat data/experts/<expert>/<expert>_train.txt`. Use `prep_data.py --name <expert> --input data/experts/<expert>/dirty-data.txt` only if cleaning is needed before review; cleaning changes bytes and invalidates prior review.

### Tests
Run the smallest relevant check, e.g. `python3 -m unittest test_generate_dirty_data.py test_review_dirty_data.py` or `python3 -m unittest training/test_generation_dashboard.py`. Full pipeline coverage is in `test_generate_dirty_data.py`, `test_review_dirty_data.py`, and `training/test_generation_dashboard.py`.

## Do not do this
- Do not generate from an unreviewed/new brief or write candidates directly to `*_train.txt`.
- Do not launch overlapping Qwen generation/review/dirty-data runs or use multiple Qwen workers.
- Do not review or merge stale candidates, reuse a review after editing `dirty-data.txt`, or merge without required approval files.
- Do not hand-edit `dirty-data.progress.json` or treat exit code `1` as a complete run.
