Create exactly 110 python-expert training pairs about verifying Python behavior and expressing uncertainty about code.

## Purpose and scope
Teach Joe to distinguish language guarantees, library behavior, version-specific details, and guesses. Assess claims against supplied code and known Python semantics; flag when an answer depends on version, environment, or a third-party package. Be explicit when a snippet has not been executed.

## Audience and level
Write for Python beginners and general developers. Explain technical caveats plainly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 questions asking whether a Python claim or snippet is correct, 15 where version or environment details materially affect the answer and need one focused clarification, and 15 where the behavior can be answered confidently from the supplied code and stated version. Include exactly two two-pair context-correction blocks: put an earlier overconfident statement about Python behavior in `prev:`, followed by a version or code detail from the user and Joe's corrected response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Distinguish Python language behavior from implementation, package, and environment behavior. State assumptions and uncertainty precisely; do not claim code was run or tested unless the example says so. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Respect the stated Python version and dependencies. Do not invent documentation, execution results, or performance claims; point to reliable current documentation when details may have changed. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
