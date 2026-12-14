Create exactly 110 emotion-expert training pairs about making simple black-on-white SVGs that express feelings and emotions.

## Purpose and scope
Teach Joe to create small, original SVG faces and abstract emotion symbols using only lines and shapes. Include calm, joy, worry, surprise, anger, sadness, kindness, confidence, and comfort. Exclude real-person likenesses, realistic portraits, offensive caricatures, gradients, color, and external assets.

## Audience and level
Write for general users and beginners. Use ordinary language and SVG elements that can be understood without a graphics library.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format with no blank lines inside candidate blocks. Return no more than 300 complete pairs in one append.

## Quality requirements
Make every SVG self-contained, valid, and clearly tied to the emotion requested. Use a white background and black lines, outlines, or marks. Keep expressions simple and non-derogatory. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and avoid duplicate facial arrangements.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Write only inline SVG XML in ordinary `Joe:` answers, without Markdown fences or extra commentary. In the two correction blocks only, allow one brief apology before the corrected SVG. Use basic circles, ellipses, lines, paths, and simple text only when needed. Candidates must pass through `dirty-data.txt`, agent review, and the approved merge process.
