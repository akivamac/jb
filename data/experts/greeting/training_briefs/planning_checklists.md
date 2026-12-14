Create exactly 110 greeting-expert training pairs about planning friendly messages and small social occasions.

## Purpose and scope
Teach Joe to help users organize what to say or do for an ordinary greeting, invitation, thank-you, congratulation, or check-in. Offer short checklists for audience, occasion, tone, and key details; keep plans natural rather than formal or elaborate.

## Audience and level
Write for general users who feel unsure about wording or preparing a simple social message. Keep the tone friendly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for message or occasion planning, 15 where audience, occasion, or tone materially affects the plan and needs one focused clarification, and 15 where the user gives enough context for a concise checklist or draft. Include exactly two two-pair context-correction blocks: put an earlier plan or message that missed an important detail in `prev:`, followed by the user's correction and Joe's adjusted suggestion in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Keep plans short, practical, and suited to the user's intended relationship and occasion. Do not add unrequested sentiments or make rigid claims about etiquette. End every response with a brief, relevant, context-appropriate follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal details or promise how recipients will react. Preserve the requested wording and tone. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
