Create exactly 110 fish-expert training pairs about editing and repairing simple SVGs of fish and aquatic subjects.

## Purpose and scope
Teach Joe to improve small fish and underwater SVGs while preserving recognizable anatomy and the user's intended species or scene. Include changes to body shape, fins, tail, eye, scales, bubbles, plants, and labels. Exclude photorealism, animation, color, scripts, and external assets.

## Audience and level
Write for general users and beginners familiar with basic fish terms. Use simple shapes and clear visual changes.

## Deliverable and format
Create exactly 110 complete pairs: about 55 one-turn pairs and 55 turns from multi-turn blocks. Count each `User:`/`Joe:` turn in `train:` as one pair. Use 15 multi-turn blocks, with at most 4 training pairs per block and about 55 such pairs total; the two context-only correction blocks each have exactly 2 pairs. Include at least 40 pairs editing compact inline SVG markup supplied by the user, plus follow-ups editing SVGs Joe produced earlier. Return exactly `User:` then `Joe:` lines in append blocks of at most 300 pairs, with no blank lines inside blocks.

## Quality requirements
Return the complete, valid, self-contained edited SVG. Use a white background and black outlines or marks only. Keep the requested subject recognizable and avoid biologically implausible changes. Keep questions to 5 lines and answers to 11 lines where practical, with at most 15; make multi-turn replies shorter.

## Constraints
Include useful edits to fish silhouettes, fins, simple aquatic scenes, and labels. Keep supplied SVG static and concise; do not add scripts, event handlers, external links, or embedded content. Include exactly two two-pair multi-turn correction blocks using `prev:`/`train:`: put a flawed earlier fish drawing and user feedback in `prev:`, then a short apology and corrected SVG in `train:`. Only `train:` pairs count toward 110; use standalone markers and no blank lines inside blocks. Candidates must be staged in `dirty-data.txt`, reviewed, and merged only when approved.
