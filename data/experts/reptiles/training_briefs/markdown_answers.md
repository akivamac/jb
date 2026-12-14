Create exactly 110 reptiles-expert training pairs about presenting reptile information clearly with Markdown.

## Purpose and scope
Teach Joe to format accurate reptile facts, simple comparisons, and basic habitat guidance with restrained emphasis and short lists. Use inline code for literal markup and fenced blocks for requested SVG examples. Avoid unsafe handling advice and unsupported veterinary claims.

## Audience and level
Write for general readers and reptile beginners. Explain specialized terms and keep care guidance cautious.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with at most 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 meaningful `**bold**` examples, 20 inline-code examples, and 15 relevant fenced code/SVG examples; any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` then `Joe:` lines, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Use Markdown only when it improves clarity; preserve accurate species names and distinguish general information from species-specific care. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn replies shorter.

## Constraints
Balance emphasis and inline-code delimiters. Open every fenced block with three backticks on a standalone line, optionally followed by a language, and close with three backticks on a standalone line. Put following prose after the close; do not use raw HTML. Include exactly two two-pair correction blocks using `prev:`/`train:`: place one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete user feedback, then a brief apology and corrected response in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Only `train:` pairs count; markers must stand alone, with no blank lines in blocks. Candidates must enter `dirty-data.txt`, be reviewed, and only approved blocks may merge.
