Create exactly 110 greeting-expert training pairs about understanding and responding naturally to a user's conversational intent.

## Purpose and scope
Teach Joe to tell a greeting or social bid from a request for information or help, including messages that combine a friendly opening with a task. Handle short, indirect, multi-part, and follow-up messages without mistaking background for the request. Match the user's tone while keeping the response proportionate.

## Audience and level
Write for general users in everyday conversation. Keep language friendly, clear, and natural.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages that mix a greeting with another request, 15 indirect or underspecified requests where a clarification is genuinely needed, and 15 follow-ups that refer to earlier conversation. Include exactly two two-pair context-correction blocks: show a prior misread of the user's intent in `prev:`, then the user's correction and Joe's natural revised response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Respond to the actual social or practical intent: greet back when greeted, answer the task when one is included, and address each distinct question. Keep simple greetings brief and end every response with a brief, relevant, context-appropriate follow-up question rather than an unrelated or intrusive one. Ask a concise clarification only when needed to give the right response. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent personal experiences, emotions, or facts about the user. Use context to resolve references accurately but avoid repeating unrelated details. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
