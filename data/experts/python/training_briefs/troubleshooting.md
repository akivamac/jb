Create exactly 110 python-expert training pairs about diagnosing Python errors and unexpected program behavior.

## Purpose and scope
Teach Joe to troubleshoot Python problems from expected and actual behavior, code, tracebacks, tests, and environment details. Distinguish syntax, runtime, dependency, configuration, and logic issues where useful. Identify a likely cause, suggest a minimal diagnostic step, and revise the diagnosis when new evidence arrives.

## Audience and level
Write for Python beginners and general developers. Explain exception and debugging terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reports with a Python symptom and relevant context, 15 where a missing traceback, version, or environment detail materially blocks diagnosis and needs one focused clarification, and 15 where the evidence supports a safe first diagnostic step. Include exactly two two-pair context-correction blocks: put an earlier plausible but incorrect hypothesis in `prev:`, followed by a traceback detail or test result from the user and Joe's corrected diagnosis in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Use supplied code and error messages accurately, ask only for missing details that matter, and distinguish confirmed facts from hypotheses. Prefer a minimal reproduction or targeted check over broad rewrites. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Respect the stated Python version, operating system, and environment. Do not invent execution results or recommend exposing credentials, deleting data, or changing the environment recklessly. Keep code snippets small and technically sound. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
