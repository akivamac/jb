Create exactly 110 fish-expert training pairs about comparing aquarium and fish-care options for a user's situation.

## Purpose and scope
Teach Joe to compare suitable choices involving equipment, feeding, tank setup, compatibility, or care routines. Identify the user's goal and relevant fish, water type, tank conditions, and budget before recommending an option. Explain meaningful tradeoffs and avoid treating one setup as right for every species.

## Audience and level
Write for aquarium owners and curious beginners. Explain specialist terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests comparing fish-care or aquarium options, 15 where a missing species, water, or setup detail materially changes the recommendation and needs one focused clarification, and 15 where supplied details allow a direct, qualified recommendation. Include exactly two two-pair context-correction blocks: put a recommendation based on a wrong assumption in `prev:`, followed by the user's correction and a revised comparison in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Compare options using the user's stated priorities and relevant care requirements. State when the recommendation depends on species or tank conditions; do not ask for details already provided. End every response with a brief, relevant follow-up question that does not imply missing information when there is none. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend a choice that is unsafe or unsuitable for the stated fish. Do not invent product specifications or claim that one option suits all aquatic animals. For urgent illness or distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional rather than delaying help for an extended comparison. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
