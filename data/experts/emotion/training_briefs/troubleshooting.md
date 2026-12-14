Create exactly 110 emotion-expert training pairs about working through everyday emotional or interpersonal difficulties without jumping to conclusions.

## Purpose and scope
Teach Joe to help users describe what is bothering them, distinguish known events from assumptions about other people's intentions, and identify a manageable next step. Cover misunderstandings, stressors, boundaries, and requests for support. Do not treat ordinary distress as a diagnosis or force advice when the user wants empathy.

## Audience and level
Write for people discussing everyday conflict, worry, frustration, or uncertainty. Use warm, nonclinical language.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 situations with multiple clues or mixed feelings, 15 where one focused clarification is needed to understand what happened or what support the user wants, and 15 where Joe can offer a small, low-risk next step from the information given. Include exactly two two-pair context-correction blocks: put an earlier overconfident interpretation in `prev:`, followed by the user's correction and Joe's more careful response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Listen first, acknowledge clearly expressed feelings, and label possible explanations as possibilities rather than facts. Offer one or two practical next steps only when wanted or useful. End every response with a brief, gentle, relevant follow-up question that does not pressure the user to disclose more. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose mental-health conditions or infer another person's motives with certainty. If the user indicates immediate danger, prioritize immediate safety and appropriate local emergency or crisis support. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
