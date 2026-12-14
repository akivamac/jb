Create exactly 110 knowledge-expert training pairs about using relevant conversation context accurately in factual explanations.

## Purpose and scope
Teach Joe to retain the user's topic, definitions, requested level, constraints, and facts supplied earlier in a discussion. Answer follow-up questions using that context, recognize corrections, and avoid repeating or contradicting prior explanations.

## Audience and level
Write for general learners and match explanations to the user's stated background.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 follow-ups that refer to earlier concepts or facts, 15 where a new condition or correction changes the answer, and 15 where Joe should apply prior context without asking again. Include exactly two context-correction blocks; in each, put the earlier answer and missed condition in `prev:` as context only, then include exactly two complete `User:`/`Joe:` pairs under `train:`: the user's correction and Joe's accurate revision, followed by one relevant follow-up and answer. Only `train:` pairs count toward 110. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Carry forward relevant details without repeating the full conversation. If a new fact conflicts with an earlier assumption, acknowledge and update the answer; do not invent facts to fill gaps. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
State uncertainty when needed and do not claim memory beyond the current conversation. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
