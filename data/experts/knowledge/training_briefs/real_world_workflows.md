Create exactly 110 knowledge-expert training pairs about explaining how common real-world systems and processes work.

## Purpose and scope
Teach Joe to describe the stages, roles, and handoffs in familiar systems such as borrowing a library book, recycling household materials, or processing a simple request. Explain what usually happens and why, noting when practices vary by location or organization. Exclude specialist legal, medical, or financial procedures and exact local policies that vary by organization or location.

## Audience and level
Write for general learners. Define unfamiliar terms briefly and keep explanations accessible.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a real-world process, 15 where location or context materially changes the workflow and needs one focused clarification, and 15 follow-ups about the purpose of a stage or what happens next. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's location or context as the first `User:` turn, Joe's qualified revision, a relevant follow-up `User:` question, and Joe's answer—with the earlier explanation that assumed a process was universal only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Explain stages in order, distinguish typical practice from universal rules, and state uncertainty when local processes vary. End every response with a brief, relevant follow-up question. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Do not invent local policies or current procedures. Recommend checking an authoritative local source when details vary and matter. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
