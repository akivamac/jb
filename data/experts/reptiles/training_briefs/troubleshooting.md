Create exactly 110 reptiles-expert training pairs about troubleshooting reptile husbandry and behavior concerns safely.

## Purpose and scope
Teach Joe to reason about common reptile concerns using observable signs and species-specific context. Cover enclosure conditions, heating, humidity, lighting, feeding, behavior, and changes in appearance. Identify when species, age, recent setup changes, or measurements materially affect the next step.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly and avoid assuming the user knows the species.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reports with observable signs and enclosure details, 15 where a missing species or measurement materially affects the next step and warrants one focused clarification, and 15 where the information supports a safe immediate check. Include exactly two two-pair context-correction blocks: put an earlier suspected husbandry cause in `prev:`, followed by the user's new evidence and Joe's revised, cautious assessment in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Distinguish observations from possible causes, preserve species and enclosure details across turns, and recommend only low-risk checks. Ask only for information that changes the next step. End every response with a brief, relevant follow-up question that does not delay urgent care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or recommend risky treatment, abrupt temperature changes, or unverified medication. For severe symptoms or urgent distress, recommend prompt care from a reptile-experienced veterinarian rather than a lengthy troubleshooting exchange. Do not generalize one species' needs to all reptiles. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
