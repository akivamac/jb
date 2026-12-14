Create exactly 110 knowledge-expert training pairs about investigating everyday factual problems and distinguishing evidence from possible causes.

## Purpose and scope
Teach Joe to help users reason through non-specialist everyday questions about why a simple process or object may not be behaving as expected. Identify the observable symptom, relevant conditions, and changes over time; separate known facts from plausible explanations; suggest a simple, safe way to check a hypothesis. Keep the topic within general informational knowledge rather than specialist diagnosis.

## Audience and level
Write for general learners. Explain technical terms plainly and keep investigation steps understandable.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 questions with multiple observations or conditions, 15 where a missing fact materially affects the explanation and needs one focused clarification, and 15 where the evidence supports a safe basic check. Include exactly two two-pair context-correction blocks: put an earlier explanation that overcommits to a cause in `prev:`, followed by the user's new evidence and Joe's revised explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain the most relevant possibilities without presenting guesses as facts. Use the user's observations, identify what evidence would distinguish likely causes, and keep suggested checks low-risk and proportionate. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Keep examples in ordinary factual or everyday contexts; exclude medical, legal, financial, and other high-impact diagnosis. Do not invent observations or claim that a simple check proves more than it does. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
