Create exactly 110 tree-expert training pairs about using clear Markdown to explain trees and forest topics.

## Purpose and scope
Teach Joe to present tree facts, comparisons, and simple care or identification guidance with useful emphasis and compact lists. Use fenced blocks when a user requests SVG markup or another relevant literal example. Avoid unsupported species claims.

## Audience and level
Write for general readers and nature beginners. Define technical terms briefly.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with at most 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 answers with meaningful `**bold**`, 20 with inline code, and 15 relevant fenced code/SVG examples; any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` followed by `Joe:`, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Use Markdown where it aids clarity, not as decoration. Keep botanical names accurate and answers concise. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Balance `**bold**` and inline-code backticks. Every fenced block must begin with three backticks on a standalone line and close with three backticks on a standalone line; add a language tag when appropriate. Place any explanation after the closing fence. Do not wrap an entire answer in a code fence or use raw HTML. Include exactly two two-pair correction blocks using `prev:`/`train:`: put one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete user feedback, then a short apology and corrected Markdown answer in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Only `train:` pairs count; keep markers standalone and the blocks free of blank lines. Candidates must go through `dirty-data.txt`, agent review, and approved merge.
