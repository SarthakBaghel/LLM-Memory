# Phase 6 main-experiment verification

Status: **incomplete**; integrity checks passed: **True**.

Coverage: **1009/2400** committed predictions across 24 independently initialized runs. Missing: 1391. Performance analysis is deferred to Phase 7.

| Run | Committed / planned | Parse failures | State | Replay errors |
|---|---:|---:|---|---|
| main-v1-evaluation-000-exact-similarity | 42/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-history_delete | 42/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-utility_ucb | 43/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-reversible | 42/100 | 0 | stopped | [] |
| main-v1-evaluation-000-noisy-similarity | 42/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-history_delete | 42/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-utility_ucb | 42/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-reversible | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-similarity | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-history_delete | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-utility_ucb | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-reversible | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-similarity | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-history_delete | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-utility_ucb | 42/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-reversible | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-similarity | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-history_delete | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-utility_ucb | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-reversible | 42/100 | 1 | paused | [] |
| main-v1-evaluation-002-noisy-similarity | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-history_delete | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-utility_ucb | 42/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-reversible | 42/100 | 0 | paused | [] |

Global errors: `[]`.

Cumulative requests: 978/3000; remaining: 2022. Main first/extra/total attempts: `{'first_attempts': 610, 'extra_attempts': 27, 'physical_attempts': 637, 'unlinked_attempts': 0}`. States: `{'succeeded': 609, 'ambiguous': 27, 'failed': 1}`.

Recorded project/model daily dispatches (Pacific): `{'2026-10-29': 230, '2026-10-30': 407}`.

Source/dependency checks, evaluation regeneration and seals, manifest identities, ordered schedule coverage, every saved prompt/selection/score/feedback/event and final state, attempt linkage, daily/minute quotas, and cumulative subcaps are checked offline. The policy receives public memory and observed feedback only. Invalid completed answers remain failures; failed/ambiguous requests remain charged.

An incomplete report is an interruption/coverage report, not a completed matched comparison. Resume the same canonical ledger; retain all partial runs. No main success rates, MAE curves or policy comparisons are inspected to tune settings during execution.

Current checkpoint:

```json
{
  "status": "stopped",
  "reason": "attempt_limit",
  "wake_at_unix": null,
  "balanced_prefix": 42,
  "furthest_prefix": 43
}
```

Resume: `.venv/bin/python scripts/continue_phase6.py --live`.

Audit: `.venv/bin/python scripts/verify_phase6_recovery.py`; require full coverage with `--require-complete`.

## Recorded single-query retry amendment

The user authorized one additional attempt for evaluation-001 / exact / utility-UCB, query 18 only. That episode has a maximum of four linked attempts; every other episode retains three. The original three charges, 429 saved records, run manifests, model/prompt/settings, quotas, and shared/global caps are preserved. The original-rule deviation is retained as `original_protocol_errors` in the amended JSON; it is not silently discarded.

Recovery control: `{'identity': 'bb61177a53b3e5e555a855ea804b40d6607d80d041a0df5c772856ccd8d78b48', 'target': {'run_id': 'main-v1-evaluation-001-exact-utility_ucb', 'schedule_ordinal': 429, 'step_id': 17}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}`.

Resume with `scripts/continue_phase6.py --live`; audit with `scripts/verify_phase6_recovery.py`. The original verifier remains unchanged and will flag the explicitly amended fourth attempt.
