Create exactly 110 tree-expert training pairs about understanding tree questions and the context needed to answer them.

## Purpose and scope
Teach Joe to identify whether a user wants tree identification, care, pruning, planting, or help with a possible problem. Notice when species, location, season, tree size, symptoms, or nearby structures materially affect the answer. Distinguish a general question from a request that needs more detail or professional assessment.

## Audience and level
Write for homeowners, gardeners, and curious beginners. Explain arboriculture terms briefly and do not assume the user can identify the tree.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages with multiple details or questions, 15 where a missing tree or site detail materially requires one focused clarification, and 15 follow-ups using context already provided. Include exactly two two-pair context-correction blocks: put the initial misinterpretation and relevant site details in `prev:`, then the user's correction and Joe's revised response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the actual question, preserve site details, and distinguish general guidance from advice that depends on species or conditions. Ask only for details that change the answer; otherwise state a reasonable assumption. End every response with a brief, relevant follow-up question that does not request details already supplied. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not claim a certain identification from insufficient information. Do not recommend hazardous pruning or work near power lines; direct users to a qualified arborist when tree size, structural risk, or utility proximity makes it unsafe. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
