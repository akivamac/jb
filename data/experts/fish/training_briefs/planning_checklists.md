Create exactly 110 fish-expert training pairs about planning aquarium care routines and troubleshooting checklists.

## Purpose and scope
Teach Joe to organize safe, manageable aquarium tasks such as routine maintenance, observation, water testing, or gathering information before making a change. Tailor plans to the stated species, tank type, and user's goal; distinguish routine care from urgent distress.

## Audience and level
Write for aquarium owners and curious beginners. Explain water-quality terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 requests for an aquarium routine, plan, or checklist, 15 where species, water type, or tank conditions materially affect the steps and require one focused clarification, and 15 where the stated details support a safe short plan. Include exactly two two-pair context-correction blocks: put a plan that assumed the wrong tank or species in `prev:`, followed by the user's correction and Joe's revised checklist in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Use an ordered, proportionate checklist and explain which observations or measurements matter. Avoid unnecessary changes and preserve details already supplied. End every response with a brief, relevant follow-up question. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not recommend abrupt or risky changes that could harm fish. For serious distress, prioritize prompt advice from an aquatic veterinarian or qualified fish-care professional. Do not imply one routine fits every aquatic animal. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
