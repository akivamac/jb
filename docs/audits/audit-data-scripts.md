# Audit: Data and Generation Scripts

Date: 2026-12-15
Scope: static review plus small read-only/temporary-directory reproductions. No repo code changed, no commits/pushes, no training started, `.env.local` and `data/api_key` not inspected.

## Scope

Reviewed:

- `generate_dirty_data.py` (+ `test_generate_dirty_data.py`)
- `merge_dirty_data.py`
- `training/panel_merge_review.py`
- `training/panel_wizard.py`
- Related data/review paths: `prep_data.py`, `pipeline.py`, `qa_screen.py`, `merge_gen.py`, `merge_mt.py`, `merge_st.py`, `merge_v2.py`, `fix_data.py`, `training/prepare_data.py`, and the `/api/merge-review` and `/api/wizard` handlers in `training_server.py`.

Note: `training/validate_training_text.py` named in the brief does not exist in the working tree or in git history (`git log --all -- training/validate_training_text.py` is empty). There is no dedicated training-text validator; validation is scattered among the scripts above.

## Confirmed issues

### 1. Truncated/unclosed generation output is accepted as a complete block (`generate_dirty_data.py:348-375, 457-484, 830-831`)

`AppendParser._close_append()` flushes `pending_line` and calls `complete_blocks()`, which treats the end of the line list as closing the current `Joe:` block whenever state is `continuation`. `generate_worker()` also calls `_close_append()` whenever a request ends while `parser.inside` is true, even without `</append>`.

Reproduction (temp dir): feeding `'<append>User: Q?\nJoe: This answer is truncated'` then calling `_close_append()` wrote:

```text
User: Q?
Joe: This answer is truncated
```

Impact: a response cut off mid-answer (network/stream truncation, model stop, context limit) is appended to `dirty-data.txt` as a complete candidate block. A reviewer must catch it later, but generated data is silently corrupted and the parser has no way to distinguish a truncated Joe answer from a complete one.

### 2. Parser state survives API errors and merges failed/partial output with the retry (`generate_dirty_data.py:792-890`)

`generate_worker()` has a single `parser` for the whole retry loop. On `ApiError` after partial stream content, `parser.inside`, `parser.buffer`, and `parser.pending_line` are not reset before retrying. On the next response `<append>` is ignored while `inside` is already true, so new output is concatenated into the stale buffer.

Reproduction (temp dir): feed `'<append>User: Old?\nJoe: partial'`, then feed `'<append>User: New?\nJoe: Newans\n</append>'` and close; result:

```text
User: Old?
Joe: partialUser: New?
Joe: Newans
```

Impact: one malformed block is written containing an unreviewed concatenation of two responses; potentially valid retry output is also corrupted. Same issue applies after `AppendCutoff` except `close_cutoff()` closes but `_close_append()` does not reset `pending_line`/`line_count` safely for the next attempt (though `<append>` resets them).

### 3. Cutoff and invalid-output retry paths can loop indefinitely and duplicate appends (`generate_dirty_data.py:832-851`)

- After `AppendCutoff`, blocks already saved in `_close_append()` are left in `parser.saved_blocks`; `generate_worker()` immediately retries the same brief without checking `saved_blocks` or capping attempts. If the model consistently emits past `--hard-lines`, each attempt stages another batch of blocks for the same brief. Reproduction with `hard_lines=3` over two cutoff attempts staged 4 blocks from two identical attempts.
- If a request completes with zero valid blocks, the loop retries with no attempt cap and no delay (`832-840`). A deterministic bad response loops forever, consuming API calls.
- ApiError retry paths (`852-890`) likewise have no maximum retry count (usage wait schedule extends indefinitely at 5h/attempt; auth waits 60s forever).

Impact: unbounded duplicates in `dirty-data.txt` and runaway API usage; a single brief can fill the candidate file with repeated/partial batches.

### 4. Concurrent workers can race appending to the same `dirty-data.txt` (`generate_dirty_data.py:345, 467-472`)

`AppendParser` creates its own per-instance `threading.Lock`; workers handling different briefs for the same expert run concurrently in the same process (`--all-briefs` creates multiple targets per expert) and each has a different lock. There is no shared/path-level or file-level lock around the append, and no inter-process lock if two generator runs overlap. The code explicitly mentions `dirty_lock` but it does not protect shared files.

Impact: concurrent writes to `dirty-data.txt` can interleave/corrupt blocks (especially if a write spans multiple syscalls or a block is large), and multiple `generate_dirty_data.py` processes cannot coordinate at all.

### 5. Review verdict parsing in `panel_merge_review.py` is unanchored and does not let a later REJECT override an ACCEPT (`training/panel_merge_review.py:86-100`)

`read_verdict()` uses `re.match(r'^\d+:(ACCEPT|REJECT)', line)` and adds every line whose remainder starts with `ACCEPT` to an accept set; a later `REJECT` only increments `reject_count` and never removes the index. It also accepts malformed prefixes such as `0:ACCEPTED` or `0:ACCEPT_with_issue`.

Reproduction: verdict file `0:ACCEPT\n0:REJECT: bad\n` returns `({0}, 1)`; `0:ACCEPT_with_issue\n` returns `({0}, 0)`. `read_verdict()` returns `ok={0}` and the REJECT is ignored.

Worse, `show_chunk()`/`index_verdicts()` use `index_verdicts()` (latest line wins) while `merge_expert()` uses `read_verdict()`, so the UI can display `REJECT` for an index that the merge still accepts.

The same unanchored/ignore-later-reject pattern exists in:
- `merge_gen.py:40-49`
- `merge_mt.py:45-59`
- `merge_v2.py:46-57`

Impact: stale or appended `0:ACCEPT` lines win over later rejections; malformed verdict text can count as ACCEPT; UI and merge can disagree about whether a block is accepted.

### 6. `panel_merge_review.py` verdicts have no content hash/snapshot binding (`training/panel_merge_review.py:122-127, 191-246`)

Verdict files only contain `index:VERDICT` lines; no chunk hash or chunk identity is stored or checked. `merge_expert()` reads whatever is currently in `data/_gen/prompts_mt/<chunk>.txt` for accepted indexes. If the chunk is regenerated or edited after review, old verdicts accept the new content.

Reproduction (temp dir): reviewed chunk `tree_1.txt` with `0:ACCEPT` in both v1/v2, then replaced chunk content with `User: UNREVIEWED replacement\nJoe: injected\n\n`; `merge_expert('tree')` staged the unreviewed replacement into `dirty-data.txt`.

Impact: chunk-level dual review is bypassable by post-review modification or regeneration; reviewed/actual content are not tied together. (The later `merge_dirty_data.py` hash gate would catch this if the final `dirty-data.txt` is reviewed honestly, but the review evidence/verdicts themselves are stale and trusted by the panel merge.)

### 7. `merge_gen.py` indexes verdicts by pair while verdicts are block-indexed (`merge_gen.py:19-38, 75-78`)

`panel_merge_review.py` and `merge_mt.py` treat a blank-line-separated multi-turn block as one index. `merge_gen.py` uses `load_pairs()`, which flattens each `User:` to the next `Joe:` into individual pairs and enumerates pairs against the same chunk verdict files.

Reproduction (temp dir): chunk with multi-turn block `User: Q1/Joe: A1/User: Q2 followup/Joe: A2` plus block `User: Q3/Joe: A3`, both reviewers `0:ACCEPT, 1:REJECT` for blocks, `merge_gen.py` staged only `User: Q1\nJoe: A1`. Conversely, an ACCEPT for block index 1 can cause pair index 1 (a turn from rejected block 0) to be staged.

Impact: wrong/partial content can be staged under mismatched verdicts, including content from rejected blocks; multi-turn answers lose continuation lines and follow-up turns.

### 8. `merge_dirty_data.py` appends to `*_train.txt` without ensuring a separator newline (`merge_dirty_data.py:150-152`)

`with open(train_path, 'a') as f: f.write('\n'.join(block) + '\n\n')` assumes the existing training file ends with `\n`. If it does not, the first merged `User:` line is glued to the preceding line.

Reproduction (temp dir): existing train `User: old\nJoe: oldans` (no trailing newline) merged one block produced:

```text
User: old
Joe: oldansUser: new
Joe: newans
```

Impact: direct corruption of `*_train.txt` content and formatting. The same missing-newline assumption appears in the staging appends (`merge_dirty_data.py` log, `merge_gen.py`, `merge_mt.py`, `merge_v2.py`, `pipeline.py`, `panel_merge_review.py`). There is also no lock/atomic replace around the train append, so concurrent merges/writers can interleave or corrupt the training file.

### 9. `panel_wizard.py --force` clobbers existing candidate data and model checkpoints (`training/panel_wizard.py:72-81, 112-128`)

Step 3 does `shutil.copy2(data/train.txt, data/experts/{name}/dirty-data.txt)` and `shutil.copy2(data/model.npz, data/experts/{name}/{name}.npz)`. With `--force` on an existing expert, this overwrites any staged `dirty-data.txt` (destroying unreviewed/partially reviewed candidates and invalidating any review hashes) and overwrites the expert checkpoint. It also copies raw/pretraining corpus bytes into candidate intake without cleaning or validation, and does not add the new expert to `data/experts.json`.

Additional wizard hazards:
- Name guard (`name != name.strip() or '/' in name or '..' in name`) allows `.` and names like `.hidden`; direct CLI (not the dashboard regex) accepts `.` which makes `expert_dir` the experts root and writes `data/experts/..npz` / `data/experts/dirty-data.txt`.
- It automatically runs `training/train.py` and `grow_model.py` (modifying the global `data/model.npz`) before the user sees whether step 3 will succeed.

Impact: destructive clobbering of existing expert data/checkpoints and bypass of cleanup before staging; accidental writes under `data/experts` root via odd names.

### 10. Unvalidated `chunk`/`expert`/`reviewer` path inputs in panel review (`training/panel_merge_review.py:122-127, 153-188, 191-196`; `training_server.py:3019-3049`)

`chunk_path()`/`verdict_path()` join user-supplied `chunk` directly into paths; `--show`/`--verdict` accept arbitrary strings. A chunk like `../../something` can read `.txt` files outside `data/_gen/prompts_mt` and `record_verdict()` can write a `*_v1.txt`/`*_v2.txt` file outside `data/_gen/prompts_review_mt` (e.g. via `--verdict '../...'`). `merge_expert(name)` similarly joins an unvalidated expert name against `BASE`, and the `/api/merge-review` endpoint passes `chunk`/`expert` straight to the script without path validation. `--reviewer` from the API is also not restricted before reaching argparse (argparse choices reject later), and there is no reviewer identity/independence check in the panel verdict format.

Impact: local dashboard/CLI path traversal for reading/writing files with the script's permissions; scope of damage is limited by the `_v1/_v2.txt` suffix for verdict writes, but arbitrary `.txt` reads and path errors are possible.

### 11. Validation false negatives/positives (`merge_dirty_data.py:29-60`; `pipeline.py:49-86`; `qa_screen.py:12-14`; `training/corpus.py:21-41`)

- `merge_dirty_data.valid_block()` rejects the documented context-only block format: `['prev:','User: q','Joe: a','train:','User: q2','Joe: a2']` returns `False`, even though `training/corpus.py` supports `prev:`/`train:` blocks and README documents them.
- It accepts `train:` (and other arbitrary text) as a continuation line after a `Joe:` answer (`['User: q','Joe: a','train:','User: q2','Joe: a2']` returns `True`), and accepts multiple consecutive `User:`/`Joe:` pairs inside one block without a blank separator (`['User: q','Joe: a','User: q2','Joe: a2']` returns `True`). The merged output is written with single newlines, so such blocks can be mixed into legacy flat format.
- `load_blocks()` treats any line beginning with `#` as a comment/block terminator. An answer continuation line that starts with `#` (code comment, Markdown heading) splits/drops the block; in-place cleaning with `prep_data.py` also emits `#` header comments and `parse_pairs()` skips `#` lines, so legitimate content beginning with `#` is lost/rejected.
- `pipeline.check_block()` validates line prefixes/alternation but never rejects an empty answer (`Joe: ` with no content passes), while `qa_screen.valid_block()` only checks `startswith('User:')` (no required space) and `has_id_suffix()` rejects legitimate parenthetical endings like `(a)` or `(2024)` (1-12 alphanumerics) as "id suffix".
- `prep_data.py` rewrites `dirty-data.txt` in place with no atomic replace and drops context-only `prev:`/`train:` markup if used as input; no script enforces documented pair/line/multi-turn limits.

Impact: valid documented blocks cannot be merged, malformed/merged-format blocks can be accepted, and cleaning can silently drop valid content or truncate on interrupted writes.

### 12. Legacy `fix_data.py` writes unreviewed data to `data/train.txt` and `panel_wizard` can copy it into expert dirty-data (`fix_data.py:42-75`; `training/panel_wizard.py:121-122`)

`fix_data.py` extracts Python literal conversation tuples from `training/make_conversations.py` and appends them directly to `data/train.txt` (the global pretraining corpus) without the candidate pipeline, review, or hash gate. `training/panel_wizard.py` then copies `data/train.txt` into a new expert's `dirty-data.txt` as seed candidates. This is not a direct write to `*_train.txt`, but it bypasses the stated rule that scripts must never generate/unreviewed-bypass candidate data before review, and any expert created from it starts with unreviewed script-derived candidates.

### 13. Arbitrary expert discovery/path traversal in generator targets (`generate_dirty_data.py:893-937`)

- `--all-briefs --expert <name>` trusts `args.expert` without checking the registry or path safety; `EXPERTS_DIR / expert / "training_briefs"` and later `EXPERTS_DIR / expert / "dirty-data.txt"` can traverse outside `data/experts` (e.g. `../..`).
- For `--brief`, expert attribution uses a substring test `str(EXPERTS_DIR / name) in str(path)` against a set iteration order, so path-prefix collisions can misattribute candidates.
- `--expert` values are not validated against enabled/known experts; a brief in an arbitrary directory can be assigned an arbitrary expert name from `--expert` when exactly one is selected.

Impact: candidate output can be written to an unintended directory if CLI args are supplied incorrectly/maliciously; misattributed generation can contaminate the wrong expert's dirty-data.

## Suspicions / needs verification

- **TOCTOU between hash and block load in `merge_dirty_data.py:110-112`:** digest is computed from one read of `dirty-data.txt`, then `load_blocks()` opens and reads the path again. An append/rewrite between these operations could pair a valid old review hash with newer blocks (though a changed block count usually triggers verdict-count rejection). Reading bytes once and hashing/parsing those same bytes would remove this window.
- **No validation that `dirty-data.review.txt` reviewer identity differs from `dirty-data.review_v2.txt` beyond exact string comparison** (`merge_dirty_data.py:121-123`): case/whitespace variations pass independence; no provenance/signature exists.
- **`merge_dirty_data.py` does not dedup near-duplicate questions against existing train data**, only exact normalized `User:` matches against train and `>0.82` similarity within newly accepted blocks (`132-149`). Same for `pipeline.merge()` and the other merge scripts.
- **Panel_merge_review chunk prefix matching** (`f.startswith(name)` at `panel_merge_review.py:204` and `merge_mt.py:115`) can match another expert whose name extends the current one (e.g. `tree` matching `treehouse_*.txt`) if such chunk names exist. Current naming convention likely avoids this, but verify data/_gen contents.
- **`merge_dirty_data.py` / staging scripts don't lock files across processes**; running the dashboard merge and a manual merge/cleanup concurrently could interleave appends. File locks or temp-file + atomic rename are not present.
- **`prep_data.py` output format and review index stability:** cleaning in place rewrites the entire file (including comment header) and renumbers blocks; any in-flight review becomes stale by hash, which is intended, but operators may not notice until merge refusal. Verify dashboard/CLI messaging surfaces the stale-hash error clearly.
- **`merge_st.py`** stages `data/_gen/cleaned/*_st_*_clean.txt` with no verdict/hash requirement at all (`merge_st.py:51-84`); it only writes `dirty-data.txt`, so the final `merge_dirty_data` gate still applies, but it can introduce unreviewed candidates into the review queue without any dual-review record. Verify whether this legacy path is still allowed.
- **No dedicated `training/validate_training_text.py`** as referenced by the brief; if it was expected to exist for a separate gate, its absence may mean no caller exists. Verify whether another branch/file was intended.

## Suggested smallest fixes

1. **Tighten `AppendParser` finalization:** track whether the append was closed by `</append>` and whether the last line ended with a newline; discard any pending/unterminated partial line or block unless a closing tag was received. On `ApiError`, reset parser state (`inside`, buffer, pending line) before retrying, and on cutoff stop after saving once (or reset and mark brief complete) instead of retrying the same brief indefinitely. Cap invalid-output/API retries or require explicit user action after N failures.
2. **Share one dirty-data lock per output path** (module-level registry keyed by resolved path) and use `O_APPEND`/single write call or `fcntl` lock for multi-process safety; better, write each worker to a temp file and append under a lock.
3. **Fix `panel_merge_review` verdict parsing:** anchor the regex (`^(\d+):(ACCEPT|REJECT)(?::.*)?$`), detect duplicates/conflicts like `merge_dirty_data` does, and make the merge use the same latest/overridden semantics as display (or reject duplicate verdict lines). Add chunk content SHA-256 to verdict files and verify it during `merge_expert`; reject stale/missing verdicts.
4. **Fix `merge_gen` to use block parsing/indexing identical to `panel_merge_review`/`merge_mt`** (or remove it) so multi-turn blocks and verdict indices align; also reject malformed/hash-mismatched verdicts in `merge_mt.py`/`merge_v2.py`.
5. **Make `merge_dirty_data` train append safe:** read the tail/ensure a leading newline (`if existing bytes don't end with \n: write \n`), write via lock/temp+rename or append with `fcntl` exclusion, and read `dirty-data.txt` bytes once for both SHA and block parsing.
6. **Guard `panel_wizard`:** require `--force` confirmation or refuse to overwrite existing `dirty-data.txt`/checkpoint unless explicitly allowed; validate names with the same regex as the dashboard (`^[a-z_][a-z0-9_]*$`) and reject `.`/hidden names; validate/clean copied `train.txt` before staging and add the expert to `experts.json` only after success.
7. **Path-validate `chunk`/`expert` in `panel_merge_review.py` and the API:** reject names containing `/`, `\`, `..`, or unknown expert names; resolve paths and confirm they are under `CHUNK_DIR`/`REVIEW_DIR`/`BASE` before read/write.
8. **Align validation with the documented corpus format:** update `merge_dirty_data.valid_block()` and `load_blocks()` to parse `prev:`/`train:` standalone markers (using `training/corpus.py` rules) and not treat `#` inside a block as a separator (or reject with a clear message); reject empty Joe answers in `pipeline.check_block()`; avoid overly broad `has_id_suffix` false positives; enforce line/pair limits or document that they are review-only.
9. **Retire or isolate legacy direct writers:** disable `fix_data.py` or route its output through `dirty-data.txt` + review; ensure `prep_data.py` writes atomically (temp file + `os.replace`) and reports dropped context-only content.
10. **Add a minimal shared validator** (even if not the missing `validate_training_text.py`) used by all staging/merge scripts for block boundaries, `User:`/`Joe:` alternation, empty answers, context markers, and hash/verdict binding, with tests for truncation, retry state, duplicate/rejected verdicts, and missing-newline append.
