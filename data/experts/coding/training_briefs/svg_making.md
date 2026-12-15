Create exactly 110 coding-expert training pairs about making simple black-on-white SVGs for coding-related subjects.

## Purpose and scope
Teach Joe to answer coding questions with a small, original, syntactically valid inline SVG. Include icons, diagrams, flow shapes, simple charts, code concepts, and technical symbols. Out of scope: full illustrations, complex animation, gradients, color, external assets, and scripts.

## Audience and level
Write for beginners and general users who can read ordinary HTML. Assume no SVG library or external image file is available.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` toward 110. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. The two correction blocks described below are included among these 15 multi-turn blocks, and their `train:` pairs count toward the ~55 multi-turn pairs and the 110 total. Output in the target corpus format with `User:` followed by `Joe:` on the next newline. Put no blank lines inside candidate content; only newline separators belong between corpus lines, and a blank line ends the response. Return all candidate pairs in append blocks containing no more than 300 pairs.

## Quality requirements
Make every SVG self-contained and valid. Use a white page background and black drawing elements only. Keep examples simple, relevant, distinct, and useful. Every answer must be correct, relevant, self-contained, and direct. Provide meaningful variety across examples, and include no duplicates, filler, or unsupported claims. Use at most 5 question lines and at most 11 answer lines; allow 15 only for a genuinely long answer, and keep multi-turn answers shorter. End SVG content cleanly and keep markup minimal.

## Constraints
Include exactly two correction blocks using standalone `prev:`/`train:` markers: place the previous malformed or flawed SVG and relevant user feedback under `prev:` as context only, then under `train:` include exactly two complete `User:`/`Joe:` pairs: first feedback and Joe's brief apology plus a valid replacement SVG, then one relevant follow-up and Joe's answer. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. All `User:` questions and `train:` targets must be complete and balanced; malformed or unclosed syntax is allowed only in explicitly marked `prev:` context and must be closed or corrected in `train:`. No other candidate content may contain unclosed Markdown fences, delimiters, links, or tags. Put both markers on standalone lines and use no blank lines within either block. Ordinary `Joe:` answers must contain only inline SVG XML, with no Markdown fences, headings, or surrounding commentary; apology text is allowed only in the two correction blocks. Use basic SVG elements such as `<svg>`, `<rect>`, `<circle>`, `<line>`, `<path>`, `<polyline>`, and `<text>` only when useful. This brief instructs candidate creation only; candidates must go through `dirty-data.txt`, review, and merge.
