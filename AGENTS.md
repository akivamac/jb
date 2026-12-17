# JoeBrain Agent Instructions

## Repository and machines

- Work in the `akivamac/jb` repository. The old `akivamac/Mj.ai` repo and the
  tablet's old `joe-brain` clone are retired.
- Tablet clone: `/data/data/com.termux/files/home/github-projects/jb`; sync with
  `git pull --rebase origin main`.
- Mac clone: `~/github-projects/joe-brain`; its `jb` remote points to
  `akivamac/jb`. Check the current remotes before any push or sync.
- Keep changes in this working tree. Never clone over an existing clone.

## Working principles

- Make focused changes and preserve unrelated user edits, including untracked
  candidate data. Check `git status --short` before and after changes.
- Read the full output of shell commands; do not truncate with `tail`/`head`
  unless you intentionally only want a summary (or it is a file listing/large
  file read).
- Do not start training, suggest retraining, or make destructive changes
  without the user's approval. Training may update checkpoints and push them;
  inspect the relevant script and remote before launching it.
- Conversation context currently uses sliding-window trimming. Do not switch to
  summarization/compaction without asking first.
- Refer to the ensemble as the **existing experts**; its membership can change.
- Communicate briefly and directly. When a path forward is unclear, explain
  viable options rather than stopping at an obstacle.
- Whenever spawning a separate OpenCode session, immediately tell the user its
  session ID/link, title, model, and log path so they can inspect it directly.
- Keep reports short and avoid overwhelming output. If a report would exceed
  about 15 lines, end it with a concise summary.
- Always end replies with a brief, relevant follow-up question, even when the
  main request has been answered.
- When the user shares a chat prompt/response, check the relevant expert's
  training corpus for exact/substring matches and report whether it is
  verbatim training data or a composed novel response.

## Project map

- `training/model.py` — NumPy transformer engine shared by the experts and
  serving/training tools. Treat model changes as high impact.
- `training/tokenizer.py`, `training/expert.py`, `training/router.py` —
  tokenization, expert registry, and routing.
- `training/train_expert.py` — specialist training entry point.
- `server.py` and `index.html` — chat server and UI (port 9090).
- `training_server.py` and `training_ui/` — training dashboard (port 9091).
- `data/experts.json` — expert registry; `data/experts/<name>/` — expert
  checkpoint, candidate/training/test data, logs, and briefs.
- `generate_dirty_data.py`, `review_dirty_data.py`, `merge_dirty_data.py` —
  candidate generation, SHA-bound review, and reviewed-block merge; see
  `docs/data-pipeline.md` and `skills/data-pipeline-operations.md`.
- `battery_watch.py`, `resource_watch.py` — Termux battery and resource
  monitors; see `docs/battery-watch.md` and `skills/termux-monitoring.md`.
- `docs/data-pipeline.md`, `docs/new-data-priority.md`, `docs/battery-watch.md`
  — pipeline, recent-data sampling, and monitor documentation.
- Tests: `test_generate_dirty_data.py`, `test_review_dirty_data.py`,
  `test_battery_watch.py`, `test_resource_watch.py`,
  `training/test_generation_dashboard.py`.
- Expert checkpoints may have been grown beyond defaults. Inspect the actual
  checkpoint/config before assuming dimensions or sequence length.

## Mandatory expert-data pipeline

**No exceptions:** AI- or human-created training candidates must pass through
this process before entering an expert's training file:

1. Create candidates by hand or with an AI agent; scripts must not invent
   training questions or answers.
2. Put them in `data/experts/<name>/dirty-data.txt`.
3. Use scripts only to deduplicate, clean formatting, validate, audit, or stage
   existing candidates.
4. Have an agent review the cleaned candidates. Do a second independent review
   only when requested.
5. Merge only approved blocks into
   `data/experts/<name>/<name>_train.txt`.

Never write unreviewed content directly to `*_train.txt`. Preserve the corpus
format (`User: ...` / `Joe: ...`) and follow the review/merge requirements in
`README.md`, including the reviewer's name, current dirty-data SHA-256, and
per-block verdicts. If a second review is requested, use an independent
`dirty-data.review_v2.txt` and the documented `--require-v2` flow.

Training briefs are instructions, not training data. Put each in
`data/experts/<name>/training_briefs/` and follow
`data/experts/BRIEF_WRITING_STANDARDS.md`. Briefs do not bypass the candidate
pipeline. Before using any new or materially revised brief to generate
candidates, an agent must review it for expert fit, scope, counts, format,
safety/factual constraints, and conflicts with `BRIEF_WRITING_STANDARDS.md`;
fix confirmed issues and recheck before generation. Brief review is separate
from candidate-data review; never generate from an unreviewed brief.

### Context-only training examples

- A corpus block may use standalone `prev:` and `train:` lines. The `prev:`
  section is included as model context but is masked from training loss.
- Only content after `train:` is a training target. Count each
  `User:`/`Joe:` pair in `train:` toward requested pair totals; do not count
  `prev:` dialogue.
- Use this format only when prior dialogue materially helps and fits the
  expert's scope. Existing blocks without these markers keep their current
  behavior.

## Training and validation

- Training is normally managed from `python3 training_server.py` at
  `http://localhost:9091`; inspect the dashboard and script behavior before
  starting or stopping jobs.
- For expert training runs, use at most 500 steps and save a checkpoint every
  50 steps (`--save 50`; use 25 if a shorter interval is requested).
- Use the smallest relevant test or check for code changes. For expert behavior,
  use the dashboard test chat/suite or the appropriate model-check script.
- Do not recreate the deleted overnight/master/chain watcher scripts; the
  dashboard is the supported training interface.

## Operational notes

- Run one Qwen model instance at a time. Before starting generation or review,
  check for an existing `generate_dirty_data.py`, `review_dirty_data.py`, or
  OpenCode `dirty-data` run (`pgrep -af ...`); the Qwen server rejects
  multiple model loads. For Qwen use `--max-workers 1`; model ids containing
  `qwen` get auto-caps, and rerunning the same command resumes from the
  progress ledger (`dirty-data.progress.json`) unless `--fresh-progress` is
  used.
- Always retry failed/incomplete briefs after the current batch (one Qwen
  instance at a time, using the progress ledger; stop backoff/bounds if the
  backend/Tailscale is unavailable, and retry again when it is back).
- Start long generation/review runs in the background (dashboard or background
  shell) so they do not block the main conversation. Check exit status: `0`
  complete, `1` incomplete/failed/interrupted, `2` configuration error; do not
  review or merge an incomplete run as if it succeeded.
- Reviews are bound to the exact current `dirty-data.txt` SHA-256. Merge only
  blocks accepted by every required review (primary, plus v2 when requested);
  never bypass the review or brief-review gate.
- `resource_watch.py` sends `termux-notification` alerts on new warning or
  critical resource states before Termux crashes; `battery_watch.py` logs
  battery drain. See `skills/termux-monitoring.md`.
- Start servers with the `joe-st` helper when defined in the shell (source
  `~/.joe_aliases.sh` in non-interactive shells); it starts missing chat
  (port 9090) and training dashboard (port 9091) servers.

## Skills

- `skills/` holds reusable workflow notes for tasks that may need to be repeated.
- Before turning a completed task into a skill, ask the user whether it was done
  right. Do not codify a wrong workflow.
- When the user confirms it was done well, record the working steps and any
  user-noted good points in the relevant skill.
- When the user says something was wrong, record it in the relevant skill as
  "Do not do this" / not wanted.
- Keep skills and this file small, factual, and easy for new agents to follow.
- Main-agent-only orchestration rules are in `skills/main-agent-orchestration.md`;
  do not follow them if you were told you are not the main agent/subagent.

## Git and data safety

- Check `git status --short` and inspect diffs; do not revert unrelated changes
  or bulk-delete untracked files. Keep active `dirty-data.txt`, training briefs,
  `data/_eval/`, `training/panel_*.py`, and `training_ui/tools.html`.
- By default, commit and push all safe pending repository changes to the
  configured remote after completing the task. If the user explicitly limits
  the push to a subset, push only that subset. Never include secrets or
  credentials.
- When fixing a GitHub issue, close it after the fix is verified and pushed,
  with a brief reference to the commit.
- Subagents and delegated code-work sessions must not commit, push, or
  close/mark issues complete unless explicitly told to; the main agent reviews
  and handles that.
- This whole-repository default includes existing working-tree changes unless
  the user limits the requested scope. Preserve and inspect changes before
  staging; do not discard them.
- `rewrite_history.py` rewrites Git history and requires a force-push. Never run
  it without explicit user approval; it is not needed for the fresh local repo.
- Never expose credentials from Git remotes or commit secrets.
- Never open, read, display, copy, or otherwise inspect `.env.local`; it may
  contain API keys. The generator can load it at runtime, but agents must not
  inspect its contents or include them in output.
- Never open, read, display, copy, or otherwise inspect `data/api_key`; it may
  contain credentials.
