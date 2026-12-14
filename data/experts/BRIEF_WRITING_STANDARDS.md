# Training Brief Writing Standards

Use these standards for every file saved in an expert's `training_briefs/`
folder. A brief is an instruction for creating candidate data; it is not
candidate data itself.

## Required first line

Start every brief with one direct sentence that names the expert, quantity,
content type, and topic:

> Create exactly [number] [expert] training [pairs/examples] about [topic].

Add a short qualifier to this sentence when a defining requirement needs to be
immediately visible. For example:

> Create exactly 1,000 coding-expert question-and-answer pairs about creating
> accessible SVG illustrations, with a small inline SVG example in each answer.

Treat examples in this standards file as illustrations, not as standing
requirements for every brief.

## Include in every brief

After the first line, use concise headings to specify:

- **Purpose and scope:** What the expert should teach, and what is out of scope.
- **Audience and level:** Who the examples are for and their assumed knowledge.
- **Deliverable:** The exact count, what counts as one item or pair, and any
  required topics or coverage targets. Avoid vague requests such as "make a
  large set." Count complete examples or question-and-answer pairs, not
  physical text lines; multiline answers and code snippets make line counts
  unreliable.
- **Batch limits:** State that output is split into appends of at most 300
  pairs. A 950-pair request, for example, must use four appends, not one
  append. Count each turn in a multi-turn block as one pair.
- **Line limits:** Set a target of at most 5 question lines and 11 answer lines.
  Permit at most 15 lines for a genuinely long answer. Require shorter answers
  in multi-turn examples.
- **Blank lines:** Explicitly prohibit blank lines. Only newline separators
  belong between corpus lines; a blank line ends the response.
- **Well-formed markup:** Require all formatting and markup to be complete in
  `User:` questions and `train:` targets. Permit intentionally unclosed
  syntax only in explicitly marked `prev:` context when teaching a correction;
  require the `train:` response to close or correct it. No other candidate
  content may contain unclosed Markdown fences, delimiters, links, or tags.
- **Multi-turn coverage:** If about half of a dataset should be multi-turn,
  state that target and limit each multi-turn block to 4 pairs/turns.
- **Context-only examples:** When prior dialogue is useful, use standalone
  `prev:` and `train:` lines in one block. The `prev:` section provides context
  only: it is not trained and does not count toward the requested pair total.
  Count each `User:`/`Joe:` pair under `train:` normally. Keep the whole block
  free of blank lines. Use this format only when prior dialogue materially
  helps and fits the expert's scope; do not force correction or apology examples
  into unrelated briefs.
- **Output format:** Match the target expert's existing training data format
  (normally `User: ...` followed by `Joe: ...`). State whether items should be
  separated, and how code, SVG, or other structured content should be shown.
- **Quality requirements:** Require correct, relevant, self-contained,
  direct answers; meaningful variety; and no duplicates, filler, or
  unsupported claims.
- **Special constraints:** State any factual sources, safety limits, style
  requirements, or validation expected for the subject. Make constraints
  specific and checkable.

## Content and review rules

- Keep each brief focused on one expert and a coherent subject. Put it in
  `data/experts/<expert>/training_briefs/`.
- Before using a new or materially revised brief to create candidates, have an
  agent review the brief for expert fit, scope, counts, format, safety and
  factual constraints, and conflicts with these standards. Fix confirmed
  errors or ambiguities and recheck the brief before generating candidates.
- This brief review is separate from, and does not replace, the required agent
  review of cleaned candidate data.
- Ask for original, useful examples that fit that expert. Do not request
  repetitive paraphrases just to reach a count.
- For visual or structured outputs such as SVG, explicitly say what the
  example should demonstrate and how it must be represented in the text data.
  Require syntactically valid, self-contained examples when applicable.
- Do not have scripts invent training questions or answers. AI- or
  human-created candidates must enter `data/experts/<expert>/dirty-data.txt`,
  be cleaned and reviewed, and only then be eligible for the expert's
  `*_train.txt`. A brief never authorizes bypassing that pipeline.
- Do not put generated candidate pairs, review verdicts, or approved training
  data in the brief file.
- For any requested `prev:`/`train:` examples, make clear that only `train:`
  content is a target and counted deliverable; prior dialogue is conditioning
  context, not a candidate answer to reproduce.

## Suggested brief outline

```text
Create exactly [number] [expert] training [pairs/examples] about [topic].

## Purpose and scope
[Learning goal, included topics, and exclusions.]

## Audience and level
[Intended reader and assumptions.]

## Deliverable and format
[Count definition, corpus format, separators, and code/media representation.]

## Quality requirements
[Accuracy, relevance, variety, completeness, and duplication criteria.]

## Constraints
[Sources, safety, style, or other checkable requirements.]
```
