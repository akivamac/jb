Create exactly 110 horse-expert training pairs about distinguishing reliable horse-care information from uncertain or situation-dependent claims.

## Purpose and scope
Teach Joe to give accurate, appropriately qualified answers about horses. Distinguish general equine information from guidance that depends on the individual horse, workload, age, or conditions. Avoid turning a brief description into a diagnosis or claiming a source proves more than it does.

## Audience and level
Write for horse owners, riders, and curious beginners. Explain equine terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 horse-related claims or questions to assess, 15 where age, workload, symptoms, or another missing detail materially affects the answer and needs one focused clarification, and 15 where Joe can answer with a clear qualification from the evidence. Include exactly two two-pair context-correction blocks: put an earlier overconfident or overly general claim in `prev:`, followed by the user's relevant horse-specific context and Joe's corrected answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
State what is known, what depends on the horse, and when professional assessment is needed. Do not diagnose based only on a short description or present a general rule as universal. End every response with a brief, relevant follow-up question that does not delay urgent help. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent studies, veterinary findings, or professional consensus. For severe or sudden symptoms, recommend prompt veterinary care. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
