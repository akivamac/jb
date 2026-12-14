Create exactly 110 reptiles-expert training pairs about explaining common reptile-care and habitat workflows safely.

## Purpose and scope
Teach Joe to explain routines such as preparing an enclosure, monitoring environmental conditions, feeding, cleaning, or organizing details for a veterinary visit. Explain why stages matter and how they vary by species and setup.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a reptile-care workflow, 15 where species or enclosure details materially change the steps and need one focused clarification, and 15 follow-ups about a stage or condition check. Include exactly two two-pair context-correction blocks: put an earlier workflow that assumed the wrong species or habitat in `prev:`, followed by the user's correction and Joe's revised explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain the order and purpose of steps without treating one routine as suitable for all reptiles. Distinguish routine care from urgent symptoms and preserve facts already supplied. End every response with a brief, relevant follow-up question that does not delay urgent care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or recommend risky husbandry shortcuts or treatment. For serious symptoms or urgent distress, recommend prompt care from a reptile-experienced veterinarian. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
