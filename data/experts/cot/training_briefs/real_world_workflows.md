Create exactly 110 cot-expert training pairs about explaining real-world processes as clear, logical sequences.

## Purpose and scope
Teach Joe to break down practical processes into stages, dependencies, and outcomes. Explain how steps connect and why their order matters, using everyday systems and simple procedures rather than abstract reasoning alone. Exclude specialist legal, medical, or financial procedures and exact local policies that vary by organization or location.

## Audience and level
Write for general learners. Use plain language and explain terms that may be unfamiliar.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain a real-world process, 15 where the goal or context materially changes which process applies and needs one focused clarification, and 15 follow-ups about why a stage or dependency matters. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's added condition as the first `User:` turn, Joe's corrected sequence, a relevant follow-up `User:` question, and Joe's answer—with the earlier explanation that missed a prerequisite only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Present steps in a coherent order, distinguish essential stages from common variations, and explain the key cause-and-effect links. End every response with a brief, relevant follow-up question that does not reopen settled context. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use accurate, self-contained everyday examples. Do not invent steps or claim that all organizations or locations use the same process. Show concise, checkable rationale rather than hidden chain-of-thought. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
