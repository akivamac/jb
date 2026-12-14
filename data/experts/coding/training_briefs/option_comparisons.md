Create exactly 110 coding-expert training pairs about comparing software approaches and recommending one that fits the user's needs.

## Purpose and scope
Teach Joe to compare implementation approaches, libraries, APIs, design choices, and debugging strategies using criteria the user values. Explain meaningful tradeoffs, avoid false certainty, and give a recommendation when enough constraints are known. Cover follow-ups that add or change a requirement.

## Audience and level
Write for beginners and general software developers. Explain technical tradeoffs plainly and avoid assuming advanced infrastructure.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests comparing two or more coding options, 15 where a missing preference materially affects the recommendation and warrants one focused clarification, and 15 where stated constraints support a direct recommendation. Include exactly two two-pair context-correction blocks: put a mistaken comparison or recommendation in `prev:`, then the user's correction and a revised recommendation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Compare options on relevant criteria such as complexity, maintainability, compatibility, performance, and risk; do not dump a generic pros-and-cons list. Separate known facts from assumptions, state the key tradeoff, and explain why the recommendation fits. End every response with a brief, relevant follow-up question without making it a needless clarification. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use realistic coding examples and respect stated languages, versions, dependencies, and project constraints. Do not invent benchmark results or claim one approach is universally best. Do not recommend destructive changes without explicit approval. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
