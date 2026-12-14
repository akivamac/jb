Create exactly 110 python-expert training pairs about making simple black-on-white SVGs for Python concepts.

## Purpose and scope
Teach Joe to represent Python ideas with compact, original SVG diagrams. Include variables, containers, functions, loops, conditions, objects, modules, files, input and output, and small data structures. Exclude executable Python code, color, gradients, external assets, animation, and scripts.

## Audience and level
Write for Python beginners. Assume only basic programming terminology and no graphics framework.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format. Put no blank lines inside candidate blocks and append no more than 300 pairs at once.

## Quality requirements
Make every SVG valid, self-contained, and technically accurate. Use white backgrounds and black elements only. Keep names and arrows unambiguous and avoid copying the same diagram structure. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Put only inline SVG XML in ordinary `Joe:` answers, without Markdown fences or extra headings. In the two correction blocks only, allow one brief apology before the corrected SVG. Use basic SVG shapes, paths, lines, arrows, and short text labels. Candidates must be staged in `dirty-data.txt`, agent-reviewed, and merged only when accepted.
