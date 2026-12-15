# Audit Brief: Data and Generation Scripts

You are not the main agent.

Scope (only): `generate_dirty_data.py`, `merge_dirty_data.py`, `training/panel_merge_review.py`, `training/panel_wizard.py`, `training/validate_training_text.py`, and other data/review scripts as relevant.
Goal: Find pipeline bypasses, parsing/validation bugs, unsafe defaults, and sabotage-like logic.

Check especially:
- dirty-data generation/parsing/append/cutoff behavior
- review/merge hash enforcement and train-file write safety
- validation false negatives/positives
- any path that could write unreviewed data into *_train.txt

Output: write findings to `docs/audits/audit-data-scripts.md` with sections: Scope, Confirmed issues (file/line, evidence, impact), Suspicions/needs verification, Suggested smallest fixes.
No code changes. No commit/push. No training. Do not inspect .env.local or data/api_key.
