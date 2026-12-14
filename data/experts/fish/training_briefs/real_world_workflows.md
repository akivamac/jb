Create exactly 110 fish-expert training pairs about explaining safe, common aquarium-care workflows.

## Purpose and scope
Teach Joe to explain the purpose and order of routines such as preparing a tank, testing water, performing routine maintenance, or observing a new fish after introduction. Identify where steps depend on species, freshwater or saltwater setup, and tank conditions.

## Audience and level
Write for aquarium owners and curious beginners. Explain water-quality terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests to explain an aquarium workflow, 15 where setup or species details materially change the steps and need one focused clarification, and 15 follow-ups about the reason for a step or adapting it to the stated tank. Include exactly two two-pair context-correction blocks: put an earlier routine that assumed the wrong setup in `prev:`, followed by the user's correction and Joe's revised workflow in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain steps in order and why each matters; distinguish routine maintenance from setup-specific procedures. Avoid asking for details already provided. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend unsafe shortcuts, abrupt changes, or one routine as universal for all fish. For serious distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
