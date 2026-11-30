# Dirty-Data LLM Runner Specification

## Purpose

Create an interactive, resumable runner that sends repository-defined expert
briefs and training rules to the official OpenCode CLI and captures candidate
training data in expert `dirty-data.txt` files.

The model is the data creator; the runner does not author candidate questions
or answers. The runner only supplies instructions, transports model output,
prints status, and stages approved `<append>` blocks in the candidate pipeline.

No output from this runner may be written directly to an expert `*_train.txt`
file. Before merge, candidates must follow the existing `prep_data.py`,
agent-review, and `merge_dirty_data.py` workflow.

## Scope

The first implementation must provide:

- `opencode run` subprocess calls; do not call OpenCode's HTTP inference API
  directly for free-tier models.
- API key loading from `OPENCODE_API_KEY`.
- Model selection, defaulting to `opencode/big-pickle`.
- JSON event streaming from the CLI, with text events passed to the append
  parser.
- Streaming text output in the terminal.
- `<append>training data</append>` parsing.
- 500-line append targets with a 550-line hard cutoff.
- Direct, append-only writes to the selected expert `dirty-data.txt`.
- Immediate flushing and autosave after each streamed/accepted append chunk.
- Brief and expert selection through command-line flags.
- Network and usage-limit retry handling.
- Parallel workers with adaptive CPU/RAM limits.
- Runtime worker-count controls.
- Existing SHA-256/review merge tools left unchanged.

The implementation must not:

- Write to `*_train.txt`.
- Create review files automatically.
- Merge or deduplicate candidate data.
- Invent questions or answers outside model output.
- Print or persist API keys.
- Treat training briefs as training data.
- Continue after invalid authentication or configuration without an explicit
  retry or corrected configuration.

## OpenCode CLI Configuration

Required environment variable:

- `OPENCODE_API_KEY`: API key supplied by the user.

The official OpenCode CLI must be installed and available as `opencode` on
`PATH`. The runner invokes `opencode run --model opencode/<model-id> --format
json --agent dirty-data` and passes the prompt through stdin. The project agent
at `.opencode/agents/dirty-data.md` denies every tool permission. The runner
must not use `--auto`. It inherits the API key from its environment; the key
must never be copied into CLI arguments.

For a one-off run without a global CLI installation:

```text
npm exec --yes --package @opencode/cli -- python3 generate_dirty_data.py \
  --brief data/experts/greeting/training_briefs/example_greeting_pair.md
```

Optional environment variable:

- `OPENCODE_MODEL`: model identifier; CLI `--model` overrides it. If the value
  omits a provider prefix, use the `opencode/` provider.

OpenCode's free-tier chat models are only available through OpenCode itself.
Do not probe or call the inference HTTP endpoint directly. The CLI must run
without `--auto` so tools requiring permission are not approved.

The CLI must use JSON output mode. Only `text` events are passed to the append
parser. CLI error events and stderr are shown with API-key redaction.

## Command-Line Interface

The initial CLI shape is:

```text
python3 generate_dirty_data.py [options]
```

Target options:

```text
--brief PATH                 Repeatable; add one training brief path.
--all-briefs                 Process every brief under selected expert dirs.
--expert NAME                Repeatable; limit an --all-briefs run.
--model NAME                 Model override.
--dry-run                    Resolve targets and print payload summaries only.
```

Selection rules:

- `--brief` may be repeated.
- `--all-briefs` discovers `*.txt` and `*.md` files in
  `data/experts/<expert>/training_briefs/`.
- `--expert` may be repeated and only narrows `--all-briefs`.
- A repeated `--expert` with no `--all-briefs` is invalid.
- If neither `--brief` nor `--all-briefs` is supplied, print help and stop.
- `--brief` and `--all-briefs` may be combined; the selected briefs are
  de-duplicated by resolved path.
- Without `--expert`, `--all-briefs` covers every enabled expert in
  `data/experts.json`.
- An explicit brief outside the repository expert layout is invalid unless
  `--expert` is also provided and the brief is valid UTF-8.

Examples:

```text
python3 generate_dirty_data.py --brief data/experts/coding/training_briefs/svg.txt
python3 generate_dirty_data.py --expert greeting --expert emotion --all-briefs
python3 generate_dirty_data.py --all-briefs
python3 generate_dirty_data.py --brief <path> --brief <path> --max-workers 5
```

## Prompt Contract

The system prompt must contain:

1. The selected expert name.
2. The complete selected brief.
3. The corpus format requirement:
   `User: ...` followed by `Joe: ...`.
4. Blank-line-separated blocks.
5. The mandatory append/output protocol.
6. Instructions to generate original, useful, accurate, nonduplicative data.
7. Instructions to avoid unsupported claims and repetitive filler.
8. A statement that the model must stop each append at 500 lines.

The system prompt must also pass a concise copy of the repository pipeline:

- Output candidates belong only in `dirty-data.txt`.
- Never write or claim to write to `*_train.txt`.
- Never invent review verdicts or merge logs.
- Use the existing block format.
- Preserve source facts and special constraints from the brief.

After each accepted append, the runner sends a short continuation message to
the model instead of resending the full brief unless the context is too short.
The continuation message reports accepted lines and asks it to continue from
the next meaningful topic.

## Append Protocol

The model's data output must use this exact wrapper:

```text
<append>training data</append>
<append>
User: ...
Joe: ...
</append>
```

Opening and closing tags are the only tags with append semantics.

Rules:

- `<append>` opens a candidate block; `</append>` closes it.
- Only text between matching tags is written to `dirty-data.txt`.
- Text outside append tags is terminal plaintext:
  - Print it immediately for the user.
  - Never write it to `dirty-data.txt`.
- Empty append blocks are ignored.
- Append line counting includes all text lines inside the wrapper, including
  blank separator lines.
- The nominal append target is 500 lines.
- At 500 complete lines, the runner asks the model to stop the current append
  and continue with a new append.
- 550 lines is the hard safety cutoff. The model request is stopped after it
  streams 550 lines for the current append.
- Candidate blocks are retained only where both `User:` and `Joe:` structure
  are complete. An incomplete final block is discarded.
- If output reaches 550 lines, save only complete blocks already inside the
  append, trim to the largest complete block boundary, and close the model turn.
- If an append closes without enough complete data, log the reason and
  continue; do not write partial `User:`/`Joe:` lines.

The runner may stream append text directly to the disk. It must flush and
`fsync` the target file after every append chunk or a bounded high-frequency
interval such as every 10 chunks. Candidate data is not held in memory until
the entire run completes.

The runner must preserve existing dirty data. It must never truncate,
reformat, or merge existing blocks.

Before append write:

1. Resolve the expert dirty-data path.
2. Verify the directory and file exist.
3. Create `dirty-data.txt` if absent.
4. Append only newline-safe UTF-8 text.
5. Ensure a newline boundary before the first appended block.
6. Flush immediately.

## Plaintext and Terminal Output

The runner must always tell the user exactly what it is doing. Status output
is not optional and must not be reduced to only final success/error summaries.

Before every API request, the runner must print:

- The selected expert.
- The selected brief path.
- The model identifier.
- The resolved API base URL and chat-completions route.
- The worker number.
- The intended action, such as sending a new brief or continuing an append.

After every state change, the runner must print a current-status line:

- `opening_request`
- `streaming`
- `saving_append`
- `append_complete`
- `internet_check`
- `usage_wait`
- `server_wait`
- `authentication_wait`
- `worker_idle`
- `worker_stopped`
- `worker_ramping_up`
- `worker_ramping_down`

The terminal must identify the exact target file for every save. It must print
the number of lines received, complete blocks saved, and incomplete blocks
discarded for each append.

When waiting, the runner must print:

- Why it is waiting.
- The provider/API error summary without secrets.
- The exact wait end time in local time and UTC.
- Whether Enter will retry immediately.

When resource controls change worker count, the runner must print the old and
new worker counts plus the CPU/RAM reason.

Before the runner exits for an error, it must print:

- The exact action that failed.
- The affected expert/brief/worker.
- The local file or endpoint involved.
- The next user action needed, if one exists.

Model plaintext outside append tags is printed to the terminal live.

For example, common chat text such as "I will start now" may be printed but
must not be written into dirty data.

The terminal should show:

- Expert/brief name.
- Worker number.
- Append line count.
- Saved file path.
- Last response status.
- Current wait reason and remaining wait estimate.
- Network/API retry state.
- Worker CPU/RAM usage where available.

The terminal must not echo API keys or authorization headers.

## Network and API Retry Behavior

On no network response, the runner probes in this order:

1. `ping -c 1 google.com`.
2. DNS resolution of `google.com`.
3. HTTPS request to `https://www.google.com/generate_204`.

If all checks fail, print `No internet connection; waiting...` and enter retry
mode.

### Usage/quota errors

Usage limit, quota exhausted, daily limit, and similar OpenCode CLI error
messages use this wait schedule:

```text
1 minute
30 minutes
30 minutes
15 x 1 hour
4 x 5 hours
then 5 hours repeatedly
```

The schedule means 1 minute, 30 minutes, 30 minutes, fifteen 1-hour waits,
four 5-hour waits, then a 5-hour wait after every attempt that is still limited.
No fixed permanent stop is allowed by this schedule.

The runner must only return to generation after a successful CLI run. If
OpenCode includes a retry delay in its error message, honor it when later than
the schedule.

### Enter-to-retry

Pressing Enter while the runner is waiting immediately repeats:

1. Internet connectivity checks.
2. OpenCode CLI request.
3. Normal retry scheduling if it is still unavailable.

Enter must not spawn duplicate workers or append duplicate candidate data.
The exact Enter key behavior should use a nonblocking terminal input queue
where supported.

### Server overload and transient errors

For provider/server overload, connection reset, timeout, or CLI transport
errors, use a durable transient schedule:

```text
1 minute
5 minutes
15 minutes
30 minutes
1 hour repeatedly
```

Malformed or changing response format should not fall back to plaintext disk
capture.

### Authentication and configuration

- Missing `OPENCODE_API_KEY`: print setup instructions and stop.
- Authentication, forbidden, or missing provider credentials: print the
  authentication error, pause, and allow corrected environment
  configuration or Enter to retry. After the wait or Enter, reload
  `.env.local` without printing its contents so a replaced file-based key is
  used on the next CLI process. A key originally supplied by the parent
  environment remains authoritative and cannot be changed by editing the file.
- Unknown provider/model or invalid configuration: print the error and stop
  that worker.
- Quota/rate-limit errors: never stop by default.

### Restart recovery

The runner must recover cleanly after process restart:

- Re-read existing dirty-data files.
- Resume from the next brief/task.
- Save cursor progress outside dirty-data only if needed.
- Never re-run a request if the append was already fully written and the
  continuation acknowledgement was lost.
- Log API errors and wait state with UTC timestamps.

## Parallelism

Generation is parallel by default, subject to resource limits.

CLI options:

```text
--max-workers N
--max-cpu-pct P
--max-ram-pct P
--per-worker-ram-gb G
```

Defaults:

- `--max-workers`: no fixed default limit.
- `--max-cpu-pct`: 85.
- `--max-ram-pct`: 85 of usable RAM.
- `--per-worker-ram-gb`: 1.1 GB estimate.

Resource interpretation:

- CPU and RAM values are maxima for the machine, not hard limits for one brief.
- RAM is estimated per worker and measured alongside system usable memory.
- CPU limit 85% means sustained total CPU usage, not CPU usage per expert.
- If no explicit worker limit or CPU/RAM cap is supplied, start conservatively,
  measure sustained usage, and increase only when resources remain below limits.
- If explicit `--max-workers 5`, never exceed five workers.
- `--max-workers 50% cpu` means cap workers at 50% measured usable CPU.
- `--max-workers 75% ram` means cap workers at 75% usable RAM.
- `--max-workers 50% cpu --max-workers 75% ram` means the stricter combination
  wins.

Suggested runtime behavior:

1. Start one worker.
2. Every 5-10 seconds, measure total process CPU and system memory.
3. Ramp to additional workers while below configured CPU/RAM ceilings.
4. Reduce workers rather than retrying indefinitely when resources are tight.
5. Never schedule more workers than unique briefs/targets.
6. Serialize writes to the same `dirty-data.txt`.
7. Deduplicate append text before write only if an existing validator is reused;
   do not invent a different merge algorithm.

Runtime controls:

- `Ctrl+Up Arrow`: add one worker, subject to explicit and resource ceilings.
- `Ctrl+Down Arrow`: remove one idle or oldest worker.
- `q` or `Ctrl+C`: stop scheduling new requests and drain/flush active workers.
- A line in the terminal such as `Enter` confirms immediate API retry; it must
  not raise worker count.

Because terminal key delivery varies, the implementation should also expose
runtime controls through `SIGUSR1`/`SIGUSR2` where available, and document
terminal equivalents.

## Data and File Safety

Default candidate location:

```text
data/experts/<expert>/dirty-data.txt
```

Never choose `<expert>_train.txt` as an output target.

Each worker must hold a lock for its target file while appending.
Cross-process locking is preferable if the script is intended to run twice.
The append operation must use O_APPEND or an equivalent atomic append strategy.
UTF-8 and Unix newline output are expected.

Per-run log location:

```text
data/experts/<expert>/dirty-data.generator.log
```

Logs may contain timestamps, brief path, API status, line count, wait reason,
and worker state. Logs must not contain API keys or full authorization headers.

The script must remain compatible with:

- `python3 prep_data.py --name <expert> --input data/experts/<expert>/dirty-data.txt`
- `data/experts/<expert>/dirty-data.review.txt`
- `python3 merge_dirty_data.py [--require-v2] <expert>`

The runner must not create or modify review/verdict files.

## Testing Plan

Unit tests should cover:

- Brief discovery and repeated expert selection.
- `<append>` parsing across streaming chunk boundaries.
- Plaintext outside append tags.
- 500-line and 550-line limits.
- Incomplete final `User:`/`Joe:` block discard.
- Existing dirty-data append preservation.
- API key redaction.
- 401/403/404/429/500/503 handling.
- Usage retry schedule.
- Enter-to-retry wake-up.
- Network probe fallback.
- Worker ramp-up and ramp-down.
- Explicit max-worker limits.
- CPU/RAM cap parsing.
- Two workers targeting the same dirty file.

Integration tests should use a mock OpenCode executable emitting JSON events
and a mock brief, never a real API key or live model request.

Acceptance criteria:

- A brief can be selected once or repeatedly.
- `--all-briefs --expert greeting --expert emotion` processes only those experts.
- Live model output outside append is visible and not written.
- `<append>` content is appended to the correct dirty file and flushed.
- A 500-line append stops cleanly and starts the next turn.
- A 550-line append cuts the incomplete tail and is not written past the cutoff.
- Quota responses follow the usage schedule or an immediate Enter retry.
- Internet loss is detected and retried.
- No API secret appears in terminal output or files.
- No runner path writes to `*_train.txt`.
- Resource ceilings and explicit worker limits are enforced.

## Open Questions

1. Verify the supported OpenCode CLI version and `opencode run --format json`
   event contract on each target machine.
2. Confirm CLI error wording for quota and authentication failures so retry
   classification remains robust.
3. Confirm terminal key handling availability on the primary Linux/macOS/Termux
   environment.
