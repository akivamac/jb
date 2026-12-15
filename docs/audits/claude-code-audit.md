# Code audit: suspected early bad patterns (issue #11)

## Scope

Focused code-level review of training correctness, data handling, evaluation, and model serving in this checkout. Files read in full or in relevant sections: `AGENTS.md`, `training/model.py`, `training/model_mlx.py`, `training/train_expert.py`, `training/corpus.py`, `training/expert.py`, `training/router.py`, `training/train_router.py`, `training/tokenizer.py`, `server.py`, `training_server.py`, plus the data-pipeline helpers (`prep_data.py`, `merge_dirty_data.py`, `training/panel_merge_review.py`, `training/panel_wizard.py`) where they affect the same concerns.

No code was changed, no training was started, and nothing was committed or pushed. Checkpoint headers were inspected read-only: all ten experts are `V=2000, C=256, L=4, T=1024`; the router is `V=2000, C=128, N=10, T=64`. `data/tokenizer.json` is a 2000-token BPE vocab whose token id `0` is `'\n'`.

## Method

- Static reading of the listed files, with emphasis on data/masking offsets, generation stops, position handling, evaluation scoring, and auto-commit behavior.
- `git blame` on the main flagged blocks: nearly all of them originate in the initial snapshot `f2fa2ae` ("joe-brain snapshot..."), not in later repairs.
- Read-only reproduction of `_find_stop` token mapping with the current `data/tokenizer.json` in a throwaway script (no repo files changed); generated text containing `\nUser:` and `\nJoe:` returned `None`.
- Confirmed pipeline invariants that look suspicious but are currently correct:
  - `training/corpus.py:79-82` and `training/train_expert.py:441-443` apply the target mask to `target_mask[s+1:s+seq_len+1]`, matching the one-token label shift.
  - `training/train_expert.py:306-313` only enters conversation mode when `has_context_only` is false, so the `batch_mask=None` branch at line 436 does not discard context-only masking.
  - `merge_dirty_data.py:63-87` enforces reviewer name, current SHA-256, and one verdict per block; no direct AI-candidate write to `*_train.txt` was found in the reviewed paths.
- Runtime tests were limited because this shell has no NumPy/MLX installed; no training or serving process was launched.

## Confirmed issues

### High impact

1. **Model-level stop detection is effectively dead.** `training/model.py:555-585` and `training/model_mlx.py:534-563`: the function claims to map a stop sequence back to a token boundary, but the "verification" checks `decoded = tokenizer.decode(ids[prompt_len:pos])`, which excludes the token where the stop begins. With the current tokenizer, `\nUser:` and `\nJoe:` are split across chunks and the function returns `None` even when both markers are present. `generate()` and `generate_fast()` call it (`training/model.py:550, 599, 611`; `training/model_mlx.py:529, 579, 593`), so samples can run to `max_new` and include later turns. `train_expert.py:509` uses `generate_fast` for sample logs, making those samples misleading.

2. **KV-cache generation reuses the final position embedding after the context limit.** `training/model.py:445` and `training/model_mlx.py:429` clamp `position` to `T-1`, while `forward_one` slides the KV cache (`training/model.py:468-471`, `model_mlx.py:447-449`). Once `len(ids)-1 >= T` in `generate_fast` (`training/model.py:603-604`; `model_mlx.py:583-584`), every subsequent token is scored with `wpe[T-1]`. This is a serving/evaluation mismatch, not a benign clamp.

3. **Router treats a real BPE token as padding.** `training/router.py:48-57` masks all token id `0` from mean/max pooling; `training/train_router.py:209-212` pads with `0`. In `data/tokenizer.json`, id `0` is `'\n'`, so real newlines in router input are silently ignored and indistinguishable from padding. `training/tokenizer.py:25-27` shows why id 0 is a character, not a reserved pad.

4. **Test-suite accuracy metric can pass factually wrong answers.** `training_server.py:1322-1336`: `_keyword_match` strips negation words (`not`, `no`, etc.) and accepts an answer when at least half of expected content words appear. For example, expected "a whale is not a fish" and actual "a whale is a fish" both reduce to `{whale, fish}` and score as correct. Exact-match is checked first, but the fallback is permissive.

5. **Recorded eval seed does not reproduce sampled generations.** `training_server.py:2364` and `2455` seed only Python's `random` (used for question sampling at lines 2371/2462). Answer sampling uses `NP.random.choice` in `generate_variant` (`training_server.py:323`), which is unseeded. Persisted records at `training_server.py:2399-2406` and `2529-2536` include `seed`, implying more reproducibility than exists.

6. **Test chat/eval can use a stale model after retraining.** `training_server.py:1318, 1338-1353`: `_model_cache` is keyed by expert name only and cleared only when it exceeds 10 entries. With exactly ten experts it is effectively permanent for the process lifetime. Checkpoint writes in `train_expert.py:401, 477, 490, 521, 525, 536` do not invalidate it, so dashboard tests can evaluate the pre-training weights.

### Medium impact

7. **Evaluation parser does not honor context-only markers.** `training_server.py:1368-1408` parses every `User:`/`Joe:` line in either `_test.txt` or `_train.txt`. It does not recognize standalone `prev:`/`train:` lines described in `AGENTS.md:68-77` and `training/corpus.py:44-52`, so masked `prev:` dialogue can be used as evaluation targets. It also falls back to the training corpus when no test file exists; the `source` field discloses this, but the resulting accuracy is not a held-out measure. No current `*_train.txt` file contains `prev:`, so this is a latent mismatch rather than an active score distortion today.

8. **Ensemble prefill and decode use different expert sets.** `training/expert.py:164` blends logits from all experts, including quality-filter failures, to choose the first token; line 167 keeps only survivors for `forward_one`, and line 186 trusts them unconditionally thereafter. If any expert fails at prefill, the first token and later tokens come from different distributions. No current caller of `ExpertRegistry` was found in `server.py` or `training_server.py`, so runtime exposure is unverified.

9. **Several generation paths silently discard non-ASCII tokens.** `server.py:108` and `161`, `training_server.py:328` and `1428` skip any token whose characters are not all ASCII. The current vocab has 132 non-ASCII tokens; those predictions vanish from streamed text instead of being decoded. This may be intentional for an ASCII-only persona, but it is not documented in the generation code.

10. **Auto-push commits the whole Git index, not just the checkpoint/log.** `training/train_expert.py:180-218` adds only `expert.npz` and `training.log`, but then runs plain `git commit --no-verify` at lines 194 and 214. Any unrelated staged file is included in the auto-commit; the `commit-tree` path at line 203 also uses the resulting local tree with remote `main` as parent, which can carry other local committed changes. CLI default is `--push 1000` (`train_expert.py:572`) and the dashboard default is `500` (`training_server.py:636`), unlike `training/train.py:284`, which defaults to `0`.

### Low impact / misleading code

11. **Repetition-check comment does not match the code.** `training/expert.py:82-85` says "top-3 token probs are all same", but the condition compares only `sorted_probs[0]` and `sorted_probs[1]`; the third value is unused.

12. **Dead probability setup in blended generation.** `training_server.py:138-145` computes `probs_list`, `mn`, and `avg_prob` before the generation loop; the loop immediately recomputes `probs_list` at lines 149-154 and zeroes `avg_prob` at line 155. The pre-loop block has no effect.

13. **Stop-at-loss help overstates behavior.** `training/train_expert.py:582-584` says "save + git push + exit cleanly", but the goal branch at lines 470-478 only saves and breaks. The final push at lines 550-551 happens only when `push_every` is nonzero.

## Suspicions / needs verification

- **Hardcoded expert order.** `server.py:179` (`EXPERT_NAMES`) and `training_server.py:134-135` (`ROUTER_NAMES`) duplicate the router class order. The current `data/experts.json` order matches, but nothing enforces it. `/router` at `server.py:252` and `route_message` at `server.py:203-205` would silently mislabel classes if the registry or router checkpoint changes. `route_message` also assumes at least two classes at line 197 and at least one name at line 204.
- **`ExpertRegistry` may be dead code.** It is self-contained in `training/expert.py`; no import/caller was found. If it is retained for future serving, the prefill/decode blend mismatch above should be resolved; if retired, it should be removed to avoid accidental use.
- **`build_test_prompt` truncation is single-pass and token/char mixed.** `training_server.py:1358-1366` hardcodes 1024 (matching current expert `T`) and truncates `msg` by characters using a token-derived budget without re-encoding to confirm the result fits. All current experts have `T=1024`, so no active overflow was observed.
- **`panel_merge_review.py --merge` does not dedupe against existing `dirty-data.txt`.** `training/panel_merge_review.py:191-246` dedupes against `_train.txt` and within the new candidate set, but not against candidates already staged. Re-running the merge could duplicate entries in `dirty-data.txt` and invalidate an earlier review hash. This needs a workflow check before calling it a bug.
- **Early-origin note.** The flagged blocks are present from the initial snapshot rather than introduced by a later regression. That supports "unfinished/bad pattern" as a neutral description, but it is not evidence of intent.

## Recommended next fixes (smallest first)

1. Correct or remove the misleading comments/dead code: `_find_stop` docstring, `expert.py:82` "top-3", `train_expert.py:583` help text, and `training_server.py:138-145` pre-loop block.
2. Make suite runs reproducible: seed NumPy's RNG alongside `random`, or pass a local RNG into `generate_variant`; persist `temperature`/`top_k` in eval records.
3. Invalidate `_model_cache` when a checkpoint is written, or key it by `(name, mtime_ns/size)`.
4. Reserve an explicit pad id for the router (or stop treating id 0 as padding) and retrain/remap the router checkpoint; add a test with a newline-containing message.
5. Replace `_find_stop` with a decode-tail/string-boundary check that handles BPE split markers, or remove `generate`/`generate_fast` if only the server/dashboard generators are supported; add a test using the current tokenizer.
6. Fix `generate_fast` position handling: use absolute positions that advance with generation or rebase the cache so positions restart at 0; test generation beyond `T`.
7. Harden evaluation: parse `prev:`/`train:` blocks, prefer held-out test files or label train-derived accuracy clearly, and replace the half-keyword heuristic with stricter matching that preserves negation.
8. Make auto-push opt-in by default and commit only the intended paths (for example `git commit -- <paths>` or a temporary index); check for unrelated staged changes before pushing.
9. Decide whether `ExpertRegistry` is supported: either align prefill blending with survivor-only decode, or delete it so the unused path cannot be adopted accidentally.
