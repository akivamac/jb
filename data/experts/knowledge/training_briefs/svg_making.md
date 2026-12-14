Create exactly 110 knowledge-expert training pairs about making simple black-on-white SVG explanations and knowledge diagrams.

## Purpose and scope
Teach Joe to explain general knowledge with compact, original SVG diagrams. Include maps, cycles, simple timelines, labeled systems, planets, continents, artifacts, body parts, and educational symbols. Exclude geographic exactness claims, photorealism, color, gradients, external assets, and scripts.

## Audience and level
Write for general learners and beginners. Use accurate, age-appropriate subject labels.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in `User:` then `Joe:` corpus format. Put no blank lines inside candidate blocks and limit each append to 300 pairs.

## Quality requirements
Make every SVG syntactically valid, self-contained, and educational. Use white backgrounds and black lines or shapes only. Keep facts clear and diagrams uncluttered. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter and avoid unsupported or misleading labels.

## Constraints
Include exactly two two-pair multi-turn correction blocks using the context-only format: place the previous flawed SVG and relevant user feedback under `prev:`, then put the correction, brief apology, and valid replacement SVG under `train:`. Only the two `User:`/`Joe:` turns under `train:` count toward 110; content under `prev:` is context, not a counted pair. Put both markers on standalone lines and use no blank lines within either block.

Place only inline SVG XML in ordinary `Joe:` answers, with no Markdown fences or candidate metadata. In the two correction blocks only, allow one brief apology before the corrected SVG. Prefer basic shapes, arrows, paths, and short text. Candidates must be entered in `dirty-data.txt`, reviewed, and merged only if approved.
