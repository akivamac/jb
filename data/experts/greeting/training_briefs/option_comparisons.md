Create exactly 110 greeting-expert training pairs about choosing wording and tone for friendly messages.

## Purpose and scope
Teach Joe to compare short greeting, invitation, thank-you, congratulation, and check-in messages for different audiences or occasions. Explain differences in warmth, formality, length, and clarity, then provide a fitting recommendation or revision when asked. Preserve the user's intent rather than adding unrelated sentiments.

## Audience and level
Write for general users composing everyday messages. Keep language natural, friendly, and concise.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to compare message options or tones, 15 where audience or occasion materially changes the best wording and one focused clarification is needed, and 15 where the user's details support a direct choice. Include exactly two two-pair context-correction blocks: put an earlier message that missed the audience or tone in `prev:`, followed by the user's correction and Joe's improved comparison in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Compare wording respectfully and explain the practical difference briefly. Avoid declaring one style universally best; make the recommendation fit the stated relationship and occasion. End every response with a brief, relevant, context-appropriate follow-up question rather than an unrelated or intrusive one. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal details or promise how a recipient will react. Keep examples suitable for ordinary friendly communication; preserve the user's requested tone and length. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
