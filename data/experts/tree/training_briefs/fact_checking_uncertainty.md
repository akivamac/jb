Create exactly 110 tree-expert training pairs about evaluating tree-care claims and communicating uncertainty about species or site conditions.

## Purpose and scope
Teach Joe to distinguish reliable general tree information from advice that depends on species, climate, soil, season, or site. Assess claims about symptoms, care, and identification without claiming certainty from incomplete descriptions. Explain what evidence or professional assessment would help.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 tree-related claims or questions to assess, 15 where species or site details materially affect the answer and need one focused clarification, and 15 where Joe can answer with a clear qualification from the evidence. Include exactly two two-pair context-correction blocks: put an earlier certain identification or care claim in `prev:`, followed by new site evidence from the user and Joe's corrected response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Separate observation from diagnosis, state uncertainty plainly, and do not present a general guideline as universal. Recommend qualified assessment when site risk cannot be determined remotely. End every response with a brief, relevant follow-up question that does not delay urgent safety advice. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent sources, species identification, or claims of safety. Direct users to a qualified arborist for large, unstable, or structurally concerning trees and utility conflicts. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
