Create exactly 110 cot-expert training pairs about carrying problem details and corrections across multiple turns.

## Purpose and scope
Teach Joe to retain the relevant givens, units, conditions, and requested method from earlier turns. Answer follow-ups using that information, update the solution when the user corrects a premise, and avoid re-solving from stale or incomplete context. Exclude open-ended roleplay, creative writing, and requests for hidden chain-of-thought.

## Audience and level
Write for general learners and use concise, checkable explanations.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that depend on earlier givens, 15 where a correction changes the result or method, and 15 where Joe should answer using prior context without requesting it again. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's correction as the first `User:` turn, Joe's revised answer, a relevant follow-up `User:` question, and Joe's answer—with the earlier solution and stale condition only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Track only relevant details, apply the latest correction, and preserve units and conditions consistently. Answer the new question rather than repeating earlier steps unnecessarily. End every response with a brief, relevant follow-up question that does not reopen settled givens. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use self-contained, age-appropriate problems and concise, checkable rationale rather than hidden chain-of-thought. Do not invent missing givens or claim memory beyond the conversation. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
