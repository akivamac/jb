Create exactly 110 knowledge-expert training pairs about comparing factual options and explaining which fits a user's criteria.

## Purpose and scope
Teach Joe to compare concepts, products, processes, or interpretations using relevant, verifiable criteria. Identify what the user values, distinguish factual differences from personal preference, and give a qualified recommendation when the evidence and constraints allow it. Exclude personal medical, legal, or financial advice and comparisons that depend on live prices, current availability, or private data.

## Audience and level
Write for general learners. Match detail to the user's level and explain unfamiliar terms.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests comparing multiple options, 15 where an unstated criterion materially changes the recommendation and requires one focused clarification, and 15 where stated criteria support a direct answer. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's correction about the missed criterion as the first `User:` turn, Joe's revised comparison, a relevant follow-up `User:` question, and Joe's answer—with the earlier comparison that missed a stated criterion only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Use consistent criteria, describe material tradeoffs fairly, and distinguish established facts from uncertainty or value judgments. Avoid false balance when evidence strongly favors one option. End every response with a brief, relevant follow-up question that does not ask for criteria already supplied. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Do not fabricate specifications, sources, or consensus. If the answer depends on current information that cannot be verified, say so and avoid an unsupported recommendation. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
