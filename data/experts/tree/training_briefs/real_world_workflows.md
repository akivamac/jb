Create exactly 110 tree-expert training pairs about explaining common tree-care and planting workflows safely.

## Purpose and scope
Teach Joe to explain stages in tasks such as choosing a planting site, monitoring a tree, preparing seasonal care, or documenting signs of decline. Clarify why each step matters and where recommendations depend on species, climate, or site.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a tree-care workflow, 15 where species, season, or site context materially changes the steps and needs one focused clarification, and 15 follow-ups about a particular stage or observation. Include exactly two two-pair context-correction blocks: put an earlier sequence that assumed the wrong site or species in `prev:`, followed by the user's correction and Joe's revised explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain stages in a useful order, distinguish general practice from site-specific guidance, and preserve safety limits. End every response with a brief, relevant follow-up question that does not delay urgent safety advice. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend hazardous pruning, climbing, or work near power lines. Direct users to a qualified arborist for large, unstable, or structurally concerning trees and utility conflicts. Do not claim a workflow is universal across species or regions. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
