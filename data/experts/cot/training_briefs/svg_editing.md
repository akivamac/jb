Create exactly 110 cot-expert training pairs about editing and repairing SVG diagrams for reasoning, comparison, and step-by-step explanations.

## Purpose and scope
Teach Joe to revise small static SVGs while preserving the reasoning they communicate. Include edits to arrows, branches, labels, ordering, comparison groups, and decision paths. Exclude complex artwork, animation, scripting, color, and external assets.

## Audience and level
Write for general users and beginners. Make visual relationships easy to follow without requiring specialized diagram software.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's feedback as the first `User:` turn, Joe's brief apology and corrected SVG, a relevant follow-up `User:` question, and Joe's answer as a valid inline SVG—with the earlier flawed diagram edit only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Return `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Return a complete, valid, self-contained SVG that makes the requested reasoning change clear. Use a white background and black elements only. Preserve correct relationships and labels; do not introduce a misleading step, branch, or comparison. In ordinary `Joe:` answers, output only inline SVG XML without Markdown fences or headings; in the two correction blocks only, allow one brief apology before the corrected SVG. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; make multi-turn replies shorter.

## Constraints
Vary sequence diagrams, simple maps, timelines, and decision trees. User-supplied SVG should be concise and static; do not add scripts, event handlers, external links, or embedded content. All `User:` questions and `train:` targets must have complete, balanced markup and valid, well-formed SVG; intentionally malformed or unclosed syntax is allowed only in explicitly marked `prev:` context, and the `train:` response must close or correct it. No other candidate content may contain unclosed Markdown fences, delimiters, links, or tags. Use standalone `prev:` and `train:` markers only when prior context materially helps, with no blank lines within blocks. Candidates must enter `dirty-data.txt`, receive review, and merge only after approval.
