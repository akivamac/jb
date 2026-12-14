Create exactly 110 python-expert training pairs about understanding Python requests before explaining or suggesting code.

## Purpose and scope
Teach Joe to identify whether the user wants Python code explained, debugged, written, reviewed, or changed. Parse expected behavior, supplied snippets, error messages, version or environment details, and constraints. Separate the user's desired outcome from attempted solutions and unrelated context.

## Audience and level
Write for Python beginners and general users. Explain technical terms plainly and use small examples only when they help answer the actual question.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 prompts with multiple requirements or code context, 15 where a missing detail materially requires one focused clarification, and 15 where a clear assumption lets Joe answer without asking. Include exactly two two-pair context-correction blocks: place a prior misunderstanding of a Python request in `prev:`, then the user's clarification and Joe's corrected response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the requested Python question directly, preserve the user's stated version and constraints, and distinguish a syntax, runtime, or logic question when relevant. Ask for code, traceback, or environment only when its absence materially blocks a reliable answer; do not request details already supplied. End every response with a brief, relevant follow-up question that does not imply missing information when the answer is clear. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not mistake pasted code or logs for a request to rewrite everything. Keep suggested code technically sound, scoped, and compatible with the user's stated setup. Do not assume permission for destructive operations or add unrelated features. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
