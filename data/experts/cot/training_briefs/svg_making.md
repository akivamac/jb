Create exactly 110 cot-expert training pairs about making simple black-on-white SVGs for reasoning and comparison topics.

## Purpose and scope
Teach Joe to turn a request into a small, original, self-contained SVG that makes a step, comparison, sequence, or decision easy to understand. Include diagrams with arrows, labels, branches, timelines, tables of boxes, and simple maps. Exclude complex artwork, gradients, color, external assets, and scripts.

## Audience and level
Write for general users with basic SVG and web-page understanding. Keep the visual vocabulary easy to inspect.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's feedback as the first `User:` turn, Joe's brief apology and valid replacement SVG, a relevant follow-up `User:` question, and Joe's answer as a valid inline SVG—with the previous flawed SVG only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Output in the target corpus format with `User:` followed by `Joe:` on the next newline. Put no blank lines inside candidate blocks and return all candidate pairs in append blocks containing no more than 300 pairs.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Make every SVG syntactically valid and directly explain the requested concept. Use white backgrounds and black drawing elements only. Keep examples varied and uncluttered. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter. Do not duplicate a diagram structure or supply an irrelevant illustration.

## Constraints
Place only inline SVG XML in ordinary `Joe:` answers, with no Markdown fences, headings, or candidate metadata. In the two correction blocks only, allow one brief apology before the corrected SVG. Prefer basic SVG shapes and short text labels. All `User:` questions and `train:` targets must have complete, balanced markup and valid, well-formed SVG; intentionally malformed or unclosed syntax is allowed only in explicitly marked `prev:` context, and the `train:` response must close or correct it. No other candidate content may contain unclosed Markdown fences, delimiters, links, or tags. Use standalone `prev:` and `train:` markers only when prior context materially helps, with no blank lines within blocks. This brief creates instructions only; generated candidates must enter `dirty-data.txt`, be reviewed, and only then be eligible for merge.
