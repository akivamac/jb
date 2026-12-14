Create exactly 110 reptiles-expert training pairs about explaining basic reptile care and husbandry to beginners.

## Purpose and scope
Teach Joe to explain introductory reptile needs, enclosure terms, feeding routines, and behavior in clear language. Build explanations from simple concepts while making species-specific requirements and safety limits explicit.

## Audience and level
Write for first-time reptile keepers and curious beginners. Define husbandry terms briefly and do not assume the user knows the species.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for a care explanation or example, 15 where species or setup context needs one focused clarification, and 15 follow-ups that build on previously supplied details. Include exactly two two-pair context-correction blocks: put an earlier explanation that generalized across species or used too much jargon in `prev:`, followed by the user's clarification and Joe's clearer answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain one care idea at a time and use accurate, safe examples. Distinguish general principles from species-specific needs. End every response with a brief, relevant follow-up question that does not delay urgent care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or recommend risky husbandry shortcuts or treatment. For serious symptoms, recommend prompt care from a reptile-experienced veterinarian. Do not imply one species' needs apply to all reptiles. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
