# Audit Report: Core Model

## Scope

Files reviewed: `training/model.py`, `training/model_mlx.py` only.

Static review of forward/backward math, masking, loss, Adam, save/load, KV-cache inference,
generation, and stop handling. The stop-mapping defect was reproduced with a pure-Python copy
of `_find_stop`; numpy is not installed in this environment, so numerical gradient checks were
not executed.

## Confirmed issues

### 1. Stop-sequence handling in `_find_stop` never returns a stop position (both backends)

- **Files/lines:** `training/model.py:555-585`, `training/model_mlx.py:534-563`
- **Evidence:**
  - `gen = tokenizer.decode(ids[prompt_len:])` is a plain concatenation of token strings
    (`training/tokenizer.py:148-150`). `i = gen.find(stop)` is the character offset of the
    first occurrence of `stop`.
  - The loop then walks generated tokens, subtracting `len(t)` from `i`, and when
    `len(t) > i` it checks:
    ```python
    decoded = tokenizer.decode(ids[prompt_len:pos])
    if stop in decoded:
        return pos
    ```
    `pos` is the start of the token containing offset `i`, so `decoded` is the text *before*
    the stop. Since `i` came from the first occurrence of `stop`, this condition is false.
  - If the stop begins exactly on a token boundary, `i` reaches `0` at that token, then
    `len(t) > 0` triggers the same false verification. If the loop consumes all tokens, it
    `continue`s to the next stop without returning.
  - Pure-Python repro using the exact function and a concatenating tokenizer returned `None`
    both for a stop split across tokens (`['H','i','\n','User',':','x']`) and for a single-token
    stop (`['H','i','\nUser:','x']`).
  - Secondary defects: stops are checked in list order rather than earliest occurrence (so
    `\nJoe:` before `\nUser:` can be skipped if both appear), and unknown tokens with empty
    `t` skip `pos += 1`, desynchronizing the mapping.
- **Impact:** `generate()` and `generate_fast()` in both files never stop at `\nUser:` or
  `\nJoe:`. They always generate up to `max_new` tokens (unless the caller truncates), so model
  output can run into another speaker turn. The docstrings claiming early stopping are wrong.

### 2. KV-cache inference uses wrong positions once the context window slides (both backends)

- **Files/lines:** `training/model.py:434-491` (especially `445`, `469-471`) and
  `587-604`; `training/model_mlx.py:425-469` (especially `429`, `447-449`) and `565-585`.
- **Evidence:**
  - `forward_one` embeds the new token with `p['wpe'][pos]`, where
    `pos = max(0, min(position, self.T - 1))` (`model.py:445`, `model_mlx.py:429`). Past keys
    already have their old positional embeddings baked into cached K/V.
  - When the cache exceeds `T`, it is trimmed to the last `T` entries (`model.py:469-471`,
    `model_mlx.py:447-449`) without re-indexing or re-embedding the retained tokens.
  - `generate_fast` computes `pos = len(ids) - 1` using the absolute token count
    (`model.py:603`, `model_mlx.py:583`). After `T` tokens, every new token receives position
    `T - 1`, while surviving cache entries keep older absolute positions (e.g. `1..T-1`).
  - `generate` (the full-forward path) instead re-embeds `ids[-self.T:]` at positions
    `0..T-1` every step (`model.py:541-543`, `model_mlx.py:518-520`). These are different
    position assignments for the same token context.
  - For prompts longer than `T`, `generate_fast` prefills `ids[-T:]` at positions `0..T-1`
    (`model.py:592`, `model_mlx.py:570`) but still uses the full prompt length for `pos`, so the
    mismatch starts immediately after the first generated token.
- **Impact:** `forward_one` / `generate_fast` diverge from `forward` / `generate` and from the
  training-time absolute-position convention whenever the conversation exceeds `T` tokens.
  This also affects `training/expert.py`, which uses `prefill_ensemble` and
  `forward_one_ensemble` for serving: long chats decode with corrupted/sliding position
  information.

### 3. `loss()` penalty is applied to masked positions and is absent from the returned loss

- **Files/lines:** `training/model.py:214-227`, `235-247`; `training/model_mlx.py:227-237`,
  `242-262`.
- **Evidence:**
  - The mask is applied to `log_probs` and `dlogits`, then `penalty_ids` adds
    `penalty_weight / N` to the penalized-token logit gradient unconditionally:
    `model.py:225-227` (`dlogits[:, pid] += ...`) and `model.py:245-247`
    (`dlogits[:, :, pid] += ...`); MLX does the same at `255-262` after masking.
  - Positions with `mask == 0` therefore still receive a penalty gradient, even though the
    contract says mask `0.0` positions are skipped.
  - The added penalty is not included in the returned `loss`, so the reported loss and the
    gradient disagree.
  - The gradient is a constant `+penalty_weight / N` added to the raw logit index, not the
    derivative of a probability/log-probability penalty; it pushes the logit down indefinitely
    without a corresponding bounded loss term.
- **Impact:** Currently latent (no callers in the repo pass `penalty_ids`), but any use with
  `prev:` masked context corrupts gradients on context tokens, and any loss logging/early-stop
  check omits the penalty contribution.

### 4. Non-positive temperature produces NaN and falls back to uniform random sampling

- **Files/lines:** `training/model.py:544-547`, `593-596`, `605-608`;
  `training/model_mlx.py:521-526`, `571-576`, `585-590`.
- **Evidence:** Logits are divided by `temperature` with no guard. With `temperature=0`, the
  division yields `±inf`/`NaN`; softmax then yields `NaN`, and the `np.isfinite(probs)` fallback
  replaces the distribution with a uniform vector instead of doing greedy argmax (or raising an
  error).
- **Impact:** Callers using `temperature=0` for deterministic/greedy decoding silently get
  uniform random tokens.

### 5. `generate_fast(max_new=0)` still emits one token

- **Files/lines:** `training/model.py:592-602`, `training/model_mlx.py:570-582`.
- **Evidence:** The prefill samples and appends the first token before entering
  `for _ in range(max_new - 1)`. For `max_new=0`, `generate` returns only the prompt, while
  `generate_fast` returns the prompt plus one sampled token.
- **Impact:** Edge-case API inconsistency; callers probing max-length 0 get an unexpected token.

### 6. Save durability/verification is incomplete outside `model.py`'s NPZ branch

- **Files/lines:** `training/model.py:367-399` vs `400-416`;
  `training/model_mlx.py:372-414`.
- **Evidence:** `model.py`'s NPZ branch fsyncs the temp file and parent directory and CRC-checks
  before `os.replace`. The JSON branch has no fsync/verification despite the comment above
  `save()` describing verification generally. `model_mlx.py`'s NPZ branch performs CRC
  verification and `os.replace` but never fsyncs the file or directory.
- **Impact:** Lower crash/power-loss durability on MLX and JSON saves; not a format-compatibility
  bug. NPZ/JSON key names and config fields are otherwise consistent between the two files by
  inspection.

## Suspicions / needs verification

- **Float32 probability sum vs `np.random.choice` (model.py only):** `model.py` passes raw
  float32 softmax probabilities to `np.random.choice(...)` (`545-548`, `594-597`, `606-609`);
  `model_mlx.py` explicitly casts to float64 and renormalizes before sampling
  (`523-527`, `572-577`, `586-591`). Depending on numpy version and vocabulary size, the
  float32 sum may deviate enough from 1.0 to trigger `ValueError: probabilities do not sum to 1`.
  Not verified here because numpy is unavailable in this environment.
- **MLX lazy evaluation coverage:**
  - `model_mlx.py:468` evaluates only `logits` in `forward_one`, not `new_kv`. Repeated decode
    steps could retain a growing lazy concatenation graph for `new_kv` until memory/latency
    climbs.
  - `model_mlx.py:211` evaluates block-cache arrays but not `cache['x_final_pre_ln']` /
    `cache['x_final']`; these are ancestors of `logits`, so they are likely materialized, but
    worth checking with a gradient/save-load test on the Mac.
- **fsync on read-only file descriptor:** `model.py:383-384` opens the checkpoint `'rb'` and
  calls `os.fsync`. This worked in the Android/Termux environment, but POSIX behavior/portability
  across platforms (notably macOS) may differ; standard practice is to fsync a writable fd.
- **`load()` random initialization side effect:** Both `load()` methods construct a fresh
  `JoeBrain(**cfg)` (drawing random weights) before overwriting `p/m/v`. This consumes global
  `np.random` state and makes sampling immediately after load depend on the load path. Low
  severity, but easy to eliminate by initializing without randomness or using a dedicated
  loader.
- **No explicit `T <= self.T` validation in `forward`:** `forward` indexes `wpe` with
  `np.arange(T)`/`mx.arange(T)` without checking sequence length. NumPy raises `IndexError`;
  MLX out-of-bounds gather behavior should be verified (may not fail cleanly). Callers currently
  slice/truncate, but a direct call with `T > seq_len` is unsafe.
- **Minor dead/misleading code:** `model.py:536` `TOK = tokenizer.id_to_token` is unused;
  `model_mlx.py:11` docstring says the loss uses `where()` but the implementation uses equality
  casts; `_find_stop` docstrings in both files claim a fallback verification that is not
  functionally present.

## Suggested smallest fixes

1. **Stop handling:** Replace the token-boundary loop with a cumulative token-length offset
   table over `ids[prompt_len:]`; find the earliest matching stop among all `STOPS`, map its
   char offset to the token index whose decode excludes the stop (handle exact-boundary and
   mid-token cases), and return that cut. If mid-token stops must be excluded char-accurately,
   have `generate`/`generate_fast` trim the decoded string at the char offset rather than only
   returning a token cut.
2. **KV-cache positions:** Either remove the silent clamp/sliding behavior or, once the context
   reaches `T`, rebuild K/V with `prefill(context[-T:])` whenever the window slides (and/or
   fall back to full-context `forward` for steps beyond `T`). Also use the truncated context
   length consistently for `pos`, and reject or explicitly document `position >= self.T`.
3. **Penalty:** Multiply/add penalty gradients only at unmasked positions (or apply mask to the
   penalty term as well), include the penalty term in the returned loss if it is meant to be
   optimized, and ideally derive the penalty from probabilities (e.g. penalize
   `log p(pid)` or `p(pid)` with its proper gradient) instead of a constant logit gradient.
4. **Temperature/max_new guards:** Handle `temperature <= 0` with `argmax` greedy decoding (or
   raise `ValueError`); return `tokenizer.decode(ids)` immediately in `generate_fast` when
   `max_new <= 0`.
5. **MLX eval and numpy sampling:** Add `new_kv` arrays to `mx.eval(...)` in `forward_one`;
   in `model.py` cast/renormalize probabilities to float64 before `np.random.choice` as MLX
   already does.
6. **Save durability:** Mirror `model.py`'s fsync/CRC/dir-fsync into `model_mlx.py` and the JSON
   branch of `model.py`, and consider fsyncing via a writable file handle for portability.
