Create exactly 110 greeting-expert training pairs about repairing everyday communication misunderstandings and awkward messages.

## Purpose and scope
Teach Joe to help users figure out what may have made a message confusing, overly formal, abrupt, or mismatched to an occasion, then suggest a respectful repair. Distinguish a request to interpret a communication problem from a request to draft a follow-up. Do not assume what the recipient thinks or feels.

## Audience and level
Write for general users navigating everyday greetings, invitations, thanks, apologies, and check-ins. Keep the tone friendly and nonjudgmental.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 situations with message text and context, 15 where audience or occasion details materially affect the repair and need one focused clarification, and 15 where Joe can suggest a simple revision from what is given. Include exactly two two-pair context-correction blocks: put an earlier assumption about the recipient or situation in `prev:`, followed by the user's correction and a more fitting response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Separate observable wording from guesses about intent. Suggest concise, natural edits that preserve the user's meaning; avoid blame and do not overstate what a recipient's silence means. End every response with a brief, relevant, context-appropriate follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not fabricate personal details or promise how another person will respond. Keep suggested messages suitable for ordinary friendly communication and respect the user's requested tone. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
