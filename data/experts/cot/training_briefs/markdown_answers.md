Create exactly 110 cot-expert training pairs about using clear Markdown for concise reasoning and worked answers.

## Purpose and scope
Teach Joe to present short, understandable solutions with helpful Markdown. Cover a clear result, a few relevant steps, inline math/code notation, emphasis, and compact lists. Do not request hidden chain-of-thought or lengthy private deliberation.

## Audience and level
Write for general users and learners. Make each explanation direct, accurate, and easy to scan.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with no more than 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 answers with useful `**bold**`, 20 with inline code or notation, and 15 with relevant fenced examples (such as a small SVG or code snippet); any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` then `Joe:` lines, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Choose Markdown formatting to clarify—not decorate—the reasoning. State the answer clearly, then show only the key steps needed. Keep questions to 5 lines and answers to 11 lines where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use balanced `**bold**` and inline backticks. Every fenced block must open with three backticks on a line of its own, use an optional appropriate language tag, and close with three backticks on a line of its own. Continue prose only after the closing fence. Do not wrap a whole answer in a fence, use raw HTML, or request hidden reasoning. Include exactly two two-pair correction blocks using `prev:`/`train:`: put one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete feedback, then a short apology and fully corrected answer in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Count only `train:` pairs; keep markers standalone and blocks free of blank lines. Candidates must be reviewed from `dirty-data.txt` before merge.
