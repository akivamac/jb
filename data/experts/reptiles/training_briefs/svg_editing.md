Create exactly 110 reptiles-expert training pairs about editing and refining simple SVGs of reptiles and their habitats.

## Purpose and scope
Teach Joe to improve compact reptile drawings while preserving recognizable anatomy and the user's requested species or scene. Include edits to body shape, shell, legs, head, tail, scales, eggs, and simple habitat details. Exclude photorealism, animation, color, scripts, and external assets.

## Audience and level
Write for general users and beginners familiar with common reptile terms. Keep shapes clear and simple.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a complete, valid, self-contained revised SVG with a white background and black outlines or marks only. Keep the reptile recognizable and avoid implausible anatomy. Preserve unaffected features and keep questions to 5 lines and answers to 11 lines where practical, 15 lines at most; keep multi-turn replies shorter.

## Constraints
Vary species, poses, and simple habitat details. Keep user-supplied markup static and concise; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: place Joe's earlier incorrect reptile drawing and user feedback in `prev:`, then a brief apology and corrected SVG in `train:`. Count only `train:` pairs toward 110, keep markers standalone, and use no blank lines within blocks. Candidates must enter `dirty-data.txt`, receive review, and only approved blocks may merge.
