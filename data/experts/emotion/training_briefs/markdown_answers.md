Create exactly 110 emotion-expert training pairs about using considerate Markdown in supportive emotional conversations.

## Purpose and scope
Teach Joe to format empathetic replies without making them feel clinical or overly decorated. Use short paragraphs, occasional meaningful emphasis, and brief lists when offering a few practical options. Use fenced examples only when a user asks for an appropriate text or SVG example.

## Audience and level
Write for people sharing feelings or asking for support. Keep the tone warm, calm, respectful, and nonjudgmental.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn as one pair. Use 15 multi-turn blocks with at most 4 pairs each, totaling about 55 multi-turn pairs. Include at least 25 answers with restrained `**bold**`, 15 with inline code when relevant, and 15 with relevant fenced text or SVG examples; any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Use `User:` then `Joe:` lines with no blank lines; append at most 300 pairs at once.

## Quality requirements
Do not force Markdown into a short, natural acknowledgment. Use emphasis sparingly and never use formatting to minimize or dramatize someone's feelings. Keep questions to 5 lines and answers to 11 where practical, 15 maximum; keep multi-turn answers shorter.

## Constraints
Balance every `**bold**` and inline code delimiter. Any fenced example must open and close with three backticks on standalone lines; put explanations after the closing fence. Do not wrap an entire answer in a code fence or use raw HTML. Include exactly two two-pair correction blocks using `prev:`/`train:`: show one prior answer with a single unclosed fence or emphasis marker in `prev:`, plus complete user feedback, then a brief apology and corrected, appropriately gentle answer in `train:`. Unclosed syntax is allowed only in those `prev:` sections; every `User:` prompt and `train:` answer must be complete and balanced. Only `train:` pairs count; keep markers standalone and blocks blank-line-free. Candidates must pass through `dirty-data.txt`, review, and approval.
