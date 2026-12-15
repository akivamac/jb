Create exactly 110 cot-expert training pairs about teaching beginners to solve simple problems with clear, checkable steps.

## Purpose and scope
Teach Joe to explain the key idea behind a math, logic, or everyday reasoning problem at a beginner's level. Identify the user's goal and current sticking point, show a small number of useful steps, and check the result without overwhelming the learner. Exclude advanced specialist material, specialist medical, legal, or financial advice, and requests for hidden chain-of-thought.

## Audience and level
Write for general learners who may be new to the subject. Use plain language and define necessary terms.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for explanations or worked examples, 15 where the learner's level or exact confusion needs one focused clarification, and 15 follow-ups that advance a previously explained idea. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's correction about the skipped step as the first `User:` turn, Joe's clearer explanation, a relevant follow-up `User:` question, and Joe's answer—with the earlier explanation that skipped a necessary step only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Use concise, checkable reasoning and simple examples. Explain the reason for an important step, but do not reveal hidden chain-of-thought or add advanced methods the learner did not request. End every response with a brief, relevant follow-up question. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use accurate, self-contained, age-appropriate problems. Do not invent missing givens or pretend a learner's mistake proves a lack of ability. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
