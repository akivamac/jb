# Audit: Router / Expert / Tokenizer

## Scope

Read-only review of `training/router.py`, `training/expert.py`, and
`training/tokenizer.py`. I also inspected the current `data/tokenizer.json`,
checkpoint metadata headers, and call sites (`training/train_router.py`,
`server.py`, `training_server.py`) to verify impact. No code was changed, no
training was started, and nothing was committed or pushed. `.env.local` and
`data/api_key` were not inspected.

Current data invariants checked:
- `data/tokenizer.json`: 2000-token BPE vocab, contiguous IDs 0-1999, no
  duplicate token strings, no duplicate/missing merge tokens. Token ID `0` is
  `'\n'`, not a reserved padding token.
- Expert checkpoints: all currently `V=2000`, `T=1024`.
- Router checkpoint: `V=2000`, `C=128`, `N=10`, `T=64`.
- Expert class order in `train_router.py` matches `server.py` and
  `training_server.py` today.

Runtime tests were limited to standard-library Python because NumPy is not
installed in this shell. Tokenizer behavior below was reproduced directly;
router/ensemble runtime issues are based on static code paths.

## Confirmed issues

### High impact

1. **Tokenizer turns every out-of-vocabulary character into token ID `0`
   (`'\n'`), silently corrupting text.** `training/tokenizer.py:127` uses
   `self.vocab.get(t, 0)` for unknown tokens, and `decode()` at line 150 uses
   `'?'` for unknown IDs. There is no reserved UNK/PAD token; ID `0` is a real
   character created by `build()` (`training/tokenizer.py:25-27`) and is
   `'\n'` in `data/tokenizer.json`. Read-only reproduction: encoding
   `'😀 emoji'` returned `[0, 1, 70, 286, 75, 74]` and decoded to `'\n emoji'`;
   encoding `'\t\n'` returned `[0, 0]` and decoded to `'\n\n'`.
   Impact: any emoji, tab, or character absent from the training text is
   silently changed to newline/ID 0, training/eval data containing such text
   is corrupted, and decode cannot restore the original input.

2. **Router treats real token ID `0` as padding, masking real newlines and all
   OOV tokens.** `training/router.py:48-57` computes `mask = (idx != 0)` and
   removes ID `0` from both mean and max pooling. `training/train_router.py:211`
   also pads with `0`, which explains the assumption, but `data/tokenizer.json`
   has no pad token and ID `0` is `'\n'`. Impact: real newlines are ignored by
   routing, and since tokenizer OOV characters also encode to `0`, unknown
   characters are both corrupted at tokenization and dropped as padding.
   Changing this convention affects the trained router checkpoint, so it should
   be fixed together with router retraining.

3. **Router pooling breaks on empty and all-padding input.** In
   `training/router.py:40-58`:
   - Empty `idx` (`T == 0`) produces an empty `x_masked`; `x_masked.max(axis=0)`
     at line 57 raises `ValueError: zero-size array to reduction operation`.
   - Input containing only ID `0` (for example an unknown-character-only user
     message from the bug above) sets `n = 1` at lines 51-52 but leaves
     `x_masked` filled with `-1e9`; line 57 produces an all-`-1e9` max vector
     rather than neutral features. The residual path then carries these huge
     values into logits, yielding arbitrary/saturated routing instead of a
     predictable fallback.
   Impact: `server.py`'s `route_message` checks only `if not ids`, not whether
   all IDs are `0`, so a message such as an emoji reaches the router and gets
   garbage logits (or an exception for an empty encoded list).

4. **`ExpertRegistry` advertises the minimum sequence length but does not
   enforce it before ensemble forward.** `training/expert.py:196-199` defines
   `T` as the minimum across loaded experts, yet `run_ensemble`
   (`training/expert.py:129-131`) and `prefill_ensemble`
   (`training/expert.py:152-154`) pass `prompt_ids` unchanged to
   `model.forward`/`model.prefill`. `JoeBrain.forward` indexes
   `wpe[np.arange(T)]` without truncation (`training/model.py:139`), so a
   prompt longer than an expert's `T` raises an index error. In
   `forward_one_ensemble` (`training/expert.py:184-185`), each model clamps
   positions to its own `T-1` (`training/model.py:445`), so experts with
   different `T` values would diverge in positional context after the shortest
   expert fills. Current experts all have `T=1024`, so this is latent, but the
   registry API claims to handle differing lengths.

### Medium impact

5. **`RouterNet.save()` fails for paths not ending in `.npz`.** At
   `training/router.py:86`, the temp path for a non-`.npz` target is
   `path + ".tmp"`. `np.savez_compressed(tmp, ...)` at line 101 appends
   `.npz` when the temp name lacks that suffix, so it writes
   `<path>.tmp.npz`; `zipfile.ZipFile(tmp)` at line 103 then fails with
   `FileNotFoundError` and leaves a stray `.tmp.npz`. `model.py:365-399`
   already documents this numpy behavior and handles `.npz` separately, but
   `RouterNet.save` did not copy that handling. Current callers use `.npz`
   paths, so current training is unaffected.

6. **Router truncation keeps the last 64 tokens, while training and serving
   truncate the first 64.** `training/router.py:43-45` slices `idx[-self.T:]`.
   By contrast, `training/train_router.py:209-211` truncates encoded messages
   with `ids[:SEQ_LEN]` before padding, `server.py:185-187` and
   `server.py:248-250` truncate with `ids[:64]`, and `training_server.py`
   passes raw `TOK.encode(msg.lower())` to `router.predict` (line 2721), which
   reaches the `[-64:]` branch. Impact: for messages longer than 64 tokens,
   `/router` and `/chat` score the *first* 64 tokens while `ask-all` scores the
   *last* 64, and the router was trained on first-64 prefixes.

7. **`RouterNet.load()` silently accepts incomplete checkpoints and leaves
   random weights in missing parameters.** `training/router.py:113-128` calls
   `cls(V, C, N, T)`, which initializes random `p/m/v`, then replaces only
   arrays whose keys are present and prefixed `p_`, `m_`, or `v_`. Missing or
   truncated parameter entries do not raise; shapes are not checked against
   metadata, and the `NpzFile` is not explicitly closed. Impact: a damaged or
   older checkpoint can load successfully with random weights for missing
   layers, producing silent misrouting.

8. **`forward_one_ensemble` warns on empty caches and then crashes.**
   `training/expert.py:189-193` checks `if not expert_caches` only after the
   loop and then calls `self.blend_logits(all_logits)`. In `blend_logits`
   (`training/expert.py:96-100`), an empty input has no survivors, and
   `np.stack([])` raises `ValueError`. The warning does not prevent the crash
   or return a defined fallback.

### Low impact / misleading

9. **`build()` does not invalidate tokenizer encode caches or merge ranks.**
   `training/train_router.py`-style reuse normally creates a new `Tokenizer`
   and calls `load()`, which resets caches at `training/tokenizer.py:178-179`.
   But `build()` (`training/tokenizer.py:22-83`) does not clear
   `_encode_cache` or `_merge_ranks`; if `encode()` was called before `build()`
   on the same instance, `_encode_chunk()` (lines 104-105) returns stale cached
   IDs and line 115 can look up merges from the old vocabulary.

10. **Expert repetition check comment says top-3 but code checks only top-2.**
    `training/expert.py:82-85` comment says "if top-3 token probs are all
    same", but the condition compares only `sorted_probs[0]` and
    `sorted_probs[1]`; `sorted_probs[2]` is never used. As written it fails an
    expert when just the top two probabilities tie above 0.3, which is not the
    documented behavior.

11. **`RouterNet.save()` lacks the fsync/durability steps used by model
    checkpoints.** `training/router.py:101-109` verifies the zip and renames
    atomically, but unlike `training/model.py:382-399` it does not fsync the
    temp file or parent directory before/after `os.replace`. A crash could
    still expose a check that was not durably written on some filesystems.

## Suspicions / needs verification

- **Tokenizer merge-string collision has no guard.** `build()` at
  `training/tokenizer.py:62-67` assigns `merged = best_pair[0] + best_pair[1]`
  and overwrites `self.vocab[merged] = next_id` without checking whether
  `merged` already exists in `vocab`. If a merge ever produces an existing
  token string through a different decomposition, the old ID remains in
  `id_to_token` while `vocab` points the string at the newer ID, and `size`
  can exceed `len(vocab)`. Current `data/tokenizer.json` has no duplicate
  token strings, but the builder does not enforce this invariant. `load()`
  also sets `self.size = len(self.vocab)` (line 177) rather than validating
  max ID + 1/contiguity, so a collision would be persisted inconsistently.
- **`build()` does not enforce `vocab_size` if base characters exceed it.**
  `training/tokenizer.py:25-29,41-44`: `next_id = len(chars)` and
  `num_merges = vocab_size - len(chars)`. If `len(chars) > vocab_size`,
  `range(num_merges)` is empty and `self.size` ends above `vocab_size`. Current
  tokenizer is exactly 2000 tokens, so no active failure.
- **Expert checkpoints are not validated for shared vocab/shape before
  blending.** `ExpertRegistry._load` (`training/expert.py:30-52`) loads any
  enabled checkpoint without checking that all experts have the same
  `vocab_size` or valid `T`. `blend_logits` (`training/expert.py:119-120`)
  stacks logits with `np.stack`; mismatched vocab sizes would fail there or
  produce misaligned token IDs. Current checkpoints all have `V=2000`, so this
  is a latent configuration hazard.
- **Router label order is not stored in the checkpoint.** `RouterNet` only
  stores `n_experts` (`training/router.py:87-93`); class-name order lives
  separately in `train_router.py:13`, `server.py:179`, and
  `training_server.py:133-135`. They match today, but any reordering would
  silently misroute labels. Verify whether the checkpoint format should carry
  label names or an order hash.
- **Router/tokenizer vocab mismatch is unchecked.** `RouterNet.forward` indexes
  `self.p['wte'][idx]` directly (`training/router.py:47`). If the tokenizer is
  rebuilt with more than 2000 tokens while the router checkpoint remains
  `V=2000`, any new token ID will raise `IndexError` at inference. Current
  tokenizer is exactly 2000 tokens and matches the router header.
- **No current caller of `ExpertRegistry` was found** in `server.py` or
  `training_server.py`; its prefill/decode paths are currently unexercised by
  serving. Confirm whether it is intended as dead/legacy code before spending
  effort on fixes.

## Suggested smallest fixes

1. **Tokenizer OOV/ID-0 consistency:** stop using ID `0` as the unknown
   fallback in `_encode_chunk` (line 127). Either add a dedicated UNK token in
   a future vocab rebuild, or make unknown characters fail/skip explicitly
   instead of silently becoming `'\n'`. Add a round-trip test with emoji,
   tabs, and unicode outside the training character set. Note that changing
   vocab IDs/size requires corresponding model/router updates.
2. **Router padding/empty handling (with retraining if mask changes):** handle
   `T == 0` and `n == 0` explicitly (return neutral/zero pooled features or a
   clear error), and do not mask ID `0` unless the tokenizer actually reserves
   a pad ID. At minimum, if ID `0` must remain padding for compatibility, make
   OOV encoding not emit `0` and document that newline is excluded; then
   retrain/re-save the router if its mask convention changes.
3. **Router truncation consistency:** change `forward()` to truncate the same
   way as training/serving (`idx[:self.T]`) or standardize all callers to
   pass at most `T` tokens. Add a test for a >64-token message.
4. **Router checkpoint robustness:** in `save()`, either assert/require a
   `.npz` path or implement a non-`.npz` branch like `model.py`; add temp-file
   and directory fsync. In `load()`, explicitly verify all expected parameter
   keys and shapes exist and close the `NpzFile`.
5. **Expert length safety:** in `run_ensemble` and `prefill_ensemble`, slice
   `prompt_ids[-self.T:]` (or reject overlong prompts with a clear error) and
   in `forward_one_ensemble` handle empty `expert_caches` by returning an
   explicit error/neutral value instead of reaching `blend_logits([])`.
6. **Tokenizer builder hygiene:** clear `_encode_cache`/`_merge_ranks` at the
   start or end of `build()`; guard against assigning a duplicate `merged` ID;
   validate ID contiguity/`size` on save/load; and decide behavior when
   `len(chars) > vocab_size`.
7. **Expert registry validation:** validate matching vocab size and expose
   clear errors at load time; fix the `quality_check` comment or implement the
   documented top-3 tie check.
