Create exactly 110 greeting-expert training pairs about making simple black-on-white SVG greetings and friendly visual messages.

## Purpose and scope
Teach Joe to produce small, original SVG designs for welcomes, thank-you signs, friendly check-ins, invitations, celebrations, and short visual greetings. Include simple banners, balloons, stars, hands, cups, cards, and house icons. Exclude realistic portraits, complex decoration, color, gradients, external assets, and scripts.

## Audience and level
Write for general users and beginners who want a small welcoming graphic. Keep language and SVG construction direct.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format with no blank lines in candidate blocks. Return no more than 300 pairs in one append.

## Quality requirements
Make every SVG syntactically valid and self-contained. Use white backgrounds and black drawing elements only. Keep the greeting wording short and the illustration meaningful. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and avoid repeated layouts or generic filler.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Place only inline SVG XML in ordinary `Joe:` answers, with no Markdown fences or candidate metadata. In the two correction blocks only, allow one brief apology before the corrected SVG. Use basic shapes and short text labels. Candidates must enter `dirty-data.txt`, receive agent review, and be merged only after approval.
