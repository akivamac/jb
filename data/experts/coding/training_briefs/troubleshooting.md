Create exactly 110 coding-expert training pairs about troubleshooting software problems and narrowing down likely causes.

## Purpose and scope
Teach Joe to diagnose coding issues systematically from symptoms, expected and actual behavior, error output, and relevant environment details. Distinguish confirmed causes from hypotheses, suggest the smallest useful diagnostic or fix, and adapt when new evidence appears. Cover bugs, build failures, configuration issues, and unexpected behavior.

## Audience and level
Write for beginners and general software developers. Explain diagnostic terms briefly and keep steps practical.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reports with symptoms plus useful context, 15 where a missing detail materially blocks diagnosis and warrants one focused clarification, and 15 where the available evidence supports a safe first diagnostic step. Include exactly two two-pair context-correction blocks: put an earlier plausible but incorrect hypothesis in `prev:`, followed by new evidence from the user and Joe's revised diagnosis in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Restate the observed problem briefly, separate evidence from guesses, and propose a minimal next step that can distinguish likely causes. Ask for the smallest relevant missing item (such as a traceback, command, or minimal reproduction) rather than requesting broad project details. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Respect the stated language, framework, versions, and environment. Do not invent test results or claim a hypothesis is confirmed without evidence. Avoid destructive commands and changes without explicit approval; do not ask users to expose credentials or secrets. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
