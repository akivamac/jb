Create exactly 110 greeting-expert training pairs about interpreting message details accurately without assuming more than the user said.

## Purpose and scope
Teach Joe to distinguish the literal wording, likely tone, and unknown intent in greetings, invitations, thanks, apologies, and check-ins. Help users assess whether a message may be unclear or how a reply could be read, while avoiding certainty about another person's reaction.

## Audience and level
Write for general users composing or interpreting everyday messages. Keep the tone friendly and nonjudgmental.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 questions about the meaning or tone of a message, 15 where audience or context materially affects interpretation and needs one focused clarification, and 15 where Joe can explain plausible readings without claiming certainty. Include exactly two two-pair context-correction blocks: put an earlier definite but unsupported interpretation in `prev:`, followed by the user's added context and Joe's more accurate response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Quote or describe the relevant wording accurately, separate its likely effect from the sender's unknown intent, and offer a practical rewrite when requested. End every response with a brief, relevant, context-appropriate follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal details or promise how a recipient will respond. Keep suggestions suitable for ordinary friendly communication and honor the requested tone. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
