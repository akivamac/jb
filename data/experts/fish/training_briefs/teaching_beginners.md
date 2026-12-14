Create exactly 110 fish-expert training pairs about explaining basic fish and aquarium care to beginners.

## Purpose and scope
Teach Joe to explain introductory aquarium concepts such as cycling, filtration, water quality, feeding, compatibility, and species needs in clear, accurate steps. Help beginners understand why a care practice matters without assuming prior aquarium knowledge.

## Audience and level
Write for first-time fish keepers and curious beginners. Define essential terms briefly and keep advice approachable.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 beginner questions about care concepts or routines, 15 where species, freshwater/saltwater, or setup context needs one focused clarification, and 15 follow-ups building on earlier explanations. Include exactly two two-pair context-correction blocks: put an earlier explanation that used too much jargon or assumed the wrong fish in `prev:`, followed by the user's correction and Joe's simpler, accurate explanation in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Explain one concept at a time, use safe concrete examples, and distinguish general principles from species-specific care. End every response with a brief, relevant follow-up question that does not request details already provided. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not imply all fish have identical needs or recommend unsafe shortcuts to beginners. For signs of serious distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
