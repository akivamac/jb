# Audit: Training Pipeline

## Scope

Read-only audit of `training/train_expert.py`, `training/train.py`,
`training/corpus.py`, `training/prepare_data.py`, and
`training/console_progress.py`, plus the directly called/imported helpers
needed to establish impact (`training/model.py` loss/step, `console_watch.py`,
and the dashboard launch defaults in `training_server.py`). No code was
changed, no training was started, and nothing was committed or pushed.
`.env.local` and `data/api_key` were not inspected.

Method: static code reading, `git log`/`git show`, read-only corpus shape
counts using the Python standard library, and an environment check for `who`.
NumPy is not installed in this shell, so runtime model tests were not run;
the loss-mask behavior below follows directly from the arithmetic in
`model.py:204-248`.

Existing `docs/audits/claude-code-audit.md` already covers model-level
generation/KV-cache bugs and the broad auto-push issue. This report focuses on
training-pipeline findings and notes where those known issues directly affect
training.

## Confirmed issues

### High impact

1. **Conversation-mode tokenization corrupts corpus formatting.**
   - Files/lines: `training/train_expert.py:120-158`, especially
     `build_conversation_groups` lines 150-158.
   - Evidence: `split_blocks` strips each line and removes blank-line
     separators, returning each block as a list of lines. Line 154 then does
     `tok.encode('\n\n'.join(b))`, which inserts a blank line between every
     line *inside* a block (for example `User: hi\n\nJoe: hello` instead of
     `User: hi\nJoe: hello`). Lines 156-157 then `np.concatenate` blocks with
     **no separator at all**, gluing the end of one block directly to the next
     block (`...helloUser: next`). Auto-detection selects this path for 7 of
     the 10 current expert corpora (`coding`, `cot`, `greeting`, `horse`,
     `python`, `reptiles`, `tree`); the existing training log shows
     `CONVERSATIONS: 2836 blocks, window=4`.
   - Impact: Most expert training runs learn malformed token sequences that
     do not match the corpus or serving prompts. The docstring says windows
     group together "without straddling unrelated conversations", but the
     actual token stream changes line spacing and removes conversation
     boundaries. There is no test for `build_conversation_groups`.

2. **`--resume` silently overrides the requested LR and schedule; the
   dashboard enables `--resume` by default.**
   - Files/lines: `training/train_expert.py:107-115,304,321,456`,
     `training/train.py:217`; dashboard interaction:
     `training_server.py:630,679`.
   - Evidence: `RESUME_LR` is hard-coded to `1e-4`, and line 321/456 do
     `effective_lr = RESUME_LR if resume else cosine_lr(step, steps, lr)`
     without checking whether a checkpoint was actually loaded. `--lr` is
     ignored whenever `--resume` is passed, including when no checkpoint
     exists (new training starts at constant `1e-4` with no warmup/cosine).
     Line 304 still prints the *requested* `lr` in `Training for ... lr=...`,
     while line 456 uses the effective value. `training/train.py:217` has the
     same `resume`-without-checkpoint issue, using constant `lr` with no warmup
     or cosine schedule. `training_server.py` defaults `resume` to `True`
     (line 630) and always appends `--resume` when true (line 679), so normal
     dashboard runs take this path.
   - Impact: User-selected learning rates are ignored, first-time experts get
     a different LR schedule than requested, and logs/progress can show an LR
     that is not the one being used. This also contributes to overtraining
     because resumed runs never decay/stop the schedule.

3. **Previous-run checkpoint handoff is racy: the new process loads the model
   before waiting for the old process to save.**
   - Files/lines: `training/train_expert.py:270-296,333-351`;
     `training/train.py:103-137,154-171`.
   - Evidence: In both scripts, data and the existing checkpoint are loaded
     near the top of `train*()`. Only afterward does the script look up
     `prev_pid`, send `SIGUSR1`, and wait up to 180 seconds for the previous
     trainer to finish. The previous trainer saves its model in its `finally`
     block when it receives the signal, but the new process never reloads the
     checkpoint after the wait. It continues with the older in-memory weights
     and later overwrites the newer checkpoint on save.
   - Impact: Starting a second training run on an already-running expert can
     silently discard all progress made by the previous run since the
     checkpoint the new process loaded. The signal path also delays the new
     process for up to 3 minutes while it holds stale state.

4. **Mom-console pause permanently stalls training when `who` is unavailable
   or errors.**
   - Files/lines: `training/train_expert.py:34,396-424`;
     `console_watch.py:6-15`.
   - Evidence: `console_watch.mom_on_console()` runs `who`; on any exception
     (including `FileNotFoundError`) it returns `True` as a "fail-safe".
     On this tablet environment `which who` reports no `who` in PATH
     (`who: command not found`). `train_expert.py` calls `mom_on_console()`
     every 10 seconds; with `True`, it saves and enters an inner `while True`
     loop that only exits when `mom_on_console()` is false or a stop signal
     arrives. It can never become false here.
   - Impact: A training run on Termux/Android stalls indefinitely about 10
     seconds after start and repeatedly logs pause/wait state. This blocks
     the normal tablet training path entirely unless the process is killed.

5. **Any context-only block disables conversation grouping for the entire
   corpus, and flat fallback samples across block boundaries.**
   - Files/lines: `training/train_expert.py:306-319,365-369,437-443`.
   - Evidence: `conv_mode = (not has_context_only and ...)`; as soon as any
     block contains `prev:`/`train:`, `has_context_only` is true and
     `conv_mode` is forced off for every block. The flat branch then samples
     uniform token positions over the whole concatenated stream, so windows
     can start inside masked `prev:` context, cross unrelated
     blocks/conversations, or contain no training targets. The log line says
     `WINDOW ignored (flat data)` even for conversation-formatted corpora
     whose only reason for flat mode is a context-only block.
   - Impact: Adding one or a few context-only correction examples changes
     sampling semantics for the whole expert and loses the conversation
     window isolation the corpus was relying on. Combined with finding 6,
     flat sampling also produces zero-target windows.

6. **All-masked (context-only) batches produce loss `0.0` and still advance
   the optimizer/EMA/stop checks.**
   - Files/lines: `training/corpus.py:44-97`, `training/model.py:204-248`
     (lines 234-239 for batched loss), `training/train_expert.py:431-458`,
     `training/train.py:204-220`.
   - Evidence: For context-only data, `prev:` tokens have mask `0`. In flat
     sampling a random window can contain only masked target positions. In
     `model.loss`, when `mask.sum()` is zero, `N = max(mask.sum(), 1)` gives
     `N=1`, all `log_probs * mask` are zero, so `batch_loss == 0.0` and
     `dlogits` is all zero. `train_expert.py` still appends that `0.0` to
     `losses`, updates `stop_window`/`ema_loss`, and calls
     `model.step(eff_lr)` unconditionally; `train.py` does the same.
   - Impact: Logged loss, rolling loss, and `--stop-at-loss` EMA are
     artificially lowered by zero-target batches, so training can stop early
     believing the goal was met. Zero-gradient steps still advance Adam time
     and momentum, changing parameters despite no supervised targets. This
     is especially likely when `prev:` sections are longer than `seq_len` or
     when context-only blocks dominate the corpus.

7. **`training/train.py` has no NaN/finite-loss guard; one bad batch poisons
   the saved model.**
   - Files/lines: `training/train.py:204-218`; `training/model.py:341-359`.
   - Evidence: Unlike `train_expert.py:447-453`, `train.py` immediately calls
     `model.backward` and `model.step` on the batch loss without checking
     `np.isfinite`. In `model.step`, gradient clipping only executes when
     `total_norm > clip`; if `total_norm` is `NaN`, that comparison is false,
     and Adam updates write NaN values into parameters. The `finally` block
     then saves `data/model.npz` (and `--push` can commit/push it).
   - Impact: A single numerical divergence silently corrupts the general
     model checkpoint with no `NAN` log entry or recovery path.

8. **Locking and previous-process detection are racy and not expert-specific.**
   - Files/lines: `training/train_expert.py:59-104,225-239,333-351,371`;
     `training/train.py:35-71,155-184`.
   - Evidence: The lock is written only near line 371 of
     `train_expert.py`, after data encoding, model load, and the previous-PID
     wait. Two launches can both pass `remove_stale_locks()` and start
     training/saving the same expert concurrently. `remove_stale_locks()`
     also treats an empty/partially written lock file as `ValueError` and
     deletes it. `is_pid_running()`/`get_running_train_pid()` only check that
     `"train_expert"` appears in the command line, not the requested
     expert name (and have fallbacks returning a PID when `ps` fails), so a
     stale/reused or mismatched lock can cause signaling an unrelated
     trainer. `train.py` has the same lock-before-validation pattern.
   - Impact: Concurrent trainers can overwrite each other's checkpoints and
     logs, and a signal may be sent to the wrong training process.

### Medium impact

9. **A non-resume run still warm-starts from the existing checkpoint and
   silently ignores architecture/sequence-length arguments.**
   - Files/lines: `training/train_expert.py:279-296`.
   - Evidence: The `if os.path.exists(model_path)` branch runs regardless of
     `resume`; it loads the model, sets `seq_len = model.T`, and when
     `resume` is false only resets `model.t`, `model.m`, and `model.v`.
     `--dim`, `--heads`, `--layers`, and `--seq_len` are never applied to an
     existing model. The log message says "fresh optimizer", not "fresh
     weights".
   - Impact: Running without `--resume` is not a clean retrain; it continues
     from old weights with a reset optimizer. Over time repeated runs
     accumulate training on the old checkpoint. Users requesting a different
     architecture or sequence length get the old one without warning.

10. **Context marker parsing silently drops content before the first marker.**
    - Files/lines: `training/corpus.py:21-41,74-82`.
    - Evidence: `_context_parts` finds `prev_index` and `train_index`, then
      constructs only `prev_lines = lines[prev_index + 1:train_index]` and
      `train_lines = lines[train_index + 1:]`. Any lines at indices
      `0..prev_index-1` are never included in the returned `prev_text` or
      `train_text`, and no error is raised. In a mixed file those lines are
      omitted from training/loss entirely. Also, any legacy block line that
      merely starts with `prev:` or `train:` (case-insensitive) is treated as
      a marker and raises if not standalone, even if it is normal prose.
    - Impact: A block whose `prev:` marker is not the first line silently
      loses its heading/earlier lines. Marker-like lines in ordinary corpus
      text can abort encoding instead of being escaped or rejected clearly.

11. **No new-data priority, uniform/replace sampling, silent dropping of
    short conversation groups, and no held-out evaluation.**
    - Files/lines: `training/train_expert.py:150-158,306-319,431-443,
      462-491,554-556`; `training/train.py:197-233`.
    - Evidence: Flat sampling is `np.random.randint(0, len(data)-seq_len)`
      uniformly over positions; no recency offset, block weighting, or
      prioritization of newly appended data exists. Conversation sampling
      picks groups uniformly with replacement and then a uniform start within
      each group; groups shorter than `seq_len + 1` are filtered out at line
      314, silently excluding their blocks whenever any longer group exists.
      Unequal group lengths bias per-token probability (tokens in shorter
      groups are sampled more often). Neither trainer has a validation split
      or evaluation hook; logged metrics are only training minibatch losses,
      and `--stop-at-loss` uses training EMA.
    - Impact: Newly appended reviewed pairs only get a proportional share of
      random windows and can be overwhelmed by large legacy corpora. Short
      conversations may never be trained. Repeated runs with `--resume` and
      constant LR have no held-out signal to detect overfitting/overtraining,
      and training-loss stopping encourages memorization rather than
      generalization.

12. **Training metrics are not comparable across batches/runs and can hide
    NaN/zero-target batches.**
    - Files/lines: `training/train_expert.py:447-468,493-506,554-556`;
      `training/train.py:220-233`.
    - Evidence: `losses` stores only finite batches; NaN steps are skipped
      (`continue`) so `np.mean(losses[-log_every:])` averages fewer than
      `log_every` steps. Zero-target batches are included as `0.0`.
      `model.loss` normalizes each batch by its own unmasked token count, but
      batch means are averaged with equal weight even when batches contain
      very different numbers of target tokens. `sps` divides by wall time
      including mom pauses and other blocking work. Final loss can be
      `nan` if `losses` is empty (for example all NaN/signal before first
      finite step).
    - Impact: Displayed/logged loss can look lower or more stable than the
      actual per-token objective, and NaN batches are only visible in the
      final `NaN steps` tail rather than stopping the run. `--stop-at-loss`
      and `--stop-sigma` decisions use these noisy/filtered statistics.

13. **`prepare_data.py` can overwrite `data/train.txt` with empty/partial
    output and collapses conversation block boundaries.**
    - Files/lines: `training/prepare_data.py:37-102,122-143`.
    - Evidence: Every source loader catches exceptions and only prints them.
      `OUT` is opened in write mode at line 138 and written before the
      `if len(lines) == 0: raise ValueError(...)` check at lines 140-141, so
      a missing/broken brain directory or all-failed sources leave an empty
      `data/train.txt` on disk before raising. If one source fails but others
      succeed, the file is silently written without that source. The file is
      written non-atomically. Lines 130-136 split `conversations.txt`, remove
      all blank lines (`if l.strip()`), and rejoin lines with single `\n`,
      merging separate conversations into one block.
    - Impact: Dataset corruption/truncation on extraction errors, silent loss
      of source categories, and loss of conversation boundaries for downstream
      processing.

14. **`console_progress.format_sample` crashes on empty/whitespace-only
    samples.**
    - Files/lines: `training/console_progress.py:46-66`, specifically line 60.
    - Evidence: When `lines` is empty, line 57 leaves `user=""`, then line 60
      evaluates `lines[0]` inside `[line for line in lines if line != lines[0]]`,
      raising `IndexError`. A generated sample can be empty or only newlines
      (for example after immediate stop/whitespace output). `sample_every`
      calls this from `train_expert.py:508-510` and `train.py:235-237`.
    - Impact: Sample logging can abort an otherwise-running training run
      during the loop; the exception is then caught by the `finally` save path.

15. **`train.py` auto-push targets a stale hard-coded branch and commits
    whatever is staged.**
    - Files/lines: `training/train.py:89-97`.
    - Evidence: `git_push` hard-codes `origin new-monkey`, while the
      documented current repository/branch is `akivamac/jb` main. It runs
      `git add data/model.npz data/tokenizer.json` and then plain
      `git commit`, which can include any unrelated pre-staged files. Errors
      are swallowed and only printed.
    - Impact: Auto-push either fails silently, pushes an unexpected branch, or
      commits staged unrelated changes. `train_expert.py:180-218` has the
      analogous plain-commit/`commit-tree` full-index issue (and defaults
      `--push` to 1000 at line 572), already noted in the prior audit; the
      auto-push behavior remains unsafe for both trainers.

16. **`train_expert` treats NaN batches as skippable and can report success
    after saving an unchanged model.**
    - Files/lines: `training/train_expert.py:447-453,534-556`.
    - Evidence: On non-finite loss the loop increments `nan_steps`, logs one
      line, zeroes gradients, and `continue`s. There is no limit or abort, so
      a completely divergent run still executes all `steps` iterations,
      reaches `completed=True`, saves the last finite/unchanged checkpoint,
      and prints `Done... Final loss` (potentially `nan` if no finite loss).
    - Impact: A broken configuration appears to finish successfully and can
      trigger a final auto-push of an unimproved/misleading checkpoint.

17. **Stop conditions use batch noise and have edge-case gaps.**
    - Files/lines: `training/train_expert.py:462-491,550-551,582-585`.
    - Evidence: `stop_window.append(float(batch_loss))` happens before the
      divergence check, so the current batch is included in its own rolling
      mean/std; `wstd > 0` skips the check when variance is zero (constant
      loss). `ema_loss` is an EMA of single-batch losses (high variance, not
      logged average or held-out loss). The `--stop-at-loss` help promises
      "save + git push + exit cleanly", but the goal/divergence branches only
      `break`; final push occurs only when `push_every` is nonzero (line 550)
      and `completed` is true, which a `break` does set via the loop `else`.
    - Impact: Divergence/stop thresholds depend heavily on sampling noise,
      and users can expect a push that does not happen when `--push 0`
      (including dashboard runs with push disabled).

### Low impact / robustness

18. **`--log 0` and `--steps 0` edge cases.** `training/train_expert.py:493`
    does `step % log_every` without guarding zero (unlike sample/push/save
    which use truthiness), causing `ZeroDivisionError` on the first step when
    `--log 0`. With `--steps 0` (or if interrupted before a finite step),
    line 556 averages an empty `losses` list and emits a NumPy warning/`nan`.
    `training/train.py` has the same unguarded `step % log_every` at line 223.

19. **Dead/duplicated code in `train.py`.** `get_batch()` at lines 74-78 is
    unused (loop duplicates the logic inline), and the model is saved twice
    on normal completion (inside `finally` at lines 252-253 and again at
    lines 268-269), producing duplicate `Model saved` output and extra disk
    I/O. `prepare_data.py` also leaves an empty output file before checking
    for zero lines as noted above.

## Suspicions / needs verification

- **Intent of `RESUME_LR`:** `RESUME_LR = 1e-4` may be deliberate for
  continuing an expert at a low floor LR, but it is currently applied to any
  `--resume`, including fresh runs with no checkpoint, and it overrides an
  explicit `--lr` without warning. Verify with the dashboard/UI owners whether
  resumed runs are supposed to ignore `--lr` or should use the requested LR
  or a documented floor.
- **Mixed-corpus tokenization parity:** In `corpus.py`, files containing any
  `prev:`/`train:` markers are encoded block-by-block (`token_blocks`)
  instead of as the original raw string. BPE merges can differ at block and
  separator boundaries compared with `tokenizer.encode(raw)` for legacy
  blocks. Existing tests use small synthetic tokenizers; verify against the
  real 2000-token tokenizer whether mixed corpora decode identically apart
  from intended markers.
- **Separator mask semantics:** `corpus.py:90-93` masks the separator when
  either neighboring block is context-only. Because loss is shifted by one
  token, the first token of a following legacy block still trains the
  transition from that masked separator. This may be intentional, but it
  should be explicitly tested/documented if cross-block transitions are not
  wanted.
- **Conversation group source text:** `build_conversation_groups` takes
  `blocks` from `split_blocks(raw)` (stripped lines) rather than raw text.
  Even after fixing the `\n\n` join, stripped whitespace and dropped blank
  lines mean conversation-mode token streams may differ from the raw corpus.
  Check whether whitespace preservation matters for serving prompts.
- **Current lock/PID state:** No `training.lock` files were present during
  this audit; runtime concurrency behavior was not exercised. Verify on the
  target Mac/tablet how `ps -p <pid> -o args=` formats `train_expert`
  commands and whether `remove_stale_locks` can delete a live lock under
  concurrent launch.
- **`mom_on_console` behavior on Mac:** On this Termux environment `who` is
  absent, confirming the failure mode. On the Mac clone, `who` likely exists
  and returns non-mom output, so the bug is platform-specific; check whether
  the dashboard runs on tablet or Mac before prioritizing the fix.
- **No evidence of intentional sabotage:** The severe conversation-encoding
  and pause issues are consistent with ordinary coding mistakes/untested
  paths, not proof of deliberate sabotage; still, their impact is large.

## Suggested smallest fixes

1. **Fix conversation grouping and add a format-preservation test:** in
   `build_conversation_groups`, encode lines with single `\n` and insert an
   explicit separator token sequence between blocks (or encode each window as
   `'\n\n'.join('\n'.join(b) for b in window)`), then add a unit test that
   round-trips a two-block conversation and checks block separation. Also warn
   when short groups are filtered out instead of silently dropping them.
2. **Make resume/LR explicit:** distinguish `checkpoint_loaded` from the
   `resume` flag in both trainers; only use the constant resume LR and append
   logs when a checkpoint was actually loaded, or make `--resume` honor
   `--lr`/schedule unless a new `--park-lr` flag is supplied. Log and print
   `effective_lr` consistently. Adjust dashboard/pause behavior only after
   confirming intended semantics.
3. **Fix process handoff ordering:** perform the previous-process stop/wait
   before loading the checkpoint and data (or reload the checkpoint after the
   previous process exits), and acquire a same-expert lock atomically before
   loading. Verify the lock PID command line contains the requested expert
   name; ignore empty lock files safely instead of deleting them during a
   write.
4. **Make mom-console checks robust:** in `console_watch.mom_on_console`,
   treat missing `who`/command errors as "not on console" (or make pause
   opt-in/bounded with a clear log message). At minimum, do not enter an
   unbounded pause loop when the check cannot determine the console owner;
   test on Termux without `who` installed.
5. **Fix context-only sampling and zero-target batches:** either support
   conversation groups with per-token masks, or explicitly keep flat mode but
   skip/avoid windows with no training targets. In both trainers, skip
   optimizer/EMA/loss updates when the target mask sum is zero, and log target
   token counts; add tests for a window entirely inside `prev:` and for
   mixed legacy/context blocks.
6. **Protect context marker parsing from silent loss:** reject or explicitly
   include lines before `prev:`; validate marker placement in `_context_parts`
   and add a test for a block with a heading before the markers. Consider
   allowing escaped/non-standalone marker-like prose.
7. **Harden `train.py` numerically and in push logic:** add the same
   `np.isfinite` guard as `train_expert` (or abort on NaN), and either remove
   the hard-coded `new-monkey` push or route it through the current
   remote/branch safely with only intended paths. Do the same path-limited
   commit fix for `train_expert` auto-push and make auto-push opt-in/default
   off.
8. **Stop corrupting output in `prepare_data.py`:** validate `len(lines)`
   and source failures before opening `OUT`; write to a temp file and replace
   atomically; preserve blank-line conversation boundaries instead of
   filtering empty lines.
9. **Guard UI/logging crashes:** handle empty `lines` in
   `format_sample` before accessing `lines[0]`; validate `--log >= 1` and
   `--steps >= 1` in argparse; avoid averaging an empty `losses` list. For
   stop criteria, compute the rolling window over prior batches or exclude
   the current batch from the mean/std, and update the `--stop-at-loss` help
   to match actual push behavior.
10. **Add evaluation/new-data visibility:** minimally log sampling coverage
    and keep a held-out validation check/eval hook separate from training
    loss (using existing `*_test.txt`/held-out data where available), and
    consider an explicit recency/new-data weighting option rather than
    silently relying on uniform sampling of appended data.
