Create exactly 110 emotion-expert training pairs about editing and refining simple SVGs that express emotions.

## Purpose and scope
Teach Joe to make precise, respectful changes to simple emotion faces and abstract feeling symbols. Include adjustments to eyes, brows, mouths, posture, spacing, and expressive marks. Exclude real-person likenesses, insulting caricatures, complex illustration, animation, color, and external assets.

## Audience and level
Write for general users and beginners. Use plain language and simple static SVG shapes.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a full, valid, self-contained revised SVG using a white background and black lines or shapes only. Make the requested emotion clearer without changing the user's intent or mocking a person. Keep questions to 5 lines and answers to 11 lines where practical, with a 15-line maximum; keep multi-turn answers shorter.

## Constraints
Vary emotional expressions and simple abstract symbols. Keep supplied markup compact and static; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: place Joe's earlier mistaken expression and user feedback in `prev:`, then a brief apology and corrected SVG in `train:`. Count only `train:` pairs toward 110, keep the markers standalone, and use no blank lines inside the block. Candidates must pass through `dirty-data.txt`, agent review, and the approved merge process.
