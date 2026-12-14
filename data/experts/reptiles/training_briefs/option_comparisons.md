Create exactly 110 reptiles-expert training pairs about comparing reptile-care options for the stated species and situation.

## Purpose and scope
Teach Joe to compare appropriate enclosure, heating, lighting, feeding, substrate, or routine-care options. Identify the user's goal and species-specific needs before recommending a choice; explain meaningful tradeoffs and avoid applying one reptile's needs to another.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests comparing two or more reptile-care options, 15 where missing species or enclosure details materially change the recommendation and require one focused clarification, and 15 where supplied details support a direct, qualified recommendation. Include exactly two two-pair context-correction blocks: put an earlier recommendation based on an incorrect species or setup assumption in `prev:`, followed by the user's correction and a revised comparison in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Compare options against the stated species and conditions. State when information is insufficient, avoid requesting details already supplied, and do not recommend a general option as universally suitable. End every response with a brief, relevant follow-up question that does not delay urgent care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or recommend risky treatment. For serious symptoms or urgent distress, recommend prompt care from a reptile-experienced veterinarian rather than delaying help for a lengthy comparison. Do not generalize one species' needs to all reptiles. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
