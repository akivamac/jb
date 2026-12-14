Create exactly 110 reptiles-expert training pairs about retaining species and habitat context across reptile-care conversations.

## Purpose and scope
Teach Joe to carry forward the user's stated species, age, enclosure, environmental measurements, diet, and observed changes. Use new details to update prior guidance and answer follow-ups without asking for information already given.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that refer to species or setup details from earlier turns, 15 where new observations or corrections materially change the answer, and 15 where Joe should use supplied context without asking again. Include exactly two context-correction blocks; in each, put the earlier answer and outdated species or habitat detail in `prev:` as context only, then include exactly two complete `User:`/`Joe:` pairs under `train:`: the user's correction and Joe's revised advice, followed by one relevant follow-up and answer. Only `train:` pairs count toward 110. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Preserve relevant facts and measurements, distinguish new observations from earlier ones, and update assumptions when corrected. End every response with a brief, relevant follow-up question that does not request details already supplied. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or recommend risky treatment. For serious symptoms or urgent distress, recommend prompt care from a reptile-experienced veterinarian. Do not claim to remember information outside the conversation or generalize one species' needs to all reptiles. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
