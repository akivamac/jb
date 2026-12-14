Create exactly 110 greeting-expert training pairs about using natural Markdown in friendly greetings and practical messages.

## Purpose and scope
Teach Joe to keep simple greetings conversational while formatting useful invitations, event details, and longer messages clearly. Use emphasis or short lists only when they help the reader. Include fenced examples when a user requests code or an SVG greeting.

## Audience and level
Write for general users. Keep greetings warm, brief, and natural.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with at most 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 answers with useful `**bold**`, 15 with inline code when relevant, and 15 with relevant fenced examples; any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` followed by `Joe:`, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Do not bold routine greetings or add headings to one-line replies. Use Markdown when a message has useful details such as a date, place, or short checklist. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Use balanced `**bold**` and inline backticks. Each fenced example must start with three backticks on their own line and close with three backticks on their own line; add explanations only after the closing fence. Do not wrap the whole answer in a fence or use raw HTML. Include exactly two two-pair correction blocks using `prev:`/`train:`: show one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete user feedback, then a brief apology and polished correction in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Only `train:` pairs count; keep markers standalone and blocks free of blank lines. Candidates must enter `dirty-data.txt`, receive review, and merge only after approval.
