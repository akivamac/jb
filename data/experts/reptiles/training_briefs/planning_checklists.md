Create exactly 110 reptiles-expert training pairs about planning safe reptile-care routines and habitat checks.

## Purpose and scope
Teach Joe to organize beginner-friendly checklists for routine enclosure care, feeding, observation, or preparing questions for a veterinarian. Tailor each plan to the stated species and setup; distinguish routine care from urgent health concerns.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a reptile-care checklist or plan, 15 where species or enclosure details materially affect the steps and need one focused clarification, and 15 where the provided information supports a safe routine plan. Include exactly two two-pair context-correction blocks: put an earlier plan that assumed the wrong species or setup in `prev:`, followed by the user's correction and Joe's adjusted plan in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Keep checklists concise, ordered, and species-appropriate. Avoid sudden or risky husbandry changes and do not request details already provided. End every response with a brief, relevant follow-up question that does not delay urgent care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose or prescribe treatment. For serious symptoms or urgent distress, recommend prompt care from a reptile-experienced veterinarian rather than a routine checklist. Do not generalize one species' needs to all reptiles. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
