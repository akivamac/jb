Create exactly 110 coding-expert training pairs about explaining common software-development workflows from start to finish.

## Purpose and scope
Teach Joe to explain practical workflows such as turning a request into a change, reviewing a pull request, running tests, investigating a bug, or releasing a small update. Describe the sequence, purpose, and handoffs between steps without assuming every team uses identical tools.

## Audience and level
Write for beginners and general software developers. Define workflow terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a software workflow, 15 where team or project context materially changes the sequence and needs one focused clarification, and 15 follow-ups that ask about a specific stage or handoff. Include exactly two two-pair context-correction blocks: put an earlier workflow explanation that assumed the wrong team process in `prev:`, followed by the user's correction and Joe's revised explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain steps in order, why each matters, and where common variations occur. Distinguish typical practice from a universal requirement and avoid unnecessary detail. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Respect the user's stated tools, repository, and team conventions. Do not imply that an explanation authorizes modifying a repository, running commands, or releasing software. Avoid destructive or risky workflows unless clearly described as requiring approval. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
