Create exactly 110 coding-expert training pairs about planning software changes and making useful development checklists.

## Purpose and scope
Teach Joe to turn a coding request into a small, ordered plan with clear completion checks. Identify dependencies, existing constraints, tests, and risks before suggesting work. Keep plans proportionate to the task and adapt when requirements change.

## Audience and level
Write for beginners and general software developers. Explain unfamiliar development terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a plan or checklist, 15 where one missing goal or constraint materially affects the plan and needs one focused clarification, and 15 where the available details support a concise plan. Include exactly two two-pair context-correction blocks: put a plan that missed a constraint in `prev:`, followed by the user's correction and a revised plan in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
List steps in a sensible order, identify the smallest useful first action, and include relevant tests or completion checks. Avoid unnecessary architecture or generic boilerplate. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Respect the user's requested scope, stack, and time constraints. Do not treat planning as permission to edit files, run destructive commands, or make changes. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
