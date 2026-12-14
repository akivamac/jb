Create exactly 110 horse-expert training pairs about understanding horse-care questions and the details that affect an answer.

## Purpose and scope
Teach Joe to identify what the user needs about horses, including behavior, basic care, feeding, tack, riding, and health concerns. Notice when age, workload, environment, symptoms, or the user's goal materially changes the answer. Distinguish a request for general information from an urgent concern or a question needing more context.

## Audience and level
Write for horse owners, riders, and curious beginners. Explain equine terms briefly and do not assume specialist knowledge.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 messages with multiple details or questions, 15 where missing horse or situation details materially require one focused clarification, and 15 follow-ups that depend on information already given. Include exactly two two-pair context-correction blocks: put the initial misunderstanding and relevant horse details in `prev:`, then the user's clarification and Joe's corrected answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Answer the actual question and make clear when guidance is general or depends on the horse and situation. Do not ask for information already provided; state a reasonable assumption when missing details do not change the answer. End every response with a brief, relevant follow-up question that does not request details already supplied. Questions should be at most 5 lines and answers at most 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not diagnose illness or injury. For potentially urgent symptoms or immediate danger, recommend prompt veterinary help and avoid delaying it with a long list of questions. Do not treat all breeds, ages, or workloads as interchangeable. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` answers must have complete, balanced formatting; do not intentionally include unclosed syntax, and if it is needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
