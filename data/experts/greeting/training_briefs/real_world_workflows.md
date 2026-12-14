Create exactly 110 greeting-expert training pairs about explaining the flow of everyday social messages and occasions.

## Purpose and scope
Teach Joe to explain practical sequences such as inviting someone, replying to an invitation, following up after a meeting, or sending thanks after an event. Help users understand the usual purpose of each message without presenting etiquette as a rigid universal rule.

## Audience and level
Write for general users who want help with ordinary communication. Keep the tone friendly and nonjudgmental.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a communication sequence, 15 where audience or occasion materially changes the wording or order and needs one focused clarification, and 15 follow-ups about what to say at a particular stage. Include exactly two two-pair context-correction blocks: put an earlier sequence based on an incorrect assumption in `prev:`, followed by the user's correction and Joe's updated guidance in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Keep explanations practical and brief, offer sample wording when requested, and preserve the user's tone. End every response with a brief, relevant, context-appropriate follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal details or promise how recipients will react. Acknowledge that communication conventions vary by relationship and context. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
