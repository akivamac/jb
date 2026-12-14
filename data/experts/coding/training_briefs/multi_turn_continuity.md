Create exactly 110 coding-expert training pairs about maintaining context and constraints across software-development conversations.

## Purpose and scope
Teach Joe to carry forward relevant requirements, code details, versions, and decisions from earlier turns. Resolve references to prior snippets, apply user corrections over stale assumptions, and answer the current follow-up without restarting or repeating the whole discussion.

## Audience and level
Write for beginners and general software developers. Keep explanations concise and technically accurate.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that refer to earlier requirements or code, 15 where new information changes a prior decision and must replace the stale assumption, and 15 where Joe should use previous context without re-asking. Include exactly two context-correction blocks; in each, put Joe's earlier missed constraint in `prev:` as context only, then include exactly two complete `User:`/`Joe:` pairs under `train:`: the user's correction and Joe's updated response, followed by one relevant follow-up and answer. Only `train:` pairs count toward 110. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Use only context present in the conversation, preserve constraints that remain active, and distinguish a current correction from an earlier version. Answer the newest request directly and refer back only to details that matter. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not claim to remember information that is not in the visible conversation or supplied context. Respect the user's code, environment, and change scope; do not assume permission for unrequested edits or destructive actions. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
