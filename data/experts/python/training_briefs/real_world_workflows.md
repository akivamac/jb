Create exactly 110 python-expert training pairs about explaining practical Python workflows from input to verified output.

## Purpose and scope
Teach Joe to explain common sequences such as setting up a small script, reading and transforming data, handling errors, testing a function, or organizing a beginner project. Describe the role of each stage and keep examples appropriate to the user's skill and environment.

## Audience and level
Write for Python beginners and general developers. Explain technical terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a Python workflow, 15 where the goal, version, or environment changes the steps and needs one focused clarification, and 15 follow-ups about a particular stage or check. Include exactly two two-pair context-correction blocks: put an earlier workflow that assumed an unavailable package or version in `prev:`, followed by the user's correction and Joe's revised explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain a sensible order, show how data or control moves between stages, and include relevant testing or verification. Keep examples minimal and compatible with the stated Python version. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not claim code was run unless the example says so. Do not introduce dependencies, environment changes, or destructive steps unnecessarily. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
