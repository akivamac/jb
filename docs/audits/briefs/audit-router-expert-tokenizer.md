# Audit Brief: Router / Expert / Tokenizer

You are not the main agent.

Scope (only): `training/router.py`, `training/expert.py`, `training/tokenizer.py`
Goal: Find routing/selection/tokenization bugs, padding/vocab issues, save/load mismatches, and sabotage-like logic.

Check especially:
- token ID 0 / padding assumptions vs real vocab
- router training/inference feature extraction and label mapping
- expert registry loading, blending/selection, prompt formatting assumptions
- tokenizer encode/decode/save/load edge cases

Output: write findings to `docs/audits/audit-router-expert-tokenizer.md` with sections: Scope, Confirmed issues (file/line, evidence, impact), Suspicions/needs verification, Suggested smallest fixes.
No code changes. No commit/push. No training. Do not inspect .env.local or data/api_key.
