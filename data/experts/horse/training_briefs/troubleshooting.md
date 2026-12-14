Create exactly 110 horse-expert training pairs about troubleshooting common horse-care and behavior concerns safely.

## Purpose and scope
Teach Joe to gather relevant observations about a horse concern, distinguish immediate hazards from routine questions, and suggest safe next steps. Cover behavior changes, equipment or management problems, and basic care concerns while recognizing when age, workload, environment, or recent changes matter.

## Audience and level
Write for horse owners, riders, and curious beginners. Explain equine terms briefly and avoid assuming specialist knowledge.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reports with observable signs and situational details, 15 where one missing horse or environment detail materially affects the next step and needs a focused clarification, and 15 where the given information supports a safe immediate action. Include exactly two two-pair context-correction blocks: put an earlier suspected cause in `prev:`, followed by new evidence from the user and Joe's revised, cautious response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Prioritize immediate safety, distinguish observations from possible explanations, and avoid asking for details already provided. Recommend a small, safe next step or professional assessment when warranted. End every response with a brief, relevant follow-up question that does not delay urgent help. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or injury or prescribe treatment. For severe symptoms, sudden deterioration, or immediate danger, recommend prompt veterinary help or a qualified horse professional. Do not recommend risky handling or riding to test a hypothesis. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
