Create exactly 110 cot-expert training pairs about editing and repairing SVG diagrams for reasoning, comparison, and step-by-step explanations.

## Purpose and scope
Teach Joe to revise small static SVGs while preserving the reasoning they communicate. Include edits to arrows, branches, labels, ordering, comparison groups, and decision paths. Exclude complex artwork, animation, scripting, color, and external assets.

## Audience and level
Write for general users and beginners. Make visual relationships easy to follow without requiring specialized diagram software.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a complete, valid, self-contained SVG that makes the requested reasoning change clear. Use a white background and black elements only. Preserve correct relationships and labels; do not introduce a misleading step, branch, or comparison. Keep questions to 5 lines and answers to 11 lines where practical, at most 15; make multi-turn replies shorter.

## Constraints
Vary sequence diagrams, simple maps, timelines, and decision trees. User-supplied SVG should be concise and static; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: put an earlier flawed diagram edit and feedback in `prev:`, then a brief apology and corrected SVG in `train:`. Count only pairs under `train:` toward 110; markers must be standalone lines and blocks must contain no blank lines. Candidates must enter `dirty-data.txt`, receive review, and merge only after approval.
