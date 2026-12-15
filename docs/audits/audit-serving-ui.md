# Audit: Serving and UI

## Scope

Reviewed only:

- `server.py`
- `index.html`
- `training_server.py`
- Relevant `training_ui/` files (`index.html`, `tools.html`, `mobile.html`, `CLI.md`)

Goal: serving bugs, stale-state/cache issues, unsafe job controls, misleading UI/status, and sabotage-like logic.

No code changes, no training started, no commit/push. `.env.local` and `data/api_key` were not opened or inspected.

## Confirmed issues

### 1. `server.py` static handler serves the entire repository (credential/data exposure)

- **File/lines:** `server.py:288-324`
- **Evidence:** Any GET path is resolved against the repository root (`os.path.join(os.path.dirname(__file__), path)`) and served if the resolved path stays inside the root. There is no allowlist and no authentication. The only check blocks escaping the root via `..`/symlink; it does not block `.git/`, `data/`, or other repo files. Responses also include `Access-Control-Allow-Origin: *`.
- **Impact:** `/.env.local`, `/data/api_key`, `/data/experts/...`, `.git/config`, and training data are all reachable over HTTP from any client that can reach port 9090. This directly undermines the repository's credential-handling rules. Even without checking those files, the serving behavior is confirmed from the handler code.

### 2. Main chat server never reloads or invalidates loaded experts

- **File/lines:** `server.py:25-59`, `server.py:227-237`
- **Evidence:** All enabled expert checkpoints are loaded once at startup into the global `experts` dict. There is no mtime/size check, reload endpoint, or invalidation when `data/experts.json` changes or when training updates/grows an `.npz`.
- **Impact:** A long-running chat server keeps serving stale model weights and stale `/experts` metadata (param count/layers/dim) after retraining or growth. Newly added/enabled experts require a restart.

### 3. Non-ASCII tokens are silently dropped from generated replies

- **File/lines:** `server.py:107-117`, `server.py:160-170`; same pattern in `training_server.py:327-329`, `training_server.py:1427-1429`
- **Evidence:** Generation appends every token ID to `ids`, but only appends to the visible buffer when `all(ord(c) <= 127 for c in token)`. `data/tokenizer.json` contains 132 non-ASCII vocab entries (e.g. `£`, `°`, `±`, `é`, `π`, `–`, `—`, `…`, subscripts, ZWJ).
- **Impact:** Any non-ASCII character/token is omitted from the reply while still consuming context; words with accented characters become corrupted, symbols/units disappear, and stop-marker/state logic sees a different text stream than the model produced. Affects chat, test chat, sweeps, ask-all, and test suites.

### 4. Blended generation is greedy/deterministic and has a dead extra forward pass

- **File/lines:** `server.py:132-158`, `server.py:95-106`
- **Evidence:** `generate_blended_stream` runs an entire forward pass for every expert at lines 138-145, then discards `probs_list` and recomputes the same forward at the top of the loop; `total_w` is initialized but never used. Inside the loop it selects `np.argmax(avg_prob)` (line 158) instead of sampling, whereas single-expert `generate_stream` uses `np.random.choice` (line 105).
- **Impact:** Auto-routed two-expert responses become deterministic and ignore temperature sampling, behaving differently from single-expert replies; every blended request also pays an unnecessary extra set of forward passes before generating its first token.

### 5. Main chat UI controls are partly dead/mislabelled; server ignores `top_k` and does not validate generation params

- **File/lines:** `index.html:419-424`, `index.html:680-682`, `index.html:714-721`; `server.py:350-353`
- **Evidence:**
  - Temperature label defaults to `0.9` while the slider value is `0.8` (lines 419-420).
  - Top-K label defaults to `40` while the slider value is `0` (lines 423-424).
  - The POST body includes `top_k`, but `server.py` never reads `top_k`; all generation is top-k-free.
  - `server.py` parses `max_new = int(...)` and `temperature = float(...)` with no range/finite checks. `max_new` can be arbitrarily large; `temperature = 0` divides logits by zero before softmax; malformed types raise before SSE headers are sent.
  - `history` is assumed to be iterable of role/text pairs without validation.
- **Impact:** The user is shown a temperature value that is not applied, and a Top-K control that does nothing in the main chat. Crafted/bad requests can cause excessive CPU work, generation errors, or dropped connections instead of a clean JSON error.

### 6. Main chat history is corrupted after errors, aborts, or timeouts

- **File/lines:** `index.html:674-675`, `index.html:697-705`, `index.html:779`, `index.html:798-803`
- **Evidence:** `history.push(['user', text])` happens before the request. On HTTP/SSE error, timeout, or abort, the catch displays an error bubble but never removes that pending user entry and never appends a matching Joe reply. Also line 697 reads `history[history.length - 2][1]` for the previous Joe preview even when the last two entries are two user turns after a failure.
- **Impact:** Every failed/aborted turn leaves an unmatched `User:` turn in the model context; later requests send malformed alternating-role history and can degrade responses. The "previous Joe" typing preview can also display a user message.

### 7. Main chat status indicator is only checked at page load

- **File/lines:** `index.html:1022-1050` vs `index.html:498-514`
- **Evidence:** `/ping` runs once at startup and sets "Model ready"; there is no periodic health check or reset on later fetch failure. `/experts` failure only changes the dropdown to "no experts", while `/ping` can still mark the model ready and enable input.
- **Impact:** If port 9090 dies after load, the sidebar continues to show a green "Model ready" until reload. During partial startup failures, the status can be ready while the expert list is unavailable.

### 8. Training dashboard model cache is never invalidated

- **File/lines:** `training_server.py:1338-1356`, `training_server.py:179-190`, `training_server.py:2769-2770`
- **Evidence:** `load_expert_model(name)` returns `_model_cache[name]` forever with no mtime/size check. The only clear is `if len(_model_cache) > 10: _model_cache.clear()`, which never triggers with the current 10 experts and clears everything awkwardly if an 11th ever existed. `load_router` caches `tried=True` even after a failed/missing load. `_handle_retrain_router` resets `_router_state` immediately before training completes; a later request during training can load the old router (or `None`) and cache that result indefinitely.
- **Impact:** Test chat, test suites, sweep, and ask-all can evaluate a stale checkpoint after training/push updates the `.npz`; a router created or updated after startup stays stale until server restart/another retrain cycle. Displayed evaluation metrics may describe an older model than the one on disk.

### 9. Test suites are scored on training data, not held-out data

- **File/lines:** `training_server.py:1368-1408` (`_load_qa_pairs`), `training_server.py:2333-2406`, `training_server.py:2423-2538`; `data/experts/*` (no `*_test.txt` files exist for any of the 10 experts)
- **Evidence:** `_load_qa_pairs` tries `{name}_test.txt`, then falls back to `{name}_train.txt`. All 10 expert directories currently have a train file and no test file, so every suite run uses `source='train'`. The `/api/test-stream` response does include `source`, and the progress line shows "from train", but the persisted eval and final PASSED logic do not require held-out data.
- **Impact:** Test accuracy and the green PASSED badge are measured on data the model trained on, overstating model quality. Combined with the lenient keyword matcher (next item), displayed "test" results are misleading.

### 10. Evaluation keyword matcher is lenient and ignores answer quality

- **File/lines:** `training_server.py:1322-1336`
- **Evidence:** `_keyword_match` returns true when at least 50% of expected non-stopword tokens appear anywhere in the actual text (after lowercasing), regardless of extra/wrong content or order. It returns false when the expected text has no non-stopword tokens unless the strings are exactly equal.
- **Impact:** Wrong or rambling answers that happen to include half the expected keywords are counted correct; some short exact-style answers with only stopwords/single-letter words can never pass. Suite accuracy and persisted history are noisy/inflated.

### 11. PASSED badges are hard-coded to all experts and persist when eval data is absent/failing

- **File/lines:** `training_ui/index.html:1645-1646`, `training_ui/index.html:1797`, `training_ui/index.html:2084-2089`; same in `training_ui/tools.html:1573-1574`, `training_ui/tools.html:1719`
- **Evidence:** `PASSED_EXPERTS` is a hard-coded set containing all 10 expert names, and `passedExperts` starts as a copy of it. `fetchEvals` only replaces `passedExperts` when `newPassed.size` is non-zero (`if (newPassed.size) passedExperts = newPassed;`). Therefore:
  - Before `/api/evals` resolves, every card shows the ✓ "Test suite passed" badge.
  - If `/api/evals` returns no records, fails, or no expert reaches `pass_pct`, all 10 still show PASSED.
  - If only some experts have evals and at least one passes, experts with no eval are dropped from the set only then.
  This looks sabotage-like rather than a normal fallback.
- **Impact:** Dashboard falsely advertises every expert as having passed the test suite; the badge cannot be trusted.

### 12. Test-stream error path displays `undefined` and persists bogus eval records

- **File/lines:** `training_server.py:2472-2538`; `training_ui/index.html:3522-3549`
- **Evidence:** In `_handle_test_stream`, if an exception occurs after headers (e.g. client disconnect during a write, or a generation/serialization error), the `except` sends `{'done': True, 'error': ...}`. Execution then falls through to `_append_eval(...)` outside the try/except. At that point `correct` may be partial, `accuracy` is still the initial `0.0` unless the loop finished, and `total` is full query count. The frontend handles any `ev.done` with `finish(ev.correct, ev.total, ev.accuracy)` without checking `ev.error`.
- **Impact:** A failed/disconnected suite run can (a) render as `undefined/undefined (undefined%)` instead of an error, and (b) append a bogus partial/0% record to `data/_eval/{name}.json`, which becomes the "latest" eval used to compute PASSED. This corrupts evaluation history and badges.

### 13. Seed does not make test generation reproducible

- **File/lines:** `training_server.py:2357-2371`, `training_server.py:2448-2462`, `training_server.py:304-335`
- **Evidence:** `seed` seeds Python's global `random` for `random.sample`, but `generate_variant` samples with NumPy's global `NP.random.choice` and never seeds `NP.random`. The UI suite runner doesn't send a seed at all, and seeding the global `random` module can interfere with concurrent requests.
- **Impact:** Re-running a seeded suite samples the same questions but produces different sampled answers; seed badges/history are misleading. Concurrent test requests can also perturb each other's question sampling.

### 14. Watchdog auto-stop notifications always fail; lock held during stop wait

- **File/lines:** `training_server.py:118-120`, `training_server.py:1265`, `training_server.py:1274`, `training_server.py:1301-1315`, `training_server.py:552-585`
- **Evidence:** `_notify_async(message)` accepts one argument, but `_watchdog_tick` calls `_notify_async('auto-stop', f'...')` with two arguments in both the goal and divergence branches. The background thread raises `TypeError`, so no notification is sent/logged. Also `_watchdog_tick` runs while `_state_lock` is held (line 1312-1313), and `_stop_expert` calls `time.sleep(0.5)` up to 60 times (~30s) while waiting for process exit, with the same lock held.
- **Impact:** Auto-stop/divergence alerts are silently lost; during auto-stop, all dashboard API requests that need `_state_lock` block for up to 30 seconds.

### 15. Stopping a paused training job reports success while the process stays alive; PID ownership check can kill the wrong process

- **File/lines:** `training_server.py:2093-2166`, `training_server.py:413-431`, `training_server.py:474-483`
- **Evidence:**
  - `_handle_stop_training` sends `SIGTERM` to the process group, waits 10s, then removes the lock and returns `{'ok': True}` without checking `is_process_alive(pid)` or escalating. A SIGSTOPped (paused) process cannot handle SIGTERM until continued; it remains alive after the lock is deleted and `just_stopped` expires after 20s, after which `get_expert_info` can re-adopt it via `find_expert_pid`.
  - Line 2137 trusts `pid_from_training` (`name in training`) without `_lock_owned_by(name, pid)`. If a stale PID was reused by another `train_expert.py` process, stop can kill the wrong expert's process.
  - `is_process_alive` only checks that the command line contains `train_expert`, not the expert name (lines 413-431); `find_expert_pid` uses substring `train_expert.py --name {name}` (lines 474-483), so a shorter name can match a longer name prefix (e.g. `cat` vs `catalog`).
- **Impact:** Paused jobs cannot be reliably stopped from the UI; false "stopped" responses and possible wrong-process termination are unsafe job-control failures.

### 16. Lowering max concurrency silently kills running jobs; invalid queued jobs loop forever

- **File/lines:** `training_server.py:2168-2180`, `training_server.py:587-610`, `training_server.py:350-367`
- **Evidence:** `_handle_queue_update` clamps `new_max` to `1..6` (the UI offers `0`, so selecting 0 silently becomes 1) and calls `process_queue()`. `process_queue` computes `running_names` from the training dict, and while `len(running_names) > max_concurrent` pops a victim and calls `_stop_expert(victim)` without confirmation. Separately, `_start_training` returns False for invalid params (`steps < 1`, `lr <= 0`, etc.), but `_handle_start_training` validates params only when starting immediately; when over capacity it queues the raw `data` unvalidated. `process_queue` re-appends failed items to the tail forever, so malformed queued jobs are retried every monitor tick (and on every queue operation), writing repeated error lines.
- **Impact:** Changing the concurrency selector downward can terminate active training runs unexpectedly; queued bad requests never get rejected and can cause recurring churn/log noise.

### 17. UI training modal has no push control, yet silently defaults to pushing every 500 steps; success toast shows `null` and pending state can stick

- **File/lines:** `training_ui/index.html:1482-1522`, `training_ui/index.html:3634-3672`, `training_ui/index.html:2875-2878`; `training_server.py:630-685`
- **Evidence:**
  - The modal exposes steps/lr/batch/seq_len/save/log/sample/resume, but no push field. `confirmTrain` omits `push` from the POST body. `_start_training` defaults `push_every` to `500` when `push` is absent and passes `--push 500` to `train_expert.py`, which commits and pushes the checkpoint/log every 500 steps (`train_expert.py:180-222, 519-522, 550-551`).
  - There is a UI push countdown hard-coded to `PUSH_EVERY = 500` (e.g. `index.html:1654`, `2040-2045`), reinforcing that pushes happen, but no way to set `0` or another cadence from the UI.
  - In `confirmTrain`, the success branch calls `closeModal()` (which sets `trainingExpertName = null`) and then builds the toast using `${trainingExpertName}` (`Training started for "null"`). On a JSON `data.error` response, `pendingState` is not deleted (only the `catch` branch deletes it), so the card can remain "starting..." for the 30s fallback.
- **Impact:** Users cannot disable automatic git pushes from the dashboard; every start silently pushes. Misleading toast text and stuck "starting..." UI.

### 18. Dashboard wizard always overwrites existing experts

- **File/lines:** `training_ui/index.html:4074-4084`, `training_server.py:3055-3073`, `training/panel_wizard.py:68-73, 125-132`
- **Evidence:** `doWizard` always submits `force: true`; `_handle_wizard` turns it into `--force`; `panel_wizard.py` checks only `if os.path.exists(expert_dir) and not args.force`, so with force it copies `data/model.npz` over `data/experts/{name}/{name}.npz` and copies `data/train.txt` over `dirty-data.txt`, with no confirmation in the dashboard path. The wizard also runs full pretraining (`training/train.py --steps ...`) then `grow_model.py` synchronously and the HTTP call has a 300s timeout, which can terminate a longer wizard subprocess.
- **Impact:** A dashboard user can clobber an existing expert's checkpoint and staged dirty data by choosing an existing name. Long pretraining can be cut off by the request timeout.

### 19. Test chat prompt budget ignores `model.T` when no history is supplied

- **File/lines:** `training_server.py:1358-1366`, `training_server.py:2221-2224`
- **Evidence:** `build_test_prompt` hard-codes `1024` as the sequence length, and `_handle_test_chat` calls it whenever `history` is empty; `build_prompt` also falls back to `build_test_prompt` when history yields no usable lines. Only the history path passes `seq_len=model.T`. `generate_stream`/`generate_variant` then truncate via `ids[-model.T:]`, cutting from the start of the prompt.
- **Impact:** For checkpoints with `T < 1024` (or grown/older expert shapes), the prompt can be truncated in the wrong place, losing the `User:` framing or the start of long questions; test chat behavior differs from suite prompts that pass `seq_len=model.T`.

### 20. `tools.html` test suite ignores test-chat generation settings and hardcodes pass threshold

- **File/lines:** `training_ui/tools.html:3453-3490` (compare `training_ui/index.html:3522-3540`)
- **Evidence:** `tools.html` requests `/api/test-stream?name=...` without `temp`, `top_k`, `max_new`, or `window`; it also uses hard-coded `70` for summary colors/toast instead of the expert's `pass_pct`. `index.html` sends the current settings and displays source/context, but still colors/thresholds the final summary at 70 instead of `ev.pass_pct`.
- **Impact:** The Tools page's "Test Model" silently uses server defaults (1.0 temp, 40 top-k, 150 max new, window 4) while the main dashboard may be configured differently; pass/fail presentation can disagree with the configured `suite.pass_pct`.

### 21. Validation gaps in auxiliary dashboard endpoints

- **File/lines:** `training_server.py:2991-2997` (`_handle_tokenize`), `3005-3007` (`_handle_samples`), `3059-3062` (`_handle_wizard`), `2922-2989` (`_handle_sweep`)
- **Evidence:** `_handle_tokenize` dereferences `TOK` without checking `TOK is None`; `_handle_samples` parses `int(limit)` before its try; `_handle_wizard` parses `int(steps)` before its try; `_handle_sweep` accepts arbitrary temperature/top_k lists (negative/NaN/infinite values, only capping grid size to 16). These raise uncaught exceptions or pass through nonsensical sampling parameters.
- **Impact:** Malformed requests return connection errors/500s rather than clean JSON errors, and sweep results can include invalid parameter rows.

## Suspicions / needs verification

- **`training_server.py:1596-1600` static traversal guard:** `filepath.startswith(os.path.realpath(TRAINING_UI))` lacks a trailing `os.sep`. A sibling directory whose name begins with `training_ui` could theoretically pass the check. No such directory currently exists; use `os.path.commonpath` or add separator.
- **`_load_qa_pairs` and `prev:`/`train:` context-only blocks:** The parser (`training_server.py:1368-1408`) does not recognize standalone `prev:`/`train:` markers. No current expert train/test file contains these markers (grep found none), but if context-only examples are added, the parser would treat `prev:` dialogue as testable user/Joe pairs while ignoring the marker boundaries and would evaluate masked context dialogue. Needs verification if/when such blocks enter `*_test.txt` or training fallback.
- **No authentication on training server mutating endpoints:** `training_server.py` exposes `/api/train`, `/api/stop`, `/api/wizard`, `/api/merge-review`, `/api/tags`, `/api/config`, `/api/thern`, `/api/start_36`, etc. without authentication; it binds an IPv4 address and `::1`. CORS is restricted to two origins, which helps browsers, but any host/process that can reach the port can control training/jobs directly. Verify whether the bind address is intentionally network-exposed.
- **`_handle_start_training` duplicate-process race:** It checks `name in training` but not an existing `training.lock` whose process is alive and owned by this expert or `find_expert_pid(name)`. `_start_training` checks the lock file later, so a manual/external training process is generally rejected, but an untracked process without a lock could be duplicated; `find_expert_pid` substring matching also has the prefix issue noted above.
- **SSE snapshot digest can miss updates:** `training_server.py:1793-1799` builds the change digest from `name/running/queued`, `total_step`, `running_count`, and `resources`. Loss/file-size/eta/target updates that occur without a step/running/resources change may not be pushed until another change occurs. Currently CPU/RAM changes usually trigger sends, but if `fleet_resources()` returns constant/`None`, cards can go stale. `_snapshot` also runs `ps`/`git`/`fleet_resources` subprocesses under `_state_lock` every 2s per SSE client (line 1816-1851), which can block job-control requests.
- **`parse_last_data_line` accepts non-finite loss values:** `training_server.py:740-782` parses floats without a finite check, unlike `_handle_log_data` (line 2010). A NaN/inf log line can make `loss`/`avg_loss`/ETA display `NaN`/broken; needs a synthetic log or verification of existing logs.
- **`server.py` hard-coded router label order:** `EXPERT_NAMES` (`server.py:179`) and `ROUTER_NAMES` (`training_server.py:134`) assume the router's 10-class order matches the expert names. Current `data/experts.json` order matches, but renaming/reordering/adding experts would silently map router probabilities to wrong or missing experts (router selection falls back to `cot` if none loaded).
- **Client disconnect during generation:** `server.py` and `training_server.py` keep generating after the browser aborts/reads slow; they only discover a closed socket when writing a chunk. Verify whether wasted generation on aborted test chats is acceptable; there is no cancellation check in the generation loops.

## Suggested smallest fixes

1. **Lock down static file serving in `server.py`:** serve only `index.html`, `favicon.svg`, and files under an explicit `js/` allowlist (reject dotfiles, `data/`, `.git/`). Prefer no `Access-Control-Allow-Origin: *` on this local server.
2. **Fix token output:** decode token text without dropping non-ASCII tokens (remove the `all(ord(c) <= 127 ...)` filter in both servers), or fix the tokenizer/byte handling so every token can be emitted safely. Preserve stop-sequence buffering.
3. **Invalidate model caches:** add `(mtime_ns, size)` key per expert in `training_server.py` `_model_cache`; make `load_router` retry/refresh based on `ROUTER_PATH` mtime; avoid resetting router cache before training finishes, or reload after completion. Add a reload endpoint or restart note to `server.py` (at minimum document stale-model behavior; ideally check mtimes / reload on demand).
4. **Align main chat UI/server:** initialize label text from slider values (both temp and top-k), either implement `top_k` in `server.py` generation or remove/disable the slider, clamp/validate `max_new` (e.g. 1..500), `temperature` finite within range, and validate `history`.
5. **Make main chat history transactional:** only append the Joe reply and commit the user turn after a successful/complete response, or roll back the pending user entry on catch/abort; handle the previous-reply preview by searching backwards for the last Joe turn.
6. **Make blended generation match single-expert sampling** (use `np.random.choice` with `avg_prob`, or intentionally document greedy) and remove the dead initialization loop in `generate_blended_stream`; remove unused `total_w`.
7. **Stop evaluating on training data:** require/produce held-out `{name}_test.txt` for suites, or clearly mark `source='train'` evals as non-passing and exclude them from PASSED badges. Tighten `_keyword_match` (e.g. require more complete overlap/forbid obvious wrong content) or label it as a heuristic.
8. **Fix PASSED logic:** initialize `passedExperts` empty; always replace it with `newPassed` on every successful `fetchEvals` call (including empty/zero-pass results); clear it on fetch failure or add explicit "no eval" state. Remove `PASSED_EXPERTS` hard-coding in both `index.html` and `tools.html`.
9. **Fix test-stream failure handling:** on exception mark the run failed, do not call `_append_eval` with partial/zero data; only persist after the loop completes. On the frontend, check `if (ev.done && ev.error)` and show the error instead of `finish(undefined, ...)`.
10. **Make seeds reproducible and isolated:** seed a local RNG for question sampling and seed `NP.random`/use a dedicated `np.random.Generator` for generation; or remove seed labeling until generation honors it. Ensure UI sends a seed if shown.
11. **Fix watchdog notifications/locking:** call `_notify_async(f'auto-stop ...')` with one argument; perform the stop wait outside `_state_lock` (collect pid under lock, stop/wait after releasing, or run watchdog outside lock with reentrant state updates).
12. **Harden stop/pause/queue controls:** in `_handle_stop_training`, verify ownership with `_lock_owned_by`, send `SIGCONT` alongside SIGTERM for stopped jobs or handle timeout with explicit error/lock retention, and only return success after confirming exit (or escalate like `_stop_expert`). Include expert name in `is_process_alive`/exact `--name` matching. Require confirmation before lowering max concurrency stops jobs; validate params at queue time and drop permanently invalid queue items.
13. **Expose push control or disable default push:** add a push-every field/checkbox to the train modal and pass `push` (0 to disable), or change server default to `0` if automatic pushing is not desired. Fix `confirmTrain` to capture `startName` before `closeModal()` and clear `pendingState` on JSON errors.
14. **Make wizard non-destructive:** stop sending `force: true` by default; prompt/confirm overwrite and ideally require explicit confirmation input; avoid running long pretraining synchronously behind a 300s request timeout (start as a tracked background job or return early with status endpoint).
15. **Fix test-chat prompt budgeting:** pass `model.T` into `build_test_prompt` (or have it accept `seq_len`) from every caller, not fixed 1024; same for fallback paths.
16. **Add input validation/Try guards** for `_handle_tokenize` (`TOK is None`), `_handle_samples`/`_handle_wizard` int conversions, and `_handle_sweep` temperature/top_k ranges.
17. **Update `tools.html`** to send test parameters/display context like `index.html` or remove the duplicate test suite; use `ev.pass_pct` for pass styling.
