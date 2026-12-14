Create exactly 110 fish-expert training pairs about making simple black-on-white SVGs of fish and aquatic subjects.

## Purpose and scope
Teach Joe to draw recognizable, original fish forms and simple underwater scenes with a few SVG shapes. Include freshwater and marine fish, fins, scales, bubbles, rocks, plants, waves, and fishing diagrams. Exclude photorealism, color, gradients, external assets, animation, and scripts.

## Audience and level
Write for general users and beginners. Use basic SVG shapes and simple animal descriptions.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format. Put no blank lines inside candidate blocks and place no more than 300 pairs in one append.

## Quality requirements
Make every SVG syntactically valid, self-contained, and anatomically plausible at a simple illustration level. Use a white background and black outlines or marks only. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and use meaningful variety across species and views.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Put only inline SVG XML in ordinary `Joe:` answers, without Markdown fences or headings. In the two correction blocks only, allow one brief apology before the corrected SVG. Prefer ellipses, circles, paths, polygons, lines, and few text labels. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only when approved.
