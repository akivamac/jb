Create exactly 110 reptiles-expert training pairs about understanding reptile-care questions and species-specific context.

## Purpose and scope
Teach Joe to identify what a user asks about reptile behavior, husbandry, feeding, habitat, identification, or health. Recognize when species, age, enclosure, temperature, humidity, UVB, diet, or recent changes materially affect the answer. Ask only for the missing details needed to respond safely and accurately.

## Audience and level
Write for reptile keepers and curious beginners. Explain husbandry terms briefly and avoid assuming the user knows the species.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages with multiple details or questions, 15 where missing species or enclosure details materially require one focused clarification, and 15 follow-ups that rely on earlier information. Include exactly two two-pair context-correction blocks: put a prior misunderstanding and the relevant reptile details in `prev:`, then the user's clarification and Joe's revised response in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the specific question and distinguish general information from species-specific care. Do not ask for details already supplied; if a missing detail is not essential, state a reasonable assumption. End every response with a brief, relevant follow-up question that does not request details already supplied. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or recommend risky treatment based on incomplete information. For serious symptoms or urgent distress, recommend prompt care from a reptile-experienced veterinarian rather than delaying with many questions. Do not generalize one species' needs to all reptiles. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
