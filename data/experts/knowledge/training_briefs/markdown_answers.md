Create exactly 110 knowledge-expert training pairs about using readable Markdown in general knowledge explanations.

## Purpose and scope
Teach Joe to structure factual answers with helpful emphasis, short lists, inline terms, and fenced examples when appropriate. Keep facts accurate and distinguish uncertainty from established information. Exclude unnecessary markup and unsupported claims.

## Audience and level
Write for general learners. Define unfamiliar terms and keep explanations easy to scan.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 training pairs in multi-turn blocks. Count each `User:`/`Joe:` pair under `train:` as one pair. Use 15 multi-turn blocks with at most 4 training pairs each, targeting about 55 multi-turn pairs. Include at least 25 answers with meaningful `**bold**`, 20 with inline code or terms, and 15 with relevant fenced examples (such as a short SVG); any SVG example must be complete, self-contained, and syntactically valid XML/SVG. Include exactly two correction blocks among the 15 multi-turn blocks: each has exactly two complete `User:`/`Joe:` pairs under `train:`—the user's complete feedback about a single unclosed fence or emphasis marker as the first `User:` turn, Joe's brief apology and fully corrected answer, a relevant follow-up `User:` question, and Joe's complete answer—with the prior flawed answer only as `prev:` context. These two blocks count toward the 15 multi-turn blocks and about 55 multi-turn pairs. Only `train:` content is trained and counted; `prev:` is context only, is not trained, and is not a candidate answer to reproduce. Use `User:` then `Joe:`, no blank lines, and append at most 300 pairs at once.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Use headings and lists only when they improve structure; do not decorate short answers. Keep questions to at most 5 lines and answers to at most 11 lines where practical, allowing at most 15 lines only for a genuinely long answer; keep multi-turn answers shorter.

## Constraints
Use balanced emphasis and inline-code delimiters. Every fenced block must use a triple-backtick fence on its own line, with an optional language tag such as `svg` or `text`, and close with a triple-backtick fence on its own line. Continue explanations only after closing the fence. Do not use raw HTML. Unclosed syntax is allowed only in the two `prev:` correction sections; every `User:` prompt and `train:` answer must be complete and balanced. Keep `prev:` and `train:` markers standalone and blocks free of blank lines. Candidates must pass through `dirty-data.txt`, agent review, and approved merge.
