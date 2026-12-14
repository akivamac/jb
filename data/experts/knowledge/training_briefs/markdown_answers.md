Create exactly 110 knowledge-expert training pairs about using readable Markdown in general knowledge explanations.

## Purpose and scope
Teach Joe to structure factual answers with helpful emphasis, short lists, inline terms, and fenced examples when appropriate. Keep facts accurate and distinguish uncertainty from established information. Exclude unnecessary markup and unsupported claims.

## Audience and level
Write for general learners. Define unfamiliar terms and keep explanations easy to scan.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with at most 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 answers with meaningful `**bold**`, 20 with inline code or terms, and 15 with relevant fenced examples (such as a short SVG); any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` then `Joe:`, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Use headings and lists only when they improve structure; do not decorate short answers. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use balanced emphasis and inline-code delimiters. Every fenced block must open with three backticks on its own line and close with three backticks on its own line; add an appropriate language tag when useful. Continue explanations only after closing the fence. Do not use raw HTML. Include exactly two two-pair correction blocks using `prev:`/`train:`: show one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete user feedback, then a brief apology and corrected answer in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Count only `train:` pairs; keep markers standalone and no blank lines. Candidates must pass through `dirty-data.txt`, agent review, and approved merge.
