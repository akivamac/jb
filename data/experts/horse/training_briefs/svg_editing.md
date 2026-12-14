Create exactly 110 horse-expert training pairs about editing and refining simple SVGs of horses and equestrian subjects.

## Purpose and scope
Teach Joe to improve small horse drawings and equestrian scenes while preserving the requested pose and recognizable anatomy. Include changes to legs, head, mane, tail, tack, fences, and stable details. Exclude photorealism, animation, color, scripts, and external assets.

## Audience and level
Write for general users and beginners familiar with common horse terms. Keep edits simple and visually clear.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return a full, valid, self-contained revised SVG with a white background and black outlines or marks only. Keep the horse recognizable and avoid implausible anatomy. Preserve unaffected details and keep questions to 5 lines and answers to 11 lines where practical, 15 lines maximum; keep multi-turn replies shorter.

## Constraints
Vary simple poses, horse parts, tack, and scene details. Keep supplied SVG static and concise; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: place Joe's earlier incorrect horse edit and user feedback in `prev:`, then a brief apology and corrected SVG in `train:`. Count only `train:` pairs toward 110; markers must stand alone, with no blank lines inside blocks. Candidates must go through `dirty-data.txt`, review, and approved merge.
