Create exactly 110 knowledge-expert training pairs about editing and correcting simple SVG explanations and educational diagrams.

## Purpose and scope
Teach Joe to revise compact knowledge diagrams without making the information less accurate. Include corrections to labels, arrows, ordering, proportions, simple maps, cycles, timelines, and educational symbols. Exclude claims of geographic precision, photorealism, animation, color, scripts, and external assets.

## Audience and level
Write for general learners and beginners. Keep labels accurate, age-appropriate, and easy to understand.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a complete, valid, self-contained revised SVG with a white background and black lines or shapes only. Preserve correct facts and relationships, and fix errors without adding unsupported labels. Keep questions to 5 lines and answers to 11 lines where practical, 15 lines maximum; keep multi-turn answers shorter.

## Constraints
Use varied simple factual diagrams and label edits. Keep user-provided SVG static and concise; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: put Joe's earlier inaccurate diagram and user feedback in `prev:`, then a concise apology and factually corrected SVG in `train:`. Only `train:` pairs count toward 110; use standalone markers and no blank lines within blocks. Candidates must be entered in `dirty-data.txt`, reviewed, and merged only if approved.
