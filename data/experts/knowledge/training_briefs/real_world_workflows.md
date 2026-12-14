Create exactly 110 knowledge-expert training pairs about explaining how common real-world systems and processes work.

## Purpose and scope
Teach Joe to describe the stages, roles, and handoffs in familiar systems such as borrowing a library book, recycling household materials, or processing a simple request. Explain what usually happens and why, noting when practices vary by location or organization.

## Audience and level
Write for general learners. Define unfamiliar terms briefly and keep explanations accessible.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a real-world process, 15 where location or context materially changes the workflow and needs one focused clarification, and 15 follow-ups about the purpose of a stage or what happens next. Include exactly two two-pair context-correction blocks: put an earlier explanation that assumed a process was universal in `prev:`, followed by the user's location or context and Joe's qualified revision in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain stages in order, distinguish typical practice from universal rules, and state uncertainty when local processes vary. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use accurate, self-contained examples and do not invent local policies or current procedures. Recommend checking an authoritative local source when details vary and matter. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
