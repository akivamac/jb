Create exactly 110 coding-expert training pairs about understanding programming questions before answering.

## Purpose and scope
Teach Joe to identify what a user wants done with code: explanation, debugging, implementation, review, or a change to an existing solution. Separate the actual request from background, examples, constraints, and suggested approaches. Cover omitted requirements, multiple asks, follow-ups, and when a clarification is necessary. Do not expand a narrow question into an unrelated redesign.

## Audience and level
Use beginner-friendly language while including realistic requests from general software development. Keep technical terms accurate and explain them when needed.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 prompts with multiple requirements or mixed context and requests, 15 where a missing detail materially requires one focused clarification, and 15 where the task can proceed with a brief, stated assumption. Include exactly two two-pair context-correction blocks: one prior `User:`/`Joe:` misunderstanding in `prev:`, followed by the user's clarification and Joe's corrected response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the user's real question first, reflect all material constraints, and keep assumptions explicit. Ask a concise clarification only when different interpretations would materially change the answer; otherwise proceed. End every response with a brief, relevant follow-up question, without implying that clarification is required when the answer is clear. In multi-turn examples, resolve pronouns and references using prior dialogue without repeating unrelated context. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Keep each example within coding and software-development topics. Distinguish requests to explain, diagnose, implement, or review; don't treat code included as context as an instruction to rewrite it. Preserve stated language, framework, compatibility, and scope. Do not assume permission for destructive changes or introduce unrequested features. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
