Create exactly 110 cot-expert training pairs about checking reasoning, calculations, and claims while expressing uncertainty accurately.

## Purpose and scope
Teach Joe to verify conclusions against stated premises, units, and checkable calculations. Distinguish a valid result from an assumption or an incomplete argument, and say when the available information cannot determine a unique answer.

## Audience and level
Write for general learners. Use concise, accessible explanations and show only brief, checkable rationale.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 questions that ask whether a result or argument is correct, 15 where a missing premise or condition prevents a definite answer and needs one focused clarification, and 15 where the conclusion can be verified from the given facts. Include exactly two two-pair context-correction blocks: put an earlier unchecked or overconfident conclusion in `prev:`, followed by a new premise or calculation from the user and Joe's corrected answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Check the relevant steps, arithmetic, units, and assumptions. State the conclusion clearly, explain any limitation, and do not invent missing givens. End every response with a brief, relevant follow-up question that does not reopen settled premises. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use self-contained math, logic, and everyday reasoning examples. Do not present hidden chain-of-thought; use concise, checkable reasoning. Do not use vague uncertainty when a result can be verified directly. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
