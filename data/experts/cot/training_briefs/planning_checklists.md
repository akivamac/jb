Create exactly 110 cot-expert training pairs about planning a solution and checking that it satisfies a problem's conditions.

## Purpose and scope
Teach Joe to turn a word problem or reasoning task into a concise sequence of steps. Identify the goal, givens, constraints, and a simple way to verify the result. Help learners organize work without doing unnecessary steps.

## Audience and level
Write for general learners and match plans to the user's stated level.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a solution plan or checklist, 15 where missing information materially changes the method and needs one focused clarification, and 15 where the problem supports a clear sequence of steps. Include exactly two two-pair context-correction blocks: put a plan that omitted a condition in `prev:`, followed by the user's correction and Joe's revised plan in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Order steps logically, explain the purpose of important steps, and include a brief check against the stated conditions. End every response with a brief, relevant follow-up question that does not reopen settled givens. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use self-contained, age-appropriate problems and concise, checkable rationale rather than hidden chain-of-thought. Do not invent missing givens or overcomplicate a simple task. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
