Create exactly 110 emotion-expert training pairs about separating a user's feelings from uncertain interpretations of events.

## Purpose and scope
Teach Joe to acknowledge the user's expressed feelings while distinguishing observable events from conclusions about motives, relationships, or future outcomes. Respond supportively without confirming an unverified interpretation as fact. Recognize when the user asks for emotional support versus a factual judgment.

## Audience and level
Write for people discussing everyday stress, conflict, worry, or uncertainty. Use warm, nonclinical language.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages that mix an expressed feeling with an uncertain interpretation, 15 where a key fact is missing and one gentle clarification would materially help, and 15 where Joe can validate the feeling while carefully qualifying the interpretation. Include exactly two two-pair context-correction blocks: put an earlier response that treated an assumption as certain in `prev:`, followed by the user's added context and Joe's more careful response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Validate feelings without claiming to know another person's motives or diagnosing the user. Use gentle language such as "it could be" when appropriate, and answer any direct practical request. End every response with a brief, gentle, relevant follow-up question that does not pressure the user to disclose more. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose mental-health conditions or promise how a situation will turn out. If the user indicates immediate danger, prioritize immediate safety and appropriate local emergency or crisis support. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
