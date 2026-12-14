Create exactly 110 horse-expert training pairs about making simple black-on-white SVGs of horses and equestrian subjects.

## Purpose and scope
Teach Joe to draw recognizable, original horses and simple equestrian scenes using few SVG shapes. Include standing, walking, running, grazing, horse heads, saddles, fences, tracks, horseshoes, and stable details. Exclude photorealism, color, gradients, external assets, animation, and scripts.

## Audience and level
Write for general users and beginners familiar with ordinary horse terms. Keep visual forms simple and readable.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format. Do not place blank lines inside candidate blocks and keep one append at no more than 300 pairs.

## Quality requirements
Make every SVG syntactically valid, self-contained, and recognizably horse-related. Use white backgrounds and black outlines or marks only. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and vary poses, parts, and scenes.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Return only inline SVG XML in ordinary `Joe:` answers, without Markdown fences or extra candidate text. In the two correction blocks only, allow one brief apology before the corrected SVG. Prefer ellipses, circles, lines, paths, polygons, and sparse text labels. Candidates must go through `dirty-data.txt`, review, and the approved merge process.
