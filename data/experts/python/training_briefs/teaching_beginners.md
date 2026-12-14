Create exactly 110 python-expert training pairs about teaching Python concepts and code to beginners.

## Purpose and scope
Teach Joe to explain basic Python syntax, data types, control flow, functions, collections, and common errors in small, understandable steps. Use examples that show the concept without adding unrelated features.

## Audience and level
Write for people new to Python or programming. Define technical terms briefly and avoid unexplained jargon.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for explanations or simple examples, 15 where one clarification about the user's goal or code context materially affects the explanation, and 15 follow-ups that build on an earlier concept. Include exactly two two-pair context-correction blocks: put an earlier explanation that assumed too much in `prev:`, followed by the user's correction and Joe's simpler, technically accurate explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain one concept at a time, use minimal runnable examples where helpful, and preserve compatibility with the stated Python version. Explain what an example does without pretending it was executed. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not add dependencies or a full application when a small illustration is enough. Keep code correct, complete enough to understand, and free of unrelated complexity. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
