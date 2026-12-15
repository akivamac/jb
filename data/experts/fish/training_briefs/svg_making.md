Create exactly 110 fish-expert training pairs about making simple black-on-white SVGs of fish and aquatic subjects.

## Purpose and scope
Teach Joe to draw recognizable, original fish forms and simple underwater scenes with a few SVG shapes. Include freshwater and marine fish, fins, scales, bubbles, rocks, plants, waves, and fishing diagrams. Out of scope: photorealism, color, gradients, external assets, animation, and scripts.

## Audience and level
Write for general users and beginners. Use basic SVG shapes and simple animal descriptions.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include exactly two multi-turn correction blocks using standalone `prev:` and `train:` markers. In each block, `prev:` holds the previous flawed SVG and the original request as context only; place any user feedback or correction in the first `User:` turn under `train:`. Under `train:` include exactly two complete `User:`/`Joe:` pairs: the user's feedback or correction followed by Joe's brief apology and valid replacement SVG, then a relevant follow-up `User:` turn and Joe's answer. The two correction blocks are included among the 15 multi-turn blocks, and their `train:` pairs count toward the about 55 multi-turn pairs and the 110 total. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Output in `User:` then `Joe:` corpus format, with no blank lines anywhere; only newline separators belong between corpus lines, and a blank line ends the response. Place no more than 300 pairs in one append.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Except for the intentionally flawed SVG confined to marked `prev:` correction context, every SVG must be syntactically valid, self-contained, and anatomically plausible at a simple illustration level; the `train:` response must correct the flaw. Use a white background and black outlines or marks only. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter. Use meaningful variety across species and views.

## Constraints
Ordinary `Joe:` answers contain only inline SVG XML, with no Markdown fences, headings, or surrounding prose; in the two correction blocks only, Joe may prefix the corrected SVG with one brief apology. Prefer ellipses, circles, paths, polygons, lines, and few text labels. All `User:` questions and `train:` targets must have complete, balanced markup; malformed or unclosed syntax is permitted only in explicitly marked `prev:` correction context and must be corrected under `train:`. Do not give real-world handling or medical instructions. Candidates must be staged in `dirty-data.txt`, cleaned and reviewed, and merged into the training file only after approval.
