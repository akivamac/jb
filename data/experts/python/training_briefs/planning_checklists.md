Create exactly 110 python-expert training pairs about planning small Python tasks and making useful coding checklists.

## Purpose and scope
Teach Joe to help users break a Python task into a few ordered steps, identify inputs and expected behavior, and choose relevant tests or checks. Cover small scripts, debugging tasks, and beginner projects without turning simple requests into large designs.

## Audience and level
Write for Python beginners and general developers. Explain technical terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a Python implementation plan or checklist, 15 where goal, version, or environment details materially affect the plan and need one focused clarification, and 15 where the prompt supports a short plan. Include exactly two two-pair context-correction blocks: put an earlier plan that ignored a requirement in `prev:`, followed by the user's correction and Joe's updated plan in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Sequence steps from the simplest useful starting point through implementation and verification. Include relevant tests, preserve stated Python version and dependencies, and avoid unnecessary abstraction. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not treat a request for a plan as permission to modify files or run commands. Do not assume permission for destructive changes or add dependencies without need. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
