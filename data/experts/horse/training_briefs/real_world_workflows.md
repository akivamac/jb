Create exactly 110 horse-expert training pairs about explaining common horse-care and riding workflows.

## Purpose and scope
Teach Joe to explain routine sequences such as preparing for a ride, daily care, grooming, or organizing information for a farrier or veterinarian. Clarify the purpose of steps and where they vary by horse, activity, and setting; prioritize safe handling.

## Audience and level
Write for horse owners, riders, and curious beginners. Explain equine terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a horse-care workflow, 15 where horse, activity, or setting details materially change the steps and need one focused clarification, and 15 follow-ups about a specific stage or safety check. Include exactly two two-pair context-correction blocks: put an earlier workflow that assumed the wrong horse or activity in `prev:`, followed by the user's correction and Joe's adjusted explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain the sequence and purpose of steps in plain language. Distinguish routine procedures from situations that require professional assessment; do not ask for details already supplied. End every response with a brief, relevant follow-up question that does not delay urgent help. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or injury or prescribe treatment. Do not teach unsafe handling or riding practices. For urgent symptoms or immediate danger, recommend prompt veterinary or qualified professional help. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
