# New-Data Priority

Date: 2026-12-16
Scope: current sampler and router behavior from `training/train_expert.py`,
`training/train_router.py`, the dashboard launch paths, and their tests. This
supersedes the original read-only investigation in
`docs/investigations/training-data-priority.md`.

The expert trainer prioritizes recently appended data by default so fresh
reviewed blocks are learned early without changing the on-disk corpus format.
The router trainer instead trains raw-first with a held-out raw-message
validation split; recent-message priority is opt-in.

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

- The default router dataset is raw-first. Raw `User:` messages from each
  expert's `<expert>_train.txt` are lowercased/stripped, deduplicated, and
  exact cross-class duplicates are resolved before augmentation (later experts
  in `EXPERTS` are treated as more specific, e.g. emotion over greeting, fish
  over knowledge, python over coding). The old collision-heavy generic
  templates are replaced by small, clean, class-specific keyword prompts.
- `split_raw_messages(raw_by_expert, seed=42, val_frac=RAW_VAL_FRAC)` holds out
  `RAW_VAL_FRAC = 0.2` of each expert's raw messages before augmentation. The
  default `train()` split uses the remaining 80% and never trains on held-out
  raw prompts or matching generated strings (`exclude_messages`); validation
  prints raw held-out accuracy. Pass `--val-frac 0` to disable the holdout and
  train on all raw messages.
- `build_dataset()` targets `TARGET_PER_CLASS = 1500` label mass per expert:
  about 90% real raw `User:` messages plus `AUGMENT_TARGET_SHARE = 0.1` clean,
  class-specific keyword prompts from `class_keyword_augmentations()`.
  `augment(msg, expert)` returns the raw message plus only those class-specific
  keyword prompts (never generic cross-class topic templates); for `knowledge`
  this also includes the small `GENERIC_KNOWLEDGE_FALLBACKS` set
  (`what is something/what is that/this/it` and `what's ...` variants), which
  are selected first within the knowledge augmentation budget. Generated
  strings are lowercase, shorter than `MAX_EXAMPLE_LEN = 80`, and dropped if
  they collide with another class's raw message or are generated by more than
  one class. `--recent-blocks N` (default `0`) optionally prioritizes raw
  messages from the last N lines of each file; recency is not used by default.
- `select_examples_for_class()` remains available for legacy/unit coverage of
  the round-robin recent-tail sampler and per-source caps
  (`RECENT_TARGET_SHARE = 0.5`, `MAX_RECENT_SOURCE_SHARE = 0.25`), but the
  default dataset uses raw-first selection.
- Mixed-intent samples: `--mixed-samples` defaults to
  `DEFAULT_MIXED_SAMPLES_PER_EXPERT = 100` for non-greeting experts and is
  validated `>= 0`; `0` disables both raw-message mixed rows and targeted
  generic probes. `build_mixed_examples()` combines existing deduplicated raw
  `User:` messages with greeting prefixes (`hi, `, `hi! `, `hey, `, `hey! `,
  `hey joe, `, `hello, `, `hello! `, `good morning/afternoon/evening, `),
  samples without replacement, and globally dedupes prompts. No new expert
  content is invented there. `build_targeted_mixed_examples()` adds small,
  topic-free greeting+content probes from `GENERIC_MIXED_PROBES`
  (`hi, what is something?`, `hey, what is that?`, `hey, what are scales?`,
  `hey joe, what is a fish?`, `good morning, how do fish breathe?`, ...) with
  both punctuated and bare question forms; `build_dataset()` merges them when
  `--mixed-samples > 0` and drops prompts colliding with raw data. Each mixed
  row gets a soft label vector with `0.5` on `greeting` and `0.5` on the other
  expert. Single-label targets are reduced by the mixed soft-label mass so
  every class retains the same total label mass (`TARGET_PER_CLASS`) and
  greeting does not dominate.
- `build_dataset()` uses a local `seed=42` `RandomState`, sorts each class's
  examples, shuffles deterministically, and repeats identically with the same
  seed. Per-expert label mass stays balanced when enough data/augmentation is
  available; printed totals sum soft label mass.
- CLI defaults: `--recent-blocks 0`, `--mixed-samples 100`,
  `--target-per-class 1500`, `--steps 3000`, `--val-frac 0.2`, `--lr 1e-3`,
  `--weight-decay 1e-4`, `--label-smoothing 0`, `--init-from` off. Passing
  `--init-from <checkpoint>` warm-starts from a saved router and resets Adam
  state for a short lower-LR tuning run.

```bash
python3 training/train_router.py
python3 training/train_router.py --mixed-samples 0
python3 training/train_router.py --target-per-class 1500 --steps 3000
python3 training/train_router.py --val-frac 0
python3 training/train_router.py --init-from <checkpoint> --steps 500 --lr 2e-4
```

## Router evaluation (`training/eval_router.py`)

`python3 training/eval_router.py --per-class 80` loads the router checkpoint,
splits raw messages with the same `split_raw_messages()` rules, and reports
held-out raw top-1 accuracy/confusion plus targeted edge prompts. Its
`route_message_like_server()` calls the same shared helper as `server.py`'s
`route_message()`.

## Shared routing fallbacks (`training/routing.py`)

`training/routing.py` centralizes routing post-processing used by `server.py`
and `training/eval_router.py`:

- Punctuation-only messages (`...`, `???`) route to `knowledge` (or `cot` if
  knowledge is unavailable) without calling the model.
- Topic-free generic content questions (`what is something/that/this/it`,
  `what's that/this/it/something`, optionally `for`) route to `knowledge`.
- If a message starts with a greeting prefix (`hi`, `hey`, `hello`,
  `good morning/afternoon/evening`, optional `joe`/`there`, with punctuation)
  and has remaining content, the remainder is classified on its own. A
  confident, meaningful non-greeting remainder (or a generic content question)
  is blended 50/50 with `greeting`, even when the raw model top class is
  already the content expert. Pure pleasantries (`hi, how are you?`,
  `how's it going?`, `what's up?`, `thanks`) do not trigger the fallback.
- `split_greeting_prefix()`, `is_pure_greeting_remainder()`,
  `is_generic_content_question()`, `select_experts()` (top <= 0.7 single vs
  top-2 with second > 0.15, squared weights) and `route_message_details()` are
  pure/testable helpers; `available` restricts fallbacks to loaded experts.

## Dashboard defaults inheritance

The training dashboard (`training_server.py`) launches
`training/train_expert.py` without passing any recent-sampling flags, and its
router retrain handler launches `training/train_router.py` with no arguments.
Therefore both use the defaults above unless launched manually with explicit
flags. Pass `--recent-prob 0` (expert) to opt out of recency bias; for the
router, recency priority is already off by default and mixed rows can be
disabled with `--mixed-samples 0`.

## Tests

- `python3 -m unittest training/test_recent_sampler.py` — flat and conversation
  recency rates, exact uniform behavior at probability 0, context-only
  mask-aware starts, trailing-group merge, `SamplerStats`.
- `python3 -m unittest training/test_train_router.py` — recent-tail inclusion,
  per-source caps, old-data fallback, raw split/conflict resolution, raw-first
  selection, cross-class augmentation dedupe, held-out message exclusion,
  generic knowledge fallbacks, targeted mixed prompt construction, mixed-intent
  soft labels/balanced label mass, greeting-prefix/punctuation/generic-question
  routing fallbacks (including available-expert handling and pure pleasantries),
  route threshold simulation, deterministic balanced dataset construction, CLI
  defaults/validation.
- `python3 training/eval_router.py --per-class 80` (documented script, not a
  unit test) reports held-out raw accuracy/confusion and edge-prompt routing.
