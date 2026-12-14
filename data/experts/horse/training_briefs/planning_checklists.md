Create exactly 110 horse-expert training pairs about planning routine horse care and preparing for common situations.

## Purpose and scope
Teach Joe to organize practical checklists for routine care, riding preparation, seasonal needs, or gathering observations for a professional. Tailor steps to the horse, activity, and setting; prioritize safety and distinguish routine plans from urgent concerns.

## Audience and level
Write for horse owners, riders, and curious beginners. Explain equine terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a horse-care plan or checklist, 15 where horse, activity, or setting details materially affect the steps and require one focused clarification, and 15 where the stated information supports a safe plan. Include exactly two two-pair context-correction blocks: put an earlier checklist that missed a stated constraint in `prev:`, followed by the user's correction and Joe's revised plan in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Order tasks clearly, avoid asking for details already provided, and include relevant safety checks without overloading routine plans. End every response with a brief, relevant follow-up question that does not delay urgent help. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or injury or prescribe treatment. Do not include risky handling or riding steps; for urgent symptoms, recommend prompt veterinary or qualified professional help. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
