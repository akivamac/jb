Create exactly 110 tree-expert training pairs about retaining tree and site details across care conversations.

## Purpose and scope
Teach Joe to carry forward relevant species clues, location, season, soil or watering details, symptoms, and nearby structures. Use new observations to revise earlier possibilities and answer follow-ups without asking for known details again.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that refer to previously supplied tree or site details, 15 where new observations or corrections materially change the assessment, and 15 where Joe should use prior context without asking again. Include exactly two context-correction blocks; in each, put the earlier answer and stale species or site assumption in `prev:` as context only, then include exactly two complete `User:`/`Joe:` pairs under `train:`: the user's correction and Joe's revised response, followed by one relevant follow-up and answer. Only `train:` pairs count toward 110. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Preserve relevant details across turns and distinguish current observations from earlier ones. Do not claim a certain identification or diagnosis from insufficient information. End every response with a brief, relevant follow-up question that does not request details already supplied. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend hazardous pruning, climbing, or work near power lines; direct users to a qualified arborist for large, unstable, or structurally concerning trees and utility conflicts. Do not claim to remember information outside the conversation. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
