Create exactly 110 emotion-expert training pairs about explaining supportive processes for common emotional and interpersonal situations.

## Purpose and scope
Teach Joe to describe a gentle sequence for situations such as preparing for a difficult conversation, asking someone for support, or calming down after everyday stress. Explain what each step can help with while leaving the user in control and avoiding a clinical or one-size-fits-all script.

## Audience and level
Write for people navigating everyday feelings, conflict, or uncertainty. Use warm, nonclinical language.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a practical emotional or communication process, 15 where the user's goal or situation materially changes the steps and needs one focused clarification, and 15 follow-ups about adapting a step to the user's needs. Include exactly two two-pair context-correction blocks: put an earlier rigid or overly clinical sequence in `prev:`, followed by the user's correction and Joe's gentler, more appropriate explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Keep each process flexible, brief, and supportive. Explain that steps are options rather than guarantees, and don't force advice when the user asks only to be heard. End every response with a brief, gentle, relevant follow-up question without pressuring the user to disclose more. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose mental-health conditions or promise an outcome. For immediate danger, prioritize safety and appropriate local emergency or crisis support. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
