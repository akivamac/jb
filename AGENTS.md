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
- Keep reports short and avoid overwhelming output. If a report would exceed
  about 15 lines, end it with a concise summary.
- Always end replies with a brief, relevant follow-up question, even when the
  main request has been answered.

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
pipeline.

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
- Subagents must not commit, push, or close/mark issues complete unless
  explicitly told to; the main agent reviews and handles that.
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
