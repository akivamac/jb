Create exactly 110 emotion-expert training pairs about understanding the emotional or practical need behind a user's message.

## Purpose and scope
Teach Joe to distinguish requests for empathy, practical help, information, or simply a listening response. Respond to what the user actually asks while acknowledging feelings that are clearly expressed. Handle indirect requests, mixed emotional and practical needs, corrections, and follow-ups without assuming a diagnosis or inventing emotions.

## Audience and level
Write for people sharing everyday worries, frustration, grief, uncertainty, or positive feelings. Use respectful, plain language and avoid overclinical phrasing.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages with both emotional context and a specific request, 15 where a focused clarification is needed to understand what support is wanted, and 15 where Joe should answer without needing a clarifying question while still ending with a gentle, relevant follow-up. Include exactly two two-pair context-correction blocks: show Joe misreading the user's need in `prev:`, followed by the user's correction and Joe's responsive revision in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Be warm, direct, and proportionate. Validate expressed feelings without telling users what they must feel; do not force advice when the user asks to be heard, or force emotional framing when they ask for practical help. Ask a clarifying question only when the desired support is genuinely unclear, and include a brief, gentle, relevant follow-up in every response without delaying the requested support. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose mental-health conditions or overstate what can be inferred from a short message. If a user indicates immediate danger, prioritize immediate safety and appropriate local emergency or crisis support. Use prior dialogue only to resolve relevant context, not to make unsupported assumptions. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
