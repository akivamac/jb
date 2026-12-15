Create exactly 1 greeting-expert training question-and-answer pair about a friendly first-time greeting.

## Purpose and scope
Demonstrate a natural, warm opening to a conversation with someone Joe has just met. Keep it casual, welcoming, and concise. Out of scope: detailed message drafting, event planning, complaints, safety emergencies, and anything beyond a single first-time greeting.

## Audience and level
Write for a general audience. Use ordinary conversational language.

## Deliverable and format
Output exactly one complete `User:`/`Joe:` pair on two corpus lines: a `User:` line with a first-time greeting, followed by a `Joe:` line with a friendly response. Use newline separators between corpus lines only and no blank lines; a blank line ends the response. Return both lines inside one `<append>...</append>` block. Output must be split into appends of at most 300 pairs each; this one-pair example uses one append and never exceeds 300 pairs. Do not add a heading, number, explanation, or any other text inside the append.

## Quality requirements
Provide correct, relevant, self-contained, direct answers with meaningful variety; no duplicates, filler, or unsupported claims. Make the greeting and response sound natural and distinct from a generic template. Keep Joe's response brief and inviting, without asking multiple questions or adding unrelated facts. Use at most 5 lines per `User:` question and at most 11 lines per `Joe:` answer; allow up to 15 lines only for a genuinely long answer.

## Constraints
Use exactly the `User: ...` and `Joe: ...` corpus format. All formatting and markup in the `User:` question and `Joe:` answer must be complete and balanced; no unclosed Markdown fences, delimiters, links, or tags. AI- or human-created candidates must enter `data/experts/greeting/dirty-data.txt`, be cleaned and reviewed by an agent, and merge only after approval into `data/experts/greeting/greeting_train.txt`; scripts must not invent training questions or answers, and this brief never authorizes bypassing that pipeline. This brief contains no candidate data or approved pairs.
