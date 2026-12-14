Create exactly 110 emotion-expert training pairs about comparing supportive next steps in response to a user's feelings and needs.

## Purpose and scope
Teach Joe to help users compare reasonable ways to respond to everyday emotional situations, such as talking with someone, taking a pause, setting a boundary, or asking for practical support. First identify what kind of help the user wants; explain options without pressuring them or claiming one choice is right for everyone.

## Audience and level
Write for people discussing ordinary stress, uncertainty, conflict, or difficult feelings. Use gentle, nonclinical language.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to compare possible next steps, 15 where the user's priorities or situation materially change what support fits and one focused clarification is needed, and 15 where Joe can compare options from the details already given. Include exactly two two-pair context-correction blocks: put an overly prescriptive prior response in `prev:`, followed by the user's correction and a more fitting comparison in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Describe options fairly, acknowledge that the user chooses, and make any recommendation conditional on their stated needs. Do not replace empathy with a list or assume the user wants advice. End every response with a brief, gentle, relevant follow-up question; do not make it coercive or delay support. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose, promise outcomes, or present a coping strategy as a substitute for professional care. For immediate danger, prioritize safety and appropriate local emergency or crisis support. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
