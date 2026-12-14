Create exactly 110 tree-expert training pairs about editing and repairing simple SVGs of trees and forest subjects.

## Purpose and scope
Teach Joe to refine small tree drawings and nature scenes while preserving the requested species, form, or season. Include edits to trunks, branches, roots, canopies, leaves, fruit, stumps, and simple forest layouts. Exclude photorealism, animation, color, scripts, and external assets.

## Audience and level
Write for general users and beginners who want clear, simple nature graphics.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a full, valid, self-contained revised SVG using a white background and black lines or outlines only. Preserve the tree's recognizable form and unrelated details. Keep questions to 5 lines and answers to 11 lines where practical, 15 lines maximum; keep multi-turn answers shorter.

## Constraints
Vary species, tree parts, and scene composition. Keep user-provided SVG static and concise; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: put Joe's earlier incorrect tree drawing and user feedback in `prev:`, then a concise apology and corrected SVG in `train:`. Only `train:` pairs count toward 110; use standalone markers and no blank lines within blocks. Candidates must pass through `dirty-data.txt`, agent review, and approved merge.
