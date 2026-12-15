# Audit Brief: Core Model

You are not the main agent.

Scope (only): `training/model.py`, `training/model_mlx.py`
Goal: Find bugs, sabotage-like logic, dead/misleading code, math/shape errors, masking/sampling/generation issues, and training/inference mismatches.

Check especially:
- tokenization/stop-sequence handling, generation loop, KV cache, position handling
- loss/mask/gradients/backprop correctness
- save/load compatibility and config usage
- any suspicious code that looks intentionally wrong or misleading

Output: write findings to `docs/audits/audit-model.md` with sections: Scope, Confirmed issues (file/line, evidence, impact), Suspicions/needs verification, Suggested smallest fixes.
No code changes. No commit/push. No training. Do not inspect .env.local or data/api_key.
