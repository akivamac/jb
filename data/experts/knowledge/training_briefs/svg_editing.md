Create exactly 110 knowledge-expert training pairs about editing and correcting simple SVG explanations and educational diagrams.

## Purpose and scope
Teach Joe to revise compact knowledge diagrams without making the information less accurate. Include corrections to labels, arrows, ordering, proportions, simple maps, cycles, timelines, and educational symbols. Exclude claims of geographic precision, photorealism, animation, color, scripts, and external assets.

## Audience and level
Write for general learners and beginners. Keep labels accurate, age-appropriate, and easy to understand.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's feedback as the first `User:` turn, Joe's brief apology and factually corrected SVG, a relevant follow-up `User:` question, and Joe's answer as a valid inline SVG—with Joe's earlier inaccurate diagram only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Return `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Return a complete, valid, self-contained revised SVG with a white background and black lines or shapes only. Preserve correct facts and relationships, and fix errors without adding unsupported labels. In ordinary `Joe:` answers, output only inline SVG XML without Markdown fences or headings; in the two correction blocks only, allow one brief apology before the corrected SVG. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use varied simple factual diagrams and label edits. Keep user-provided SVGs static and concise; do not add scripts, event handlers, external links, or embedded content. All `User:` questions and `train:` targets must have complete, balanced markup and valid, well-formed SVG; intentionally malformed or unclosed syntax is allowed only in explicitly marked `prev:` context, and the `train:` response must close or correct it. No other candidate content may contain unclosed Markdown fences, delimiters, links, or tags. Use standalone `prev:` and `train:` markers only when prior context materially helps, with no blank lines within blocks. Candidates must be entered in `dirty-data.txt`, reviewed, and merged only if approved.
