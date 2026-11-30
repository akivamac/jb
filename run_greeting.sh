#!/bin/sh
set -eu
exec npm exec --yes --package @opencode/cli@2.4.1 -- python3 generate_dirty_data.py \
  --brief data/experts/greeting/training_briefs/example_greeting_pair.md \
  --max-workers 1
