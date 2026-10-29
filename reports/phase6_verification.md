# Phase 6 main-experiment verification

Status: **incomplete**; integrity checks passed: **True**.

Coverage: **133/2400** committed predictions across 24 independently initialized runs. Missing: 2267. Performance analysis is deferred to Phase 7.

| Run | Committed / planned | Parse failures | State | Replay errors |
|---|---:|---:|---|---|
| main-v1-evaluation-000-exact-similarity | 5/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-history_delete | 6/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-utility_ucb | 5/100 | 0 | running | [] |
| main-v1-evaluation-000-exact-reversible | 5/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-similarity | 6/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-history_delete | 6/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-utility_ucb | 6/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-reversible | 6/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-similarity | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-history_delete | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-utility_ucb | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-reversible | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-similarity | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-history_delete | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-utility_ucb | 5/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-reversible | 5/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-similarity | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-history_delete | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-utility_ucb | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-reversible | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-similarity | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-history_delete | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-utility_ucb | 6/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-reversible | 6/100 | 0 | paused | [] |

Global errors: `[]`.

Cumulative requests: 379/3000; remaining: 2621. Main first/extra/total attempts: `{'first_attempts': 34, 'extra_attempts': 4, 'physical_attempts': 38, 'unlinked_attempts': 0}`. States: `{'succeeded': 33, 'ambiguous': 4, 'dispatched': 1}`.

Recorded project/model daily dispatches (Pacific): `{'2026-10-29': 38}`.

Source/dependency checks, evaluation regeneration and seals, manifest identities, ordered schedule coverage, every saved prompt/selection/score/feedback/event and final state, attempt linkage, daily/minute quotas, and cumulative subcaps are checked offline. The policy receives public memory and observed feedback only. Invalid completed answers remain failures; failed/ambiguous requests remain charged.

An incomplete report is an interruption/coverage report, not a completed matched comparison. Resume the same canonical ledger; retain all partial runs. No main success rates, MAE curves or policy comparisons are inspected to tune settings during execution.

Current checkpoint:

```json
{
  "status": "running",
  "reason": "balanced_prefix_checkpoint",
  "wake_at_unix": null,
  "balanced_prefix": 5,
  "furthest_prefix": 5
}
```

Resume: `.venv/bin/python scripts/run_phase6.py --live`.

Audit: `.venv/bin/python scripts/verify_phase6.py`; require full coverage with `--require-complete`.
