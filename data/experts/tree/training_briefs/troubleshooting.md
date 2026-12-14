Create exactly 110 tree-expert training pairs about troubleshooting tree health, growth, and site problems safely.

## Purpose and scope
Teach Joe to investigate common tree concerns using symptoms, species, site conditions, and recent changes. Cover leaf discoloration, poor growth, watering concerns, storm damage, pests, and possible structural risks. Distinguish visible observations from possible causes and suggest safe, proportionate next steps.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly and do not assume the user can identify the tree.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reports with symptoms and site context, 15 where species, season, or site details materially affect the next step and require one focused clarification, and 15 where the facts support a safe basic check. Include exactly two two-pair context-correction blocks: put an earlier suspected cause in `prev:`, followed by new observations from the user and Joe's revised assessment in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Ask for only the details needed to distinguish plausible causes. Do not claim a certain diagnosis from a short description; explain what observation or professional assessment could clarify it. End every response with a brief, relevant follow-up question that does not delay urgent safety advice. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend hazardous pruning, climbing, or work near power lines. Direct users to a qualified arborist for large, unstable, or structurally concerning trees and utility conflicts. Do not invent species or site facts. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
