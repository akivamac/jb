# Investigation: new-data priority and overtraining on narrow slices (issue #8)

> Status (2026-12-16): the recent-tail sampler, trailing-group fix, sampler
> instrumentation, and router priority described here have been implemented.
> Current behavior is documented in
> [`../new-data-priority.md`](../new-data-priority.md); this file preserves the
> original read-only investigation.

Scope: read-only investigation. No training was started, no code was changed, and
nothing was committed. Corpus contents were only inspected for format/size;
`.env.local` and `data/api_key` were not touched.

Issue #8 asks that freshly appended examples be learned early, that repeated
training on already-seen early-file data be limited, and that evaluation expose
regressions from overfitting a narrow slice.

## Current behavior

**Data enters the training file by appending.** The reviewed-merge step opens
`<expert>_train.txt` in append mode and writes accepted blocks at the end
(`merge_dirty_data.py:132-152`). The README caps an append at 300 pairs
(`README.md:63-67`). The current corpus sizes are ~1,645-4,163 blank-line
blocks and ~0.5-1.4 MB per expert; none of the current files contain
`prev:`/`train:` markers, so all tokens are loss-bearing
(`training/corpus.py:57-62`). The most recent data commit is
`5d82765` ("Merge gen_14 coding candidates into train (292 blocks) ..."),
consistent with append-at-end.

**The whole file is read once per run.** `train_expert()` resolves
`data/experts/<name>/<name>_train.txt`, reads it in full, and encodes it once
before the step loop (`training/train_expert.py:250-275`). `encode_training_data`
preserves file order and applies no weighting, dedup, or age signal
(`training/corpus.py:44-97`). Data appended after that read is invisible until
a new process starts.

**Sampling is uniform random with replacement over token positions.**
For the default flat path:

- `starts = np.random.randint(0, len(data) - seq_len, size=batch_size)`
- `x_batch = data[s:s+seq_len]`, `y_batch = data[s+1:s+seq_len+1]`
  (`training/train_expert.py:437-443`).

Every valid start offset has the same probability on every step; there is no
epoch, no "seen" counter, no ordering of blocks, and no preference for either
end of the file. The same is true for the base model trainer
(`training/train.py:74-78`, `training/train.py:206-218`).

**Conversation mode changes the sampling unit but not the priority.**
`split_blocks()` (`training/train_expert.py:120-133`) and
`detect_conversation_format()` (`training/train_expert.py:136-147`, true when
>=2 blocks contain >=2 `User:` turns) gate `build_conversation_groups()`
(`training/train_expert.py:150-158`). That function concatenates consecutive
blocks in file order into fixed 4-block groups (CLI default `window=4`,
`training/train_expert.py:578-579`); groups shorter than `seq_len + 1` are
dropped (`training/train_expert.py:312-319`). The loop then samples a group
uniformly and a random start inside it (`training/train_expert.py:431-436`).
Inspection of the ten current corpora: 7 experts take this path (coding, cot,
greeting, horse, python, reptiles, tree) and 3 stay flat (emotion, fish,
knowledge).

**Loss and stopping are aggregate-only.** `loss()` normalizes by the number of
masked-in positions in the batch (`training/model.py:204-248`; same in
`training/model_mlx.py:214-264`). There are no per-block or per-example weights.
`stop_at_loss` uses a 40-step EMA and `stop_sigma` a rolling 40-step window of
batch loss (`training/train_expert.py:117`, `462-491`); neither is slice-aware.
Resume runs use a constant floor LR `RESUME_LR = 1e-4`
(`training/train_expert.py:115`, `321-322`, `456-457`), whereas fresh runs use
cosine LR (`training/train_expert.py:107-112`).

**Dashboard defaults reinforce the pattern.** `_start_training()` defaults to
1000 steps, batch 8, seq_len 128, and `resume=True`
(`training_server.py:612-646`), forces the numpy backend
(`training_server.py:674-675`), and appends `--resume` by default
(`training_server.py:678-679`). A "Data changed since checkpoint — retrain
recommended" hint exists but is only shown when `data_hash` is present *and*
the training file is git-dirty (`training_server.py:898-919`, `1168-1175`;
`training_ui/index.html:3006-3007`, `3051`). It does not trigger a run, does not
compare against a checkpoint-recorded hash, and disappears if the data change
is committed.

## Why new appended data may be seen late

1. **A running job never sees it.** The file is read once at process start
   (`training/train_expert.py:270-275`). Appending while a job runs requires the
   job to finish and a new job to be launched; the dashboard has no automatic
   "data changed" trigger (`training_server.py:612-724`, `1168-1175`).
2. **No ordering exists to prioritize.** The issue's suggested "iterate from
   the end of the training file upward" assumes ordered/epoch-based iteration.
   The current loop samples random offsets with replacement, so moving blocks
   to the front or changing file order alone would have **no effect**. The
   sampling rule itself must change.
3. **New data is a small share of the draw pool.** A typical 100-block tail is
   about 1.7% (python) to 6.6% (fish) of corpus characters; a 300-pair append
   is of similar order. In conversation mode the unit is a 4-block group, so a
   100-block tail becomes ~25 of roughly 410-1041 groups. At 1000 steps ×
   batch 8 = 8000 draws, the *expected* number of tail windows/members is
   nonzero, but there is no guarantee of encountering them early or at all in
   short runs, and the first steps are statistically identical to the last.
4. **A trailing conversation group can be silently dropped.** If an append is
   smaller than a 4-block group, or the final group is shorter than
   `seq_len + 1`, it is filtered out at `training/train_expert.py:314`; those
   new blocks are then never sampled by that run. Actual `seq_len` comes from
   the loaded checkpoint (`training/train_expert.py:279-281`), so the threshold
   may be larger than the CLI default.
5. **Even when sampled, new data is learned slowly on resume.** The dashboard
   default `resume=True` uses the constant `1e-4` floor LR, so a newly appended
   slice gets small per-step updates rather than a fresh warmup/cosine schedule.
6. **Aggregate stopping can end a run before the new slice is learned**, or
   keep it running while old data is overfit; neither stop check looks at
   tail-vs-head loss.

## Risks

- **Overfitting a narrow slice.** Uniform-with-replacement sampling has no cap
  on how many times a block is drawn in a run. A small, distinctive slice can
  dominate gradients, producing memorized/verbatim responses and distorted
  behavior even while overall loss looks healthy — exactly the issue's concern.
  Longer blocks also get more token positions in flat mode (length bias); in
  conversation mode, short groups are sampled as often as long ones, and
  fixed 4-block windows can join unrelated conversations.
- **Near-duplicate amplification.** Merge-time dedup uses a 0.82 similarity
  threshold against existing questions (`merge_dirty_data.py:142-148`), but
  repeated sampling is not deduplicated at train time.
- **Silent evaluation blind spot.** No `*_test.txt` files currently exist for
  any expert, so the dashboard suite falls back to the training file
  (`training_server.py:1368-1408`) and random-samples questions
  (`training_server.py:2371`) with a coarse keyword match (`2383`). Results
  persisted in `data/_eval/` (only `greeting.json` today) can therefore look
  good while a narrow slice regresses; a random sample can also miss the new
  tail entirely.
- **Mode-switch side effect.** If new blocks use `prev:`/`train:` markers,
  `has_context_only` becomes true and `conv_mode` is disabled globally
  (`training/train_expert.py:276`, `306-310`), silently changing sampling for
  the entire corpus. Mask normalization by `mask.sum()`
  (`training/model.py:234-244`) also upweights batches with few trainable
  tokens.
- **Misleading freshness signal.** The retrain hint relies on git dirtiness
  rather than a checkpoint-to-data comparison, so a committed append shows no
  hint.

## Smallest safe change options

Ordered from least to most invasive. None should be applied without the
user's approval; all belong in `train_expert.py`/dashboard helpers, not
`model.py` (high-impact, per `AGENTS.md:28-31`).

1. **Instrument first (no behavior change).** Log sampled block indices or
   token ranges, distinct blocks covered, max repeats, and head/tail loss
   separately to `training.log`. This confirms the hypothesis before changing
   training dynamics and gives a baseline for acceptance criteria.
2. **Optional recent-tail oversampling in the flat sampler.** Add CLI flags
   (e.g. `--recent-blocks N --recent-prob q`, default `q=0` to preserve current
   behavior): with probability `q`, draw a start from the token range covering
   the last `N` blocks (derived from `split_blocks(raw)` already computed at
   `training/train_expert.py:306`); otherwise sample uniformly as today. Keep
   the existing mask logic (`437-443`) intact. This makes "new data early"
   probabilistic and visible without reordering files.
3. **Fix the trailing conversation group.** At `training/train_expert.py:314`,
   merge a short final group into the preceding group instead of dropping it,
   so small appends are never invisible. Optionally oversample the last group
   for the first K steps.
4. **Capped coverage / newest-first pass.** Replace pure random starts with a
   shuffled epoch over block indices, newest blocks first on the first pass,
   plus a per-block `--max-seen` cap. Directly addresses both "seen early" and
   "limit repeated old data", but is a larger behavioral change and needs
   careful handling of context-only blocks and variable block lengths.
5. **Slice-aware evaluation (dashboard only).** Add held-out `*_test.txt` files
   (held-out data is not training data per `README.md:104-106`) with balanced
   old/new questions; run the suite with a fixed seed before and after a run
   and compare per-slice accuracy, not just the aggregate. This is the clearest
   way to expose narrow-slice regressions regardless of which sampler change
   is chosen.
6. **Resume LR policy (separate decision).** If the dashboard default resume
   is kept, consider a short warmup/higher LR for the first steps of a
   new-data run instead of the constant `1e-4` floor. This changes optimization
   behavior and should be discussed, not bundled silently with a sampler fix.

Note: simply prepending new blocks to `*_train.txt` or iterating the file end
to start is **not** a valid fix while sampling is random-offset based.

## Tests/checks to validate

- Unit-test the sampler with a seeded RNG and synthetic blocks: assert the
  configured fraction of early steps falls in the tail range, assert no
  block exceeds `max-seen`, and assert a short trailing conversation group is
  retained. Add alongside `training/test_corpus.py`; run with the same
  interpreter the dashboard uses (`training_server.py:63-67`, which selects
  `/usr/bin/python3` when available — the plain `python3` on this tablet lacks
  numpy).
- Dry validation before any real training: run the instrumented sampler for a
  few steps on a scratch/expert copy and inspect the logged block histogram
  (head vs tail) without saving a checkpoint or pushing. Do not start a real
  training job as part of this investigation.
- Data-pipeline integrity: confirm appends still come only from reviewed
  `dirty-data.txt` with matching SHA-256 and per-block verdicts
  (`AGENTS.md:42-61`, `README.md:9-40`); no direct writes to `*_train.txt`.
- Evaluation: create/check held-out `*_test.txt`, run the dashboard test suite
  with a fixed seed before and after, compare aggregate *and* per-slice
  accuracy, and review `data/_eval/` history. Check that the retrain hint
  appears when data changes even if the change is committed (currently it will
  not).
- Behavior check: use the sample gallery / test chat to look for verbatim
  repetition of the newest slice and for regressions on older questions
  (`training_server.py:3006-3045`, `2333-2412`).

## Open questions

- What defines "new": the last append batch (count is already logged by
  `merge_dirty_data.py:154-157`), the last N blocks/tokens, or a time window?
  Where should that boundary be recorded durably?
- Should newest data be prioritized only for the first K steps, or carry a
  persistent weight? What oversampling probability/cap balances learning new
  data against reusing old data?
- Should conversation grouping be token-budget-based rather than a fixed 4
  blocks, and how should trailing partial groups be handled?
- Is the constant `RESUME_LR` floor intentional for new-data runs, or should
  they get a short warmup?
- Should the dashboard launch a short automatic run after an approved merge,
  or stay manual? Should the retrain hint compare against a hash stored with
  the checkpoint instead of git dirtiness?
- How should context-only (`prev:`/`train:`) new blocks participate in tail
  sampling and per-slice loss reporting, given that they currently disable
  conversation mode globally?
- How should held-out evaluation be stratified (by block age, topic, and
  single- vs multi-turn) so that a narrow-slice regression is reliably visible?
- Do grown checkpoint sequence lengths change the group-drop threshold enough
  to explain missed appends on any expert? (Inspect actual `T` before deciding.)

Would you like me to turn the instrumentation option into a concrete, minimal patch proposal for review?
