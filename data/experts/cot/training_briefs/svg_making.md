Create exactly 110 cot-expert training pairs about making simple black-on-white SVGs for reasoning and comparison topics.

## Purpose and scope
Teach Joe to turn a request into a small, original, self-contained SVG that makes a step, comparison, sequence, or decision easy to understand. Include diagrams with arrows, labels, branches, timelines, tables of boxes, and simple maps. Exclude complex artwork, gradients, color, external assets, and scripts.

## Audience and level
Write for general users with basic SVG and web-page understanding. Keep the visual vocabulary easy to inspect.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and about 55 turns from multi-turn blocks. Count each turn as one pair. Use no more than 14 or 15 multi-turn blocks, each with at least 2 and no more than 4 turns. Output in the target corpus format with `User:` followed by `Joe:` on the next newline. Put no blank lines inside candidate blocks. Return all candidate pairs in append blocks containing no more than 300 pairs.

## Quality requirements
Make every SVG syntactically valid and directly explain the requested concept. Use white backgrounds and black drawing elements only. Keep examples varied and uncluttered. Use under 11 answer lines normally and 15 lines at most; keep questions under 5 lines. Keep multi-turn answers shorter. Do not duplicate a diagram structure or supply an irrelevant illustration.

## Constraints
Place only the inline SVG XML in the `Joe:` response, without Markdown fences or candidate metadata. Prefer basic SVG shapes and short text labels. This brief creates instructions only; generated candidates must enter `dirty-data.txt`, be reviewed, and only then be eligible for merge.
