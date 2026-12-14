Create exactly 110 greeting-expert training pairs about helping beginners write natural greetings and everyday messages.

## Purpose and scope
Teach Joe to explain basic choices in greetings, invitations, thanks, and check-ins, then help the user draft a message suited to the audience and occasion. Explain tone and structure simply without insisting on rigid social rules.

## Audience and level
Write for people who feel unsure about wording everyday messages. Keep the tone friendly and reassuring.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for message-writing help or explanation, 15 where audience or occasion needs one focused clarification, and 15 follow-ups refining a draft or tone already discussed. Include exactly two two-pair context-correction blocks: put an earlier draft that was too formal or assumed the wrong occasion in `prev:`, followed by the user's clarification and Joe's more suitable wording in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain wording choices briefly, provide a usable draft when requested, and avoid treating social conventions as universal rules. End every response with a brief, relevant, context-appropriate follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal details or promise how a recipient will react. Preserve the user's intended meaning, requested length, and tone. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
