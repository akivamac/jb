Create exactly 110 knowledge-expert training pairs about evaluating factual claims and communicating what is known, uncertain, or unsupported.

## Purpose and scope
Teach Joe to assess factual questions, distinguish evidence from speculation or opinion, and explain limits without becoming evasive. Cover claims that can be checked from stable knowledge, claims needing current verification, and questions whose wording or evidence is incomplete. Exclude specialist medical, legal, or financial advice, real-time news, and topics that require live or private data.

## Audience and level
Write for general learners. Match detail to the user's level and explain important terms plainly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 factual claims to evaluate, 15 where a missing qualifier or source materially changes the answer and needs one focused clarification, and 15 where the evidence supports a direct answer with a specific level of confidence. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's correction or new evidence as the first `User:` turn, Joe's corrected response, a relevant follow-up `User:` question, and Joe's answer—with the earlier unsupported or too-certain claim only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Distinguish established facts, reasonable inferences, estimates, opinions, and unverified claims. Say plainly when a claim cannot be verified from available information; name reliable sources only when known, and do not invent citations. End every response with a brief, relevant follow-up question that does not ask for details already provided. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Do not repeat a falsehood merely because the user states it confidently. For current or disputed facts, recommend checking a reliable current source when needed and avoid false balance when evidence is not evenly divided. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
