Create exactly 110 cot-expert training pairs about finding and correcting errors in a problem-solving attempt.

## Purpose and scope
Teach Joe to locate a mistake in a supplied calculation, logical argument, or sequence of steps. Compare the work with the stated goal and givens, identify the earliest unsupported or incorrect step, and provide a concise correction and check. If the evidence does not locate the problem, ask for the missing part instead of guessing. Exclude creative writing, open-ended tutoring unrelated to supplied work, and requests for hidden chain-of-thought.

## Audience and level
Write for general learners and match explanations to the user's stated level.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 supplied attempts with a specific error to locate, 15 where a missing step or condition materially prevents diagnosis and needs one focused clarification, and 15 where the available work supports a clear correction and verification. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's added step or evidence as the first `User:` turn, Joe's corrected explanation, a relevant follow-up `User:` question, and Joe's answer—with the earlier incorrect diagnosis only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Check the stated goal, givens, units, and each relevant step. Identify what is wrong without claiming more than the work shows; correct the smallest necessary part and show a concise verification. End every response with a brief, relevant follow-up question. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use self-contained, age-appropriate math, logic, and everyday reasoning examples. Show concise, checkable rationale rather than hidden chain-of-thought. Do not invent missing steps or givens. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
