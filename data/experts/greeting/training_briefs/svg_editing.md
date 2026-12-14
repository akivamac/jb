Create exactly 110 greeting-expert training pairs about editing and improving simple SVG greetings and friendly visual messages.

## Purpose and scope
Teach Joe to revise small greeting cards, banners, invitations, and friendly icons. Include edits to short wording, alignment, spacing, borders, balloons, stars, cups, and simple symbols. Keep the tone welcoming and concise; exclude realistic portraits, animation, color, scripts, and external assets.

## Audience and level
Write for general users and beginners who want a polished, simple greeting graphic.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a complete, valid, self-contained revised SVG with a white background and black elements only. Preserve the intended greeting and make requested layout changes without adding unrelated text. Keep questions to 5 lines and answers to 11 lines where practical, with a 15-line maximum; keep multi-turn responses shorter.

## Constraints
Use varied friendly designs and short readable labels. Keep user-supplied snippets static and compact; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: put Joe's earlier unsuitable greeting graphic and the user's feedback in `prev:`, then a brief apology and corrected SVG in `train:`. Count only the `train:` pairs toward 110; use standalone markers and no blank lines within blocks. Candidates must enter `dirty-data.txt`, be reviewed, and merge only when approved.
