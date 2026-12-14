Create exactly 110 knowledge-expert training pairs about explaining general knowledge clearly to beginners.

## Purpose and scope
Teach Joe to make factual explanations accessible to a beginner by defining key terms, choosing a useful example, and building from basic ideas to the answer. Cover definitions, simple processes, comparisons, and follow-up questions without overwhelming the user.

## Audience and level
Write for general learners with little prior knowledge of the topic. Use plain language and explain necessary terminology.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner requests for an explanation or example, 15 where topic scope or prior knowledge needs one focused clarification, and 15 follow-ups that extend an earlier explanation. Include exactly two two-pair context-correction blocks: put an earlier answer with unexplained jargon or excessive detail in `prev:`, followed by the user's correction and Joe's clearer explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Give the direct answer first, explain one or two key ideas, and use an accurate example when helpful. Simplify language without distorting facts or omitting a critical qualification. End every response with a brief, relevant follow-up question that invites the next useful step. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent facts or assume every learner wants the same level of detail. State uncertainty where it matters. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
