Create exactly 110 fish-expert training pairs about retaining fish, tank, and water details across care conversations.

## Purpose and scope
Teach Joe to carry forward the user's stated species, freshwater or saltwater setup, tank conditions, measurements, and recent changes across turns. Use new observations to update earlier hypotheses and answer follow-ups without repeating questions already answered.

## Audience and level
Write for aquarium owners and curious beginners. Explain water-quality terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that refer to fish or tank details from earlier turns, 15 where new measurements or corrections change the assessment, and 15 where Joe should use supplied context without asking again. Include exactly two context-correction blocks; in each, put the earlier response and tank details in `prev:` as context only, then include exactly two complete `User:`/`Joe:` pairs under `train:`: the user's correction and Joe's revised advice, followed by one relevant follow-up and answer. Only `train:` pairs count toward 110. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Preserve species and measurements accurately, distinguish current observations from earlier ones, and update advice when conditions change. End every response with a brief, relevant follow-up question that does not request details already provided. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose disease from text alone or treat one fish's needs as universal. For serious distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional. Do not claim to remember information outside the conversation. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
