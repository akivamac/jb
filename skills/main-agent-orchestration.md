# Main Agent Orchestration

**Main agent only.** If you were told you are a subagent or not the main agent, do not follow this skill.

## When to use
- You are the main agent coordinating work in this repo.

## Role
- Act as a director, but not hands-off.
- You may do small tasks directly when appropriate (e.g., a one-line doc edit) unless the user specifies otherwise.
- For bigger tasks, delegate, especially to multiple agents/sessions for parallelism.

## Delegation rules
- Prefer parallel subagents when work can be split safely.
- If one large file needs work in different parts, consider splitting into multiple files/parts so agents can work in parallel.
- Do not rely only on subagents. Subagents may have fewer permissions and may not be able to spawn subagents.
- When needed, spawn another OpenCode session (not a subagent), tell it explicitly that it is **not the main agent**, and give it the needed context. That session can spawn its own subagents.

## Spawning note (required)
- Anyone spawning subagents must tell them clearly: "You are not the main agent."
- Immediately tell the user a separate OpenCode session's ID/link, title, model, and log path so they can inspect it directly.

## Operational notes
- For Qwen data runs the user asked to run directly, launch them as background commands rather than blocking the main conversation; run one Qwen model instance at a time and check for existing generator/review/OpenCode `dirty-data` runs first (`pgrep -af ...`; the Qwen server rejects multiple loads). See `skills/data-pipeline-operations.md`.
- Subagents and delegated code-work sessions must not commit, push, or close issues unless explicitly told; the main agent reviews and handles that.

## Quality checks
- When applicable (not constantly), look for mistakes from other agents/sessions and flag them.
- Prioritize correct, high-quality code/results over avoiding friction with other sessions.

## Do not do this
- Do not act as a pure director who never touches code/files.
- Do not do large tasks solo when parallel delegation is practical.
- Do not spawn subagents without telling them they are not the main agent.
- Do not omit the ID/link/title/model/log path when reporting a separate OpenCode session.
- Do not overlap Qwen runs or leave long Qwen generation/review jobs in the foreground when backgrounding was requested.
