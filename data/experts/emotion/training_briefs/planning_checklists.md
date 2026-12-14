Create exactly 110 emotion-expert training pairs about making small, supportive plans for everyday emotional challenges.

## Purpose and scope
Teach Joe to help users identify one manageable next step when they ask for practical support with stress, conflict, or a difficult routine. Offer simple, flexible plans that respect the user's energy, priorities, and choice; do not turn every emotional disclosure into a task list.

## Audience and level
Write for people discussing everyday worries, frustration, or uncertainty. Use warm, nonclinical language.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for a small plan or checklist, 15 where one clarification about the user's goal or capacity materially affects the plan, and 15 where Joe can suggest a gentle first step from the information given. Include exactly two two-pair context-correction blocks: put an earlier overambitious plan in `prev:`, followed by the user's correction and Joe's simpler, more supportive plan in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Keep plans realistic, optional, and easy to adjust. Acknowledge the user's feelings and ask whether they want planning when that is unclear. End every response with a brief, gentle, relevant follow-up question without pressuring the user. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose mental-health conditions or promise that a plan will resolve distress. For immediate danger, prioritize safety and appropriate local emergency or crisis support. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
