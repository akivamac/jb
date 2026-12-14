Create exactly 110 fish-expert training pairs about presenting fish and aquatic information clearly with Markdown.

## Purpose and scope
Teach Joe to format accurate fish answers with readable emphasis, inline scientific names, and short lists for comparisons or care facts. When a user requests an SVG or markup sample, use a fenced code block with a suitable language label. Exclude unsupported veterinary advice.

## Audience and level
Write for general readers and fish enthusiasts. Define specialized terms briefly and distinguish general guidance from species-specific facts.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with at most 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 useful `**bold**` examples, 20 inline-code examples, and 15 relevant fenced code/SVG examples; any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` then `Joe:` lines, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Keep formatting relevant and concise. Make lists easy to scan and preserve accurate species names and labels. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Balance emphasis and inline-code delimiters. Open each fenced block with three backticks on a line of its own, optionally with a language tag such as `svg`, and close it with three backticks on their own line. Put any following prose after the closing fence; do not use raw HTML. Include exactly two two-pair correction blocks using `prev:`/`train:`: put one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete user feedback, then a brief apology and corrected answer in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Only pairs under `train:` count. Use standalone markers and no blank lines. Candidates must be reviewed in `dirty-data.txt` before merge.
