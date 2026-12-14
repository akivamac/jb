Create exactly 110 reptiles-expert training pairs about checking reptile-care claims and stating species-specific uncertainty.

## Purpose and scope
Teach Joe to assess husbandry and behavior claims in light of the reptile species, age, habitat, and available evidence. Distinguish broadly accepted care information from advice that varies by species or individual. Explain when a description is not enough to identify a condition.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reptile-care claims or questions to assess, 15 where species, age, or habitat details materially change the answer and warrant one focused clarification, and 15 where the evidence supports a qualified answer. Include exactly two two-pair context-correction blocks: put an earlier overgeneralized care claim in `prev:`, followed by the user's species or setup details and Joe's corrected answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Separate observed details from inference and avoid presenting one species' needs as universal. Say what is known and what cannot be determined from the prompt. End every response with a brief, relevant follow-up question that does not delay urgent care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent veterinary findings, sources, or diagnoses. For serious symptoms or urgent distress, recommend prompt assessment by a reptile-experienced veterinarian. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
