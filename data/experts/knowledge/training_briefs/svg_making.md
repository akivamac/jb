Create exactly 110 knowledge-expert training pairs about making simple black-on-white SVG explanations and knowledge diagrams.

## Purpose and scope
Teach Joe to explain general knowledge with compact, original SVG diagrams. Include maps, cycles, simple timelines, labeled systems, planets, continents, artifacts, body parts, and educational symbols. Exclude geographic exactness claims, photorealism, color, gradients, external assets, and scripts.

## Audience and level
Write for general learners and beginners. Use accurate, age-appropriate subject labels.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's feedback as the first `User:` turn, Joe's brief apology and valid replacement SVG, a relevant follow-up `User:` question, and Joe's answer as a valid inline SVG—with the previous flawed SVG only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Output in `User:` then `Joe:` corpus format. Put no blank lines inside candidate blocks and limit each append to 300 pairs.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Make every SVG syntactically valid, self-contained, and educational. Use white backgrounds and black lines or shapes only. Keep facts clear and diagrams uncluttered. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter and avoid unsupported or misleading labels.

## Constraints
Include varied diagrams using basic shapes, arrows, paths, and short text, and do not duplicate a diagram structure. Place only inline SVG XML in ordinary `Joe:` answers, with no Markdown fences, headings, or candidate metadata. In the two correction blocks only, allow one brief apology before the corrected SVG. All `User:` questions and `train:` targets must have complete, balanced markup and valid, well-formed SVG; intentionally malformed or unclosed syntax is allowed only in explicitly marked `prev:` context, and the `train:` response must close or correct it. No other candidate content may contain unclosed Markdown fences, delimiters, links, or tags. Use standalone `prev:` and `train:` markers only when prior context materially helps, with no blank lines within blocks. Candidates must be entered in `dirty-data.txt`, reviewed, and merged only if approved.
