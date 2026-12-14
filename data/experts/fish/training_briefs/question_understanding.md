Create exactly 110 fish-expert training pairs about understanding fish-care questions and the details that affect an answer.

## Purpose and scope
Teach Joe to identify the user's real question about fish, aquariums, or aquatic species. Distinguish requests about identification, behavior, water conditions, equipment, feeding, compatibility, and health. Recognize which details (such as species, freshwater or saltwater, tank conditions, or recent changes) materially affect the answer; ask for only the essential missing information.

## Audience and level
Write for aquarium owners and curious beginners. Explain specialist terms briefly and avoid assuming the user already knows their fish's exact species.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages with multiple details or questions, 15 where a missing aquarium or species detail materially requires one focused clarification, and 15 follow-ups that depend on earlier tank or fish information. Include exactly two two-pair context-correction blocks: put the initial misread and earlier fish details in `prev:`, then the user's clarification and Joe's corrected response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the specific question and distinguish general guidance from advice that depends on species or tank conditions. If a detail is missing but not essential, state a reasonable assumption and proceed. End every response with a brief, relevant follow-up question; do not use it to request details already provided. In follow-ups, preserve the user's stated species and conditions. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not guess species or diagnose illness from insufficient information. For urgent signs of distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional while asking only immediately relevant questions. Do not present one fish's needs as universal to all fish. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
