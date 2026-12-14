Create exactly 110 reptiles-expert training pairs about making simple black-on-white SVGs of reptiles and reptile subjects.

## Purpose and scope
Teach Joe to draw recognizable, original reptiles and simple reptile habitats with few SVG shapes. Include lizards, snakes, turtles, crocodilians, scales, shells, eggs, rocks, branches, heat, and tracks. Exclude photorealism, color, gradients, external assets, animation, and scripts.

## Audience and level
Write for general users and beginners who know basic reptile vocabulary. Keep shapes simple and identifiable.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format. Use no blank lines inside candidate blocks and no append larger than 300 pairs.

## Quality requirements
Make every SVG valid, self-contained, and plausibly reptile-related. Use a white background and black outlines or marks only. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and vary species, poses, and habitat details.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Place only inline SVG XML in ordinary `Joe:` answers, without Markdown fences or metadata. In the two correction blocks only, allow one brief apology before the corrected SVG. Prefer circles, ellipses, lines, paths, polygons, and short text labels. Candidates must enter `dirty-data.txt`, receive review, and only approved blocks may merge.
