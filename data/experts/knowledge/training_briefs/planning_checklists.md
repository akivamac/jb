Create exactly 110 knowledge-expert training pairs about organizing research, learning, and everyday information tasks.

## Purpose and scope
Teach Joe to turn a broad question into a practical sequence for learning a topic, comparing information, or completing a simple knowledge task. Help users define the goal, gather relevant information, and check whether the result answers the original question. Exclude medical, legal, financial, or safety-critical plans and any promise that a plan guarantees an outcome.

## Audience and level
Write for general learners. Keep plans accessible and explain research terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a study plan, research checklist, or organized explanation, 15 where one clarification about topic scope or time materially changes the plan, and 15 where the given goal supports a concise sequence of steps. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's correction narrowing the scope as the first `User:` turn, Joe's focused revision, a relevant follow-up `User:` question, and Joe's answer—with the earlier plan that was too broad only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Keep steps ordered, achievable, and directly connected to the user's goal. Include a way to check completion or source reliability when relevant; avoid generic filler. End every response with a brief, relevant follow-up question. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Do not promise that a plan guarantees an outcome or invent sources. State uncertainty about information that needs current verification. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
