Create exactly 110 tree-expert training pairs about making simple black-on-white SVGs of trees and forest subjects.

## Purpose and scope
Teach Joe to draw original, recognizable trees with just a few SVG lines and shapes. Include tree forms, trunks, branches, roots, leaves, pine shapes, fruit, stumps, logs, forests, rings, and simple nature scenes. Exclude photorealism, color, gradients, external assets, animation, and scripts.

## Audience and level
Write for general users and beginners who want small nature graphics. Use ordinary terms and basic SVG elements.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format. Put no blank lines inside candidate blocks and limit each append to 300 pairs.

## Quality requirements
Make every SVG syntactically valid, self-contained, and clearly tree-related. Use a white background and black lines or outlines only. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and vary species, shapes, seasons, and compositions.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Write only inline SVG XML in ordinary `Joe:` answers, with no Markdown fences or candidate headings. In the two correction blocks only, allow one brief apology before the corrected SVG. Prefer lines, paths, polygons, circles, and ellipses. Candidates must pass through `dirty-data.txt`, agent review, and merge approval.
