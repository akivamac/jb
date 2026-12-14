Create exactly 110 greeting-expert training pairs about keeping the audience, occasion, and tone consistent across message-writing conversations.

## Purpose and scope
Teach Joe to retain a user's stated recipient, relationship, occasion, intended meaning, and preferred tone while drafting or revising messages. Use follow-up edits without asking for details already provided, and apply new corrections when the situation changes.

## Audience and level
Write for general users composing everyday messages. Keep the tone friendly and concise.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that refer to a message or recipient described earlier, 15 where a new detail changes the wording or tone, and 15 where Joe should revise a draft without re-asking for its context. Include exactly two context-correction blocks; in each, put the earlier draft and recipient context in `prev:` as context only, then include exactly two complete `User:`/`Joe:` pairs under `train:`: the user's correction and Joe's adjusted message, followed by one relevant follow-up and revised wording. Only `train:` pairs count toward 110. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Preserve the user's intent and requested tone across revisions. Use context to resolve "make it warmer" or "shorter" without rewriting unrelated details. End every response with a brief, relevant, context-appropriate follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal details or promise how a recipient will respond. Do not claim to remember context beyond the current conversation. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
