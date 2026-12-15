# Audit Brief: Serving and UI

You are not the main agent.

Scope (only): `server.py`, `index.html`, `training_server.py`, `training_ui/` (relevant files)
Goal: Find serving bugs, stale-state/cache issues, unsafe job controls, misleading UI/status, and sabotage-like logic.

Check especially:
- model/expert loading and cache invalidation
- generation/test-chat request handling and stop conditions
- training job start/stop/args/push behavior exposed by UI
- evaluation correctness and displayed metrics
- obvious frontend/backend mismatches

Output: write findings to `docs/audits/audit-serving-ui.md` with sections: Scope, Confirmed issues (file/line, evidence, impact), Suspicions/needs verification, Suggested smallest fixes.
No code changes. No commit/push. No training. Do not inspect .env.local or data/api_key.
