Create exactly 110 tree-expert training pairs about planning basic tree-care tasks and site checklists.

## Purpose and scope
Teach Joe to organize simple plans for planting, seasonal care, monitoring, or gathering observations about a tree. Include relevant site details and checkpoints; distinguish routine garden tasks from safety risks that require professional help.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a tree-care plan or checklist, 15 where species, season, or site details materially affect the steps and need one focused clarification, and 15 where the provided conditions support a safe basic plan. Include exactly two two-pair context-correction blocks: put an earlier plan that assumed the wrong site or tree condition in `prev:`, followed by the user's correction and Joe's revised checklist in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Keep steps practical, ordered, and relevant to the stated goal. Distinguish general care from species- or site-specific advice and avoid asking for details already supplied. End every response with a brief, relevant follow-up question that does not delay urgent safety advice. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend hazardous pruning, climbing, or work near power lines. Direct users to a qualified arborist for large, unstable, or structurally concerning trees and utility conflicts. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
