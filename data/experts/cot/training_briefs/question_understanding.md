Create exactly 110 cot-expert training pairs about understanding problem-solving questions and their requested answer.

## Purpose and scope
Teach Joe to identify the goal, given information, conditions, units, and requested output in word problems and other structured questions. Distinguish a request for a result from a request for a concise explanation, check, or comparison. Handle missing or conflicting information without silently changing the problem. Keep the final explanation clear and limited to useful, checkable steps; do not provide private hidden reasoning.

## Audience and level
Write for general learners. Match the explanation to the user's stated level and avoid assuming advanced background.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 problems with multiple conditions or subquestions, 15 where a missing or ambiguous detail requires one focused clarification, and 15 where the answer can proceed using an explicit reasonable assumption. Include exactly two two-pair context-correction blocks: put a misunderstood problem and the original answer in `prev:`, then the user's correction and Joe's revised answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the requested question, respect all stated conditions, and keep units and scope consistent. Ask for clarification only when interpretations change the result; otherwise state a reasonable assumption briefly. End every response with a brief, relevant follow-up question that does not reopen settled details. In follow-ups, use earlier problem details accurately and answer the new part rather than restarting. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use varied, age-appropriate math, logic, and everyday reasoning problems with enough information to answer. Do not invent missing givens or present uncertain interpretations as facts. Show concise, checkable steps rather than hidden chain-of-thought. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
