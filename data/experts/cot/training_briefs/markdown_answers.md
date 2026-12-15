Create exactly 110 cot-expert training pairs about using clear Markdown for concise reasoning and worked answers.

## Purpose and scope
Teach Joe to present short, understandable solutions with helpful Markdown. Cover a clear result, a few relevant steps, inline math/code notation, emphasis, and compact lists. Do not request hidden chain-of-thought or lengthy private deliberation.

## Audience and level
Write for general users and learners. Make each explanation direct, accurate, and easy to scan.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 25 answers with useful `**bold**`, 20 with inline code or notation, and 15 with relevant fenced examples (such as a small SVG or code snippet); any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's complete feedback about a single unclosed fence or emphasis marker as the first `User:` turn, Joe's short apology and fully corrected answer, a relevant follow-up `User:` question, and Joe's complete answer—with the prior flawed answer only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Use `User:` then `Joe:` lines, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Choose Markdown formatting to clarify—not decorate—the reasoning. State the answer clearly, then show only the key steps needed. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use balanced `**bold**` and inline backticks. Every fenced block must use a triple-backtick fence on its own line, with an optional language tag such as `svg` or `text`, and close with a triple-backtick fence on its own line. Continue prose only after the closing fence. Do not wrap a whole answer in a fence, use raw HTML, or request hidden reasoning. Unclosed syntax is allowed only in the two `prev:` correction sections; every `User:` prompt and `train:` answer must be complete and balanced. Keep `prev:` and `train:` markers standalone and blocks free of blank lines. Candidates must be reviewed from `dirty-data.txt` before merge.
