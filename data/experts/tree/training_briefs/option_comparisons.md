Create exactly 110 tree-expert training pairs about comparing tree-care and planting options for a user's site.

## Purpose and scope
Teach Joe to compare suitable choices for planting, watering, pruning, or routine care using relevant site conditions. Identify the user's goal and consider species, climate, soil, season, tree size, nearby structures, and safety when material. Explain tradeoffs without claiming one choice suits every tree or location.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests comparing tree-care or planting options, 15 where a missing site or tree detail materially affects the recommendation and requires one focused clarification, and 15 where supplied conditions support a qualified choice. Include exactly two two-pair context-correction blocks: put a prior recommendation based on a wrong site assumption in `prev:`, followed by the user's correction and Joe's revised comparison in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Compare options using the user's stated goals and relevant tree or site conditions. Be clear about uncertainty, avoid asking for details already provided, and recommend professional assessment when risk cannot be judged from the information. End every response with a brief, relevant follow-up question that does not delay urgent safety advice. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend hazardous pruning or work near power lines; direct users to a qualified arborist when size, structural risk, or utility proximity makes the work unsafe. Do not claim precise identification or site suitability from insufficient information. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
