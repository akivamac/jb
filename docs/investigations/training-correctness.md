# Training Correctness Investigation (Issue #9)

## Scope

Read-only investigation of the expert training path to answer: how to verify the model is trained on the intended examples and that expected weights update.

No code was changed. No training was started. No commit/push was made.

## Current Training Path

### Entry points / orchestration

- `training/train_expert.py` is the training entry point (`main` parses args at ~760-833 and calls `train_expert()` at ~835-859). It trains one expert at a time.
- `training_server.py` dashboard starts training via `_start_training()` (~612-739), spawning `python training/train_expert.py --backend numpy --name ... --steps --lr --batch --seq_len [--resume] [--save N] [--push N|0] [--log N] [--sample N]` (cmd built at ~674-689). The server does **not** pass `--window`, `--conversations`, `--dim/--heads/--layers`, `--stop-at-loss`, `--stop-sigma`, or `--tag`; those use train_expert defaults when launched from dashboard.
- Dashboard state/log parsing: `get_expert_info()` reads model metadata, train-line count, last data row, lock/PID, queue state (~1045-1190). Loss chart/history comes from `training.log` via `/api/logdata` (~1952+). Samples are generated via `training/panel_sample_gallery.py` (`/api/samples`, ~2999-3017), not from the training process.

### Data source

- Training text is only `data/experts/{name}/{name}_train.txt` (`data_path` at ~317-323 in `training/train_expert.py`). Missing file is a hard error.
- Shared tokenizer is required at `data/tokenizer.json` (~325-331); loaded with `Tokenizer.load(TOK_PATH)`.
- Raw file is read as-is (`raw = f.read()`), then encoded by `corpus.encode_training_data(tok, raw)` (~333-339).

### Target/mask construction (`training/corpus.py`)

- `_split_blocks()` splits on blank lines (3-17). `_context_parts()` detects standalone `prev:` / `train:` markers per block and validates exactly one `prev:` then one `train:` section, both non-empty (20-45).
- `encode_training_data()` (48-103):
  - If **no** block has `prev:`/`train:` markers, it encodes the whole raw corpus as one token array and returns `target_mask = ones(len(tokens))` (legacy behavior: every next-token target is trained) (~64-72).
  - If any block has markers, it encodes block-by-block. For marker blocks it builds `prefix = "prev:\n{prev}\ntrain:\n"`, encodes prefix+train text, and sets mask to `0` for prefix tokens and `1` for train tokens (~81-92). For non-marker blocks in a mixed file it keeps full ones mask (~74-79).
  - Blocks are joined with encoded `\n\n` separators; separator mask is `0` when either adjacent block is context-marked, else `1` (~94-102).
- `train_expert.py` sets `has_context_only = not np.all(target_mask)` (~339) and prints a context-only notice when masking is active (~370-371).

### Batch construction (`training/train_expert.py`)

- Data length guard: requires `len(data) >= seq_len + 10` (~354-356).
- Conversation mode (`conv_mode`) is enabled only when there is no context-only masking and either `--conversations` is forced or `detect_conversation_format()` sees >=2 multi-turn blocks (`turns >= 2` and multi-block count >=2) (~358-369, 28-55).
- Conversation mode builds `conv_groups` by tokenizing each split block (`tok.encode('\n\n'.join(b))`) and concatenating consecutive blocks in windows of `--window` (default 4), then drops groups shorter than `seq_len+1` (~60-69, 369-378). It logs "WINDOW ignored (flat data)" when window is set but conv mode is not used (~413-416).
- Per step (`for step in range(1, steps+1)` ~459):
  - If `conv_groups` active: pick random group indices per batch item, random start inside group, build `x_batch/y_batch` as contiguous slices, set `batch_mask=None` (~518-525).
  - Else (flat mode, including context-only corpora): pick random starts over the full encoded `data` array, build `x_batch=data[s:s+seq_len]`, `y_batch=data[s+1:s+seq_len+1]`; if context-only, `batch_mask = target_mask[s+1:s+seq_len+1]` else `None` (~526-533).
- Important alignment: mask is applied to `y` (next-token targets), not `x` (`train_expert.py` ~533; model loss uses same mask shape as targets, `model.py` ~204-247).

### Forward/loss/backward/update (`training/model.py`, NumPy backend)

- `JoeBrain` is a small GPT-style transformer: token+position embeddings, `L` pre-norm blocks (causal self-attention + GELU FFN), final layer norm, tied output projection to `wte` (`logits = x @ p['wte'].T + p['proj_b']`) (~123-202).
- `forward()` supports batched `(B,T)` input, builds causal mask, caches activations needed for manual backward (~123-203).
- `loss()` computes cross-entropy over targets. For batched input it flattens batch/time for normalization: `log_probs = -log(p[target])`; if mask provided, multiplies log_probs by mask and sets `N = max(mask.sum(), 1)`; loss is masked sum / N. `dlogits` gets `p-1` at targets, is multiplied by mask, divided by N. Optional `penalty_ids` adds positive gradient to selected token logits (not used by train_expert) (~204-249).
- `backward()` accumulates gradients into `self.g` for all parameters (output/proj_b, tied wte, final LN, each block's FFN+attn+LNs, token/pos embeddings) (~250-336). `zero_grad()` zeroes accumulators each step (`train_expert.py` ~516, model ~337-339).
- `step()` applies global-norm gradient clipping (`clip=1.0` default), then Adam update with bias correction for all params in `self.p` (~341-359). `model.t` is incremented per optimizer step.
- `train_expert.py` skips non-finite losses (counts/logs `NAN`, zeroes grads, `continue` without optimizer step) (~537-545). LR is cosine with warmup for fresh runs, constant `RESUME_LR=1e-4` for `--resume` (~479-481, 548-549).

### What parameters update

- All model parameters in `self.p`: `wte`, `wpe`, `ln_f_*`, `proj_b`, and per-layer `ln1/ln2`, `qkv_w/b`, `attn_proj_w/b`, `fc_w/b`, `fc2_w/b` (initialized in `_init_weights`, ~80-121). There is no freezing/selective training.
- Weight tying means `wte` receives gradient both from input embedding lookup (`np.add.at(g['wte'], idx, dx)`, backward ~335) and output projection (`g['wte'] += dlogits... @ x_final...`, backward ~263-266).
- On fresh load of an existing checkpoint without `--resume`, train_expert resets Adam state (`t,m,v`) but keeps weights (~346-353). On `--resume`, it keeps weights and Adam state (`load()` restores them, model ~494-533) and forces constant LR.

### Checkpointing / observability already present

- Atomic checkpoint save writes temp `.npz`, fsyncs, zip-verifies, renames (`model.save`, ~361-424). Checkpoint contains config, params, Adam moments/step.
- Training log records command/start/resume, per-`log_every` CSV rows `step,loss,lr,steps_per_sec,timestamp`, sample markers, pause/resume, goal/divergence/NAN/finish events (`train_expert.py` ~393-417, 567-587, 602-613). Console progress is also emitted.
- Samples during training use `model.generate_fast(tok, "\n", max_new=20, temperature=0.8)` every `sample_every` steps (~589-597). Inference generation stops at `\nUser:` / `\nJoe:` markers (`model.generate/_find_stop/generate_fast`, ~534-640).
- Server/UI exposes running state, parsed loss/speed/LR, loss chart, raw log stream, test chat, ask-all, sweep, tokenization, sample gallery, etc. (`training_server.py` handlers around ~1482-1715, 1952+, 2999+).

## Gaps / Risks That Could Explain "Right on One Thing, Wrong on Another"

1. **No explicit train/eval split and no fixed regression eval during training.** Reported loss is only mean of recent random training batches (`np.mean(losses[-log_every:])`, train_expert ~567-577). A model can memorize frequent/local patterns and still fail a specific prompt shape.

2. **Random contiguous-window sampling can miss or underweight important examples.** Flat mode samples `batch_size` random starts per step over the whole token stream (~527-533). Small/important blocks may be seen rarely; large/repeated regions dominate. There is no epoch accounting, per-example coverage, or deterministic replay.

3. **Training target includes all tokens in normal corpora (including `User:` text).** For legacy/non-marked data, `target_mask` is all ones (`corpus.py` ~67-72). For mixed files, unmarked blocks also get ones (~74-79). In conv mode, `batch_mask` is `None` (~518-525), so every token in sampled windows is trained. The model therefore learns to predict user turns/markers too, not only Joe answers, which can dilute answer-style behavior.

4. **Masking semantics are easy to misread and not surfaced.** `prev:`/`train:` masking is implemented, but only by convention in data. There is no tool/output showing decoded masked vs unmasked spans, mask ratio, or "this exact target string is/is not trained". A malformed or unintended block layout can silently fall back to full training when no markers are present at all.

5. **Conversation mode changes token distribution and can cross example boundaries in unintended ways.** Conv grouping tokenizes blocks separately (`tok.encode('\n\n'.join(b))`) and concatenates groups without inserting the same `\n\n` separator semantics used by corpus encoding (~60-69). Conv mode is also disabled whenever any context-marking exists (~364-367), so mixed/marked corpora cannot use conv grouping.

6. **Prompt/format mismatch risk between training and evaluation.** Training learns next-token on raw corpus text; dashboard test chat can build prompts as `User: ... / Joe:` history windows (`build_prompt` in `training_server.py`, ~248+; test path ~2207-2235). If corpus formatting differs from serving/test prompt format, the model may perform well on in-distribution continuations but poorly on the tested prompt shape.

7. **No visibility into which exact samples/targets were seen.** The loop logs only aggregate loss/lr/speed and occasional generated samples. It does not log batch token IDs, decoded x/y/mask windows, or per-example loss.

8. **No weight-update diagnostics.** There is no check that gradients are non-zero for expected layers, no before/after parameter norm delta, no per-layer grad norm, and no optimizer-state inspection beyond saving `t/m/v`. A bad mask (all zeros), NaN skip path, wrong data file, or constant-LR resume surprise could produce little/no useful learning.

9. **Backend/config drift can change behavior.** train_expert defaults to MLX backend (`--backend` default mlx, ~818-824; `get_model_class()` ~88-96), while dashboard forces `--backend numpy` (~675). The two implementations expose the same high-level API but are different code paths (`training/model.py` vs `training/model_mlx.py`, both have mask-aware loss). A correctness check should confirm the active backend.

10. **Reproducibility gaps.** No RNG seed is set/logged for Python/NumPy/MLX sampling. Batch composition and dropout-like effects are absent, but random window selection and sampled generation make runs hard to reproduce exactly.

11. **Possible no-op/low-signal batches are not surfaced.** `loss()` normalizes by `max(mask.sum(), 1)` (`model.py` ~216-220, 235-240), so an all-masked window would produce zero loss/zero masked gradient contribution but still count as a processed step; this is not reported.

12. **Checkpoint/resume semantics can surprise.** Resuming preserves weights+Adam moments but forces `RESUME_LR=1e-4` (~349-353, 479-481). Starting from an existing checkpoint without `--resume` keeps weights but resets optimizer moments/t (~346-353). Both are plausible, but neither is emitted as a structured "what changed" diagnostic.

## Concrete Diagnostics to Add (Smallest First)

1. **Data/mask audit (no training run).**
   - Add a small CLI/script or dashboard action to report for a selected expert: data path, char/token counts, block count, context-marked block count, mask ratio (`target_mask.mean()`), number of fully-masked separator spans, and whether conv mode would activate.
   - Decode and print a few random windows showing `x`, `y`, and which `y` positions are masked (with token IDs and detokenized text). This directly verifies "intended examples are in training targets".
   - Files to hook: `training/corpus.py` (`encode_training_data`), `training/train_expert.py` (sampling logic), optionally a new read-only tool under `training/`.

2. **Deterministic batch trace / one-batch probe.**
   - Add `--seed` and optional `--dump-batches N` to log the first N sampled windows (start indices, group id if conv mode, decoded target tokens where mask==1).
   - Add `--overfit-one-batch` / `--fixed-start` mode: sample one batch, repeat it for N steps, and log loss curve. Expected result: loss should drop sharply if targets/gradients/optimizer are wired correctly.
   - Files: `training/train_expert.py` (step loop around ~459-557), optionally `training/model.py` only if instrumentation helpers are added.

3. **Weight/gradient update proof.**
   - Before training (and periodically, e.g. every log interval), record cheap stats: global param norm, per-module norm (`wte`, `wpe`, final LN, each layer qkv/proj/ffn), and grad norm before clip/after clip.
   - Log delta from previous snapshot (`||p_t - p_{t-k}||`) and max-abs update for selected params. For overfit-one-batch, assert non-zero delta on attention/FFN/output-related weights.
   - Files: `training/train_expert.py` around `zero_grad/backward/step` (~516-550); `training/model.py` can expose helper methods but avoid behavior changes.

4. **Mask/target sanity assertions in training loop.**
   - Log once per run: `trainable_tokens`, `total_tokens`, `trainable_fraction`, and sample count of windows whose mask sum is zero.
   - If a batch has zero trainable targets (`batch_mask` present and sum==0), warn/count it explicitly.
   - Files: `training/train_expert.py` after encoding (~333-341) and in batch assembly (~526-545).

5. **Fixed evaluation hook (small, deterministic).**
   - Add an eval set (a few held-out prompt/expected-response pairs, or a fixed slice/file) evaluated every N steps with greedy decode and logged loss/perplexity on answer tokens only.
   - Keep it separate from training data and make it optional/configured per expert. This catches "loss down but target prompt still wrong".
   - Files: `training/train_expert.py` (new optional eval block), `training_server.py`/UI only if surfacing is wanted later.

6. **UI-facing diagnostics (after CLI probes).**
   - Surface in dashboard/log view: active backend, data hash/path, mask ratio, trainable token count, conv/flat mode, window size, LR schedule (cosine vs constant resume LR), and last N decoded training targets.
   - Add a "dry-run inspect batch" action that does not step optimizer.
   - Files: `training_server.py` (`_start_training` metadata/log parsing), `training_ui/index.html` (display), plus a read-only inspection endpoint.

## Suggested First Debug Sequence For a Specific "Right/Wrong" Case

1. Confirm the exact `*_train.txt` block containing the failing case and whether it is encoded as trainable (`prev/train` vs legacy, mask==1 on the Joe/target tokens).
2. Run a dry-run batch dump with fixed seed and verify sampled windows include that case's tokens as `y` targets.
3. Run overfit-one-batch on a window containing the case; verify loss drops and sampled generation changes toward target.
4. If overfit works but normal training fails, inspect data balance/coverage and prompt-format mismatch; if overfit fails, inspect mask alignment, gradients, and backend-specific loss/backward.
