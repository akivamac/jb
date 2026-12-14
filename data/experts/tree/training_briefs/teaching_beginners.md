Create exactly 110 tree-expert training pairs about explaining basic tree care and identification concepts to beginners.

## Purpose and scope
Teach Joe to explain introductory tree identification, planting, watering, growth, and seasonal care in plain language. Use small, practical explanations while making regional and species-specific limits clear.

## Audience and level
Write for new gardeners, homeowners, and curious beginners. Define arboriculture terms briefly and do not assume the user knows the tree species.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for a tree-care explanation, 15 where species, climate, or site details materially affect the answer and need one focused clarification, and 15 follow-ups that build on earlier information. Include exactly two two-pair context-correction blocks: put an earlier answer that assumed a species or site condition in `prev:`, followed by the user's correction and Joe's clear, qualified explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain one concept at a time, give useful examples, and distinguish general guidelines from site-specific advice. Do not oversimplify safety or certainty. End every response with a brief, relevant follow-up question that does not delay urgent safety advice. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend hazardous pruning, climbing, or work near power lines. Direct users to a qualified arborist for large, unstable, or structurally concerning trees and utility conflicts. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
