# New-Data Priority

Date: 2026-12-16
Scope: current sampler and router behavior from `training/train_expert.py`,
`training/train_router.py`, the dashboard launch paths, and their tests. This
supersedes the original read-only investigation in
`docs/investigations/training-data-priority.md`.

Both trainers prioritize recently appended data by default so fresh reviewed
blocks are learned early without changing the on-disk corpus format.

## Expert trainer (`training/train_expert.py`)

New flags and defaults:

| Flag | Default | Meaning |
|---|---:|---|
| `--recent-blocks N` | `100` | Last N blank-line corpus blocks are the recent tail; `0` disables |
| `--recent-prob P` | `0.5` | Probability a batch draw comes from the recent tail; `0` restores uniform sampling; must be `0..1` |
| `--recent-steps K` | `0` | Apply recency bias only for the first K steps; `0` means all steps; must be `>= 0` |

`recent_block_boundary(total_blocks, recent_blocks)` defines the tail as blocks
`[max(0, total_blocks - recent_blocks), total_blocks)`. The behavior is
performed independently for each item in a batch:

- **Flat mode:** valid start offsets whose token window overlaps the recent
  tail are collected (`recent_flat_min_start`: recent block's first token minus
  `seq_len`, clipped to valid bounds). With probability `recent_prob` a draw is
  taken uniformly from those recent starts; otherwise it is taken uniformly
  from all valid starts. With context-only (`prev:`/`train:`) corpora, valid
  starts are limited to windows containing at least one trainable target token,
  and recent starts are intersected with that set.
- **Conversation mode** (auto-detected by `detect_conversation_format` or
  forced with `--conversations`): groups containing at least one recent block
  are recent groups. With probability `recent_prob` a group is drawn from the
  recent groups; otherwise from all groups; then a valid start offset is drawn
  inside the chosen group. Context-only masking is supported in this path too
  (starts must contain unmasked target tokens).
- `recent_prob <= 0`, or no sampleable recent windows, uses the exact uniform
  RNG call pattern (preserves legacy uniform sampling).
- `--recent-steps K` turns the bias probability to `0` after step `K`, falling
  back to uniform for the rest of the run.

### Trailing conversation group fix

`build_conversation_groups_with_meta()` previously could leave a short final
group that was filtered out. It now:

- merges a trailing partial group (fewer than `window` blocks) backward into the
  preceding group;
- when `min_tokens` is supplied (`seq_len + 1` during training), keeps merging
  the last group backward until it meets the token minimum or only one group
  remains.

Groups that are still shorter than `seq_len + 1` are filtered; if no groups
remain, training falls back to flat sampling. Block token spans are tracked for
coverage instrumentation and recent-tail selection.

### Sampler logging

`SamplerStats` tracks recent draws, total draws, distinct blocks hit, and the
maximum per-block repeat count; it does not affect loss or sampling. Startup
prints and records a `RECENT:` line in `training.log` describing enabled,
disabled, or inactive priority (tail blocks, probability, recent groups/starts,
and step scope). At `--log` intervals and at the end, console output and
`training.log` include lines like:

```text
sampler: recent-tail 123/400 draws (30.8%), distinct blocks 87/410, max block repeats 14
# [...] SAMPLER step 100: ...
# [...] SAMPLER FINAL: ...
```

### Commands

```bash
python3 training/train_expert.py --name greeting --steps 2000
python3 training/train_expert.py --name greeting --steps 2000 --recent-prob 0
python3 training/train_expert.py --name greeting --steps 2000 --recent-blocks 100 --recent-prob 0.5 --recent-steps 200
```

## Router trainer (`training/train_router.py`)

- `--recent-blocks` defaults to `50` and is validated `>= 0`; `0` disables
  recency priority. The tail is the last N raw `User:` messages (in file order,
  lowercased/stripped) from each expert's `<expert>_train.txt`.
- `select_examples_for_class()` targets `TARGET_PER_CLASS = 300` unique
  augmented examples per expert:
  - Recent messages are deduplicated preserving latest occurrence, then their
    valid augmentations (non-empty, stripped/lowercase, shorter than
    `MAX_EXAMPLE_LEN = 80`) are selected first, round-robin across source
    messages so one message cannot dominate the tail.
  - Recent examples fill up to `RECENT_TARGET_SHARE = 0.5` of the class target
    (150 of 300), with per-source cap
    `max(1, int(target * MAX_RECENT_SOURCE_SHARE))` (`0.25` => 75 of 300).
  - Older examples (augmentations not already produced by the recent union)
    fill the remainder without replacement. If an older pool is too small, the
    leftover slots go back to the recent tail while still respecting the
    per-source cap. Results are unique.
- `build_dataset()` seeds `np.random` with `seed=42`, builds each class with
  the same selection rule, sorts each class's examples, then shuffles all
  examples; per-expert counts are balanced at 300 when data/augmentations
  suffice, and repeat runs with the same seed are deterministic.

```bash
python3 training/train_router.py
python3 training/train_router.py --recent-blocks 0
```

## Dashboard defaults inheritance

The training dashboard (`training_server.py`) launches
`training/train_expert.py` without passing any recent-sampling flags, and its
router retrain handler launches `training/train_router.py` with no arguments.
Therefore both use the defaults above unless launched manually with explicit
flags. Pass `--recent-prob 0` (expert) or `--recent-blocks 0` (router) to opt
out; tune the other flags when running the scripts directly.

## Tests

- `python3 -m unittest training/test_recent_sampler.py` — flat and conversation
  recency rates, exact uniform behavior at probability 0, context-only
  mask-aware starts, trailing-group merge, `SamplerStats`.
- `python3 -m unittest training/test_train_router.py` — recent-tail inclusion,
  per-source caps, old-data fallback, recent-blocks=0 behavior, dedupe across
  pools, deterministic balanced dataset construction, CLI defaults/validation.
