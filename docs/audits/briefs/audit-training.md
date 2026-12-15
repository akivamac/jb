# Audit Brief: Training Pipeline

You are not the main agent.

Scope (only): `training/train_expert.py`, `training/train.py`, `training/corpus.py`, `training/prepare_data.py`, `training/console_progress.py` (as relevant)
Goal: Find data ordering/sampling/masking/training-loop bugs, misleading metrics, unsafe defaults, and sabotage-like logic.

Check especially:
- how train data is loaded/sampled/ordered; new-data priority and overtraining risk
- context mask (`prev:`/`train:`) handling and conversation mode interactions
- optimizer/schedule/resume/checkpoint/save/push behavior
- evaluation hooks/metrics correctness

Output: write findings to `docs/audits/audit-training.md` with sections: Scope, Confirmed issues (file/line, evidence, impact), Suspicions/needs verification, Suggested smallest fixes.
No code changes. No commit/push. No training. Do not inspect .env.local or data/api_key.
