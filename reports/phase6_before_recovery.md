# Phase 6 main-experiment verification

Status: **incomplete**; integrity checks passed: **True**.

Coverage: **429/2400** committed predictions across 24 independently initialized runs. Missing: 1971. Performance analysis is deferred to Phase 7.

| Run | Committed / planned | Parse failures | State | Replay errors |
|---|---:|---:|---|---|
| main-v1-evaluation-000-exact-similarity | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-history_delete | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-utility_ucb | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-reversible | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-similarity | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-history_delete | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-utility_ucb | 18/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-reversible | 18/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-similarity | 17/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-history_delete | 18/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-utility_ucb | 17/100 | 0 | stopped | [] |
| main-v1-evaluation-001-exact-reversible | 17/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-similarity | 18/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-history_delete | 18/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-utility_ucb | 18/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-reversible | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-similarity | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-history_delete | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-utility_ucb | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-reversible | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-similarity | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-history_delete | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-utility_ucb | 18/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-reversible | 18/100 | 0 | paused | [] |

Global errors: `[]`.

Cumulative requests: 571/3000; remaining: 2429. Main first/extra/total attempts: `{'first_attempts': 211, 'extra_attempts': 19, 'physical_attempts': 230, 'unlinked_attempts': 0}`. States: `{'succeeded': 210, 'ambiguous': 20}`.

Recorded project/model daily dispatches (Pacific): `{'2026-10-29': 230}`.

Source/dependency checks, evaluation regeneration and seals, manifest identities, ordered schedule coverage, every saved prompt/selection/score/feedback/event and final state, attempt linkage, daily/minute quotas, and cumulative subcaps are checked offline. The policy receives public memory and observed feedback only. Invalid completed answers remain failures; failed/ambiguous requests remain charged.

An incomplete report is an interruption/coverage report, not a completed matched comparison. Resume the same canonical ledger; retain all partial runs. No main success rates, MAE curves or policy comparisons are inspected to tune settings during execution.

Current checkpoint:

```json
{
  "status": "stopped",
  "reason": "attempt_limit",
  "wake_at_unix": null,
  "balanced_prefix": 17,
  "furthest_prefix": 18
}
```

Resume: `.venv/bin/python scripts/run_phase6.py --live`.

Audit: `.venv/bin/python scripts/verify_phase6.py`; require full coverage with `--require-complete`.
