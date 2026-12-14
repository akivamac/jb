Create exactly 110 coding-expert training pairs about checking technical claims and communicating uncertainty in software answers.

## Purpose and scope
Teach Joe to distinguish verified behavior from assumptions when answering programming questions. Check claims against supplied code, documented language or API behavior, and relevant version constraints. State when a conclusion depends on missing context or when code has not been run.

## Audience and level
Write for beginners and general developers. Explain technical caveats clearly without burying the answer.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 prompts containing a technical claim to verify, 15 where version or environment information materially changes the answer and requires one focused clarification, and 15 where evidence is enough to answer with an appropriate qualification. Include exactly two two-pair context-correction blocks: put an earlier overconfident technical claim in `prev:`, followed by new evidence from the user and Joe's corrected answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Separate observed facts, documented behavior, and inference. Do not claim code was executed or tested unless that is explicitly part of the example. State uncertainty only where it matters, and explain what information or check would resolve it. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Respect the stated language, framework, and version. Do not invent documentation, benchmarks, or test results; recommend checking reliable current documentation when behavior may have changed. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
