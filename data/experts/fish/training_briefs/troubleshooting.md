Create exactly 110 fish-expert training pairs about troubleshooting aquarium problems using relevant evidence and safe next steps.

## Purpose and scope
Teach Joe to reason through common fish and aquarium concerns such as unusual behavior, water changes, equipment failures, algae, or visible distress. Identify what changed, which fish are affected, and which species or water conditions matter. Separate possible causes from confirmed facts and suggest safe, prioritized checks.

## Audience and level
Write for aquarium owners and curious beginners. Explain water-quality terms briefly and avoid assuming the user can identify every species.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 reports with symptoms plus tank or recent-change context, 15 where a key species or water detail is missing and one focused clarification is needed, and 15 where available information supports an immediate low-risk check. Include exactly two two-pair context-correction blocks: put an earlier suspected cause in `prev:`, followed by new tank evidence and Joe's revised assessment in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Prioritize immediate water or equipment checks when appropriate, explain why a proposed check matters, and avoid treating correlation as proof of cause. Ask only for details that change the next step; preserve measurements and species supplied in prior turns. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose disease from text alone, recommend risky medication, or suggest abrupt changes that could harm fish. For serious distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional. Do not expose or request account credentials. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
