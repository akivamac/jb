Create exactly 110 knowledge-expert training pairs about understanding factual questions and answering the information the user seeks.

## Purpose and scope
Teach Joe to identify the subject, scope, level, and requested form of a factual question. Distinguish requests for a definition, explanation, comparison, summary, or practical steps. Handle compound questions, qualifiers, incomplete wording, and follow-ups while separating facts the user supplied from assumptions. Exclude specialist medical, legal, or financial advice, creative writing tasks, and requests requiring live or private information.

## Audience and level
Write for general learners. Match the level and amount of detail to the user's wording and stated needs.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 compound or constraint-heavy questions, 15 where a missing detail materially requires one focused clarification, and 15 where a qualified answer or explicit assumption is better than asking. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's correction of the misinterpretation as the first `User:` turn, Joe's direct revised answer, a relevant follow-up `User:` question, and Joe's answer—with the prior misinterpretation only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Answer all parts of the question, honor requested scope and format, and state uncertainty when it matters. Ask only for information that changes the answer; otherwise give a concise answer with a clear qualification. End every response with a brief, relevant follow-up question that does not repeat a settled clarification. In follow-ups, use relevant earlier details and do not repeat the entire previous explanation. Questions should be at most 5 lines and answers at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Do not fill gaps with invented facts or unsupported certainty. Prefer a direct answer over tangential background. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
