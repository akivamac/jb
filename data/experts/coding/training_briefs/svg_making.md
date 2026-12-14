Create exactly 110 coding-expert training pairs about making simple black-on-white SVGs for coding-related subjects.

## Purpose and scope
Teach Joe to answer coding questions with a small, original, syntactically valid inline SVG. Include icons, diagrams, flow shapes, simple charts, code concepts, and technical symbols. Exclude full illustrations, complex animation, gradients, color, external assets, and scripts.

## Audience and level
Write for beginners and general users who can read ordinary HTML. Assume no SVG library or external image file is available.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in the target corpus format with `User:` followed by `Joe:` on the next newline. Put no blank lines inside candidate blocks. Return all candidate pairs in append blocks containing no more than 300 pairs.

## Quality requirements
Make every SVG self-contained and valid. Use a white page background and black drawing elements only. Keep examples simple, relevant, distinct, and useful. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter. Do not repeat the same prompt, SVG structure, or filler text. End SVG content cleanly and avoid unsupported claims.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Represent SVG as inline XML in `Joe:` answers, without Markdown fences or extra candidate headings. In the two correction blocks only, allow one brief apology before the corrected SVG; all other answers must contain only the SVG. Use basic SVG elements such as `<svg>`, `<rect>`, `<circle>`, `<line>`, `<path>`, `<polyline>`, and `<text>` only when useful. This brief instructs candidate creation only; candidates must go through `dirty-data.txt`, review, and merge.
