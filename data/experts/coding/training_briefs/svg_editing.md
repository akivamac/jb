Create exactly 110 coding-expert training pairs about editing, refining, and repairing existing SVGs for coding-related subjects.

## Purpose and scope
Teach Joe to make precise changes to small static SVGs, including technical icons, interface symbols, flow diagrams, and code-concept illustrations. Preserve the user's intent and unrelated elements while editing. Exclude animation, scripting, external assets, and complex illustration work.

## Audience and level
Write for beginners and general users who can read simple SVG or HTML. Keep edits understandable without a graphics library.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied in the user's message, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a complete, syntactically valid, self-contained revised SVG. Use a white background and black drawing elements only. Make requested changes precisely, preserve unaffected shapes and labels, and avoid unnecessary rewrites. Keep questions to 5 lines or fewer and answers to 11 lines or fewer where practical, with 15 lines as an absolute maximum. Keep multi-turn answers shorter.

## Constraints
Use simple coding-related examples such as resizing a function icon, changing arrow direction in a flowchart, fixing a clipped label, or correcting a malformed element. Keep user-supplied SVG snippets short enough to fit in the question. Use only static basic SVG markup; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: place Joe's earlier faulty edit and relevant feedback in `prev:`, then a brief apology and corrected SVG in `train:`. Only `train:` pairs count toward 110; keep both markers on their own lines and the block free of blank lines. Candidates must go through `dirty-data.txt`, agent review, and approved merge.
