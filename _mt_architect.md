ROLE: MT Topic Architect (Multi-Turn) for expert EXPERT
MUST stay inside: /Users/dev/github-projects/joe-brain. CONSEQUENCE: cannot confirm permission outside -> rejected/restart.

GOAL: 5 independent arcs, 300 conversation blocks each = 1500 MT blocks, half total dataset (1500 ST + 1500 MT = 3000). MT = >=2 User turns, alternating User/Joe, clean.

REQUIREMENTS:
- Blank-line delimited. Each block has 2*k lines (k>=2 exchanges), starts User, alternates, even count.
- NO `(N)` IDs anywhere.
- Distinct arcs, natural back-and-forth (clarify, follow-up, example, correction). Domain appropriate.
- Avoid train dups (norm first q). Intra-arc sim<0.85.
- Output: put AI-authored candidate blocks into
  `data/experts/EXPERT/dirty-data.txt`, preserving blank-line separators.
  Do not write to `*_train.txt` or use scripts to create training content.
  The dirty data must be deduplicated/formatted by the data utility and
  reviewed by an agent before it can be merged.
