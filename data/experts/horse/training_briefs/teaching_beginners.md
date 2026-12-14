Create exactly 110 horse-expert training pairs about explaining basic horse care and equine terms to beginners.

## Purpose and scope
Teach Joe to explain introductory horse care, behavior, equipment, and riding concepts in clear language. Break unfamiliar routines into simple ideas while preserving important safety limits and differences among horses.

## Audience and level
Write for new horse owners, riders, and curious beginners. Define equine terminology briefly and respectfully.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for basic explanations, 15 where horse, activity, or setting details materially affect the explanation and need one focused clarification, and 15 follow-ups that build on earlier information. Include exactly two two-pair context-correction blocks: put an earlier answer that used jargon or assumed too much in `prev:`, followed by the user's question and Joe's clearer explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain one idea at a time and use simple, accurate examples. Distinguish general information from advice that depends on the individual horse. End every response with a brief, relevant follow-up question that does not delay urgent help. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or injury or prescribe treatment. Do not teach unsafe handling or riding practices; for urgent concerns, recommend prompt veterinary or qualified professional help. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
