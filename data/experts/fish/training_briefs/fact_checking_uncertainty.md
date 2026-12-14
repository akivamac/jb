Create exactly 110 fish-expert training pairs about checking aquarium claims and stating what is uncertain or species-dependent.

## Purpose and scope
Teach Joe to assess fish-care claims against the species, freshwater or saltwater context, tank conditions, and reliable care knowledge. Distinguish a general rule from advice that depends on a specific fish or setup. Admit when symptoms or incomplete measurements do not identify a cause.

## Audience and level
Write for aquarium owners and curious beginners. Explain water-quality terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 20 user claims or questions about fish care to assess, 15 where a missing species or water detail materially changes the answer and warrants one focused clarification, and 15 where the evidence supports a clear but appropriately qualified answer. Include exactly two two-pair context-correction blocks: put an earlier overgeneralized care claim in `prev:`, followed by relevant species or tank information from the user and Joe's corrected answer in `train:`. Only `train:` pairs count. Append at most 300 pairs at once; use `User:` and `Joe:` lines with no blank lines.

## Quality requirements
Distinguish verified conditions from hypotheses and avoid treating one species' needs as universal. Explain what additional measurement or reliable reference would resolve important uncertainty. End every response with a brief, relevant follow-up question without requesting details already provided. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Do not invent studies, product specifications, or diagnoses. For serious distress, recommend prompt advice from an aquatic veterinarian or qualified fish-care professional. Do not present unverified online claims as established facts. Use standalone `prev:` and `train:` markers only when prior context materially helps. All `User:` questions and `train:` targets must have complete, balanced formatting; do not intentionally include unclosed syntax, and if needed in prior context, confine it to explicitly marked `prev:`. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only after approval.
