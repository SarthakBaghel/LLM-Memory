# Phase 6 main-experiment verification

Status: **incomplete**; integrity checks passed: **True**.

Coverage: **1244/2400** committed predictions across 24 independently initialized runs. Missing: 1156. Performance analysis is deferred to Phase 7.

| Run | Committed / planned | Parse failures | State | Replay errors |
|---|---:|---:|---|---|
| main-v1-evaluation-000-exact-similarity | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-history_delete | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-utility_ucb | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-exact-reversible | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-similarity | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-history_delete | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-utility_ucb | 52/100 | 0 | paused | [] |
| main-v1-evaluation-000-noisy-reversible | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-similarity | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-history_delete | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-utility_ucb | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-exact-reversible | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-similarity | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-history_delete | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-utility_ucb | 52/100 | 0 | paused | [] |
| main-v1-evaluation-001-noisy-reversible | 52/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-similarity | 51/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-history_delete | 51/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-utility_ucb | 51/100 | 0 | paused | [] |
| main-v1-evaluation-002-exact-reversible | 51/100 | 1 | stopped | [] |
| main-v1-evaluation-002-noisy-similarity | 52/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-history_delete | 52/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-utility_ucb | 52/100 | 0 | paused | [] |
| main-v1-evaluation-002-noisy-reversible | 52/100 | 0 | paused | [] |

Global errors: `[]`.

Cumulative requests: 1143/3000; remaining: 1857. Main first/extra/total attempts: `{'first_attempts': 766, 'extra_attempts': 36, 'physical_attempts': 802, 'unlinked_attempts': 0}`. States: `{'succeeded': 765, 'ambiguous': 35, 'failed': 2}`.

Recorded project/model daily dispatches (Pacific): `{'2026-10-29': 230, '2026-10-30': 407, '2026-10-31': 165}`.

Source/dependency checks, evaluation regeneration and seals, manifest identities, ordered schedule coverage, every saved prompt/selection/score/feedback/event and final state, attempt linkage, daily/minute quotas, and cumulative subcaps are checked offline. The policy receives public memory and observed feedback only. Invalid completed answers remain failures; failed/ambiguous requests remain charged.

An incomplete report is an interruption/coverage report, not a completed matched comparison. Resume the same canonical ledger; retain all partial runs. No main success rates, MAE curves or policy comparisons are inspected to tune settings during execution.

Current checkpoint:

```json
{
  "status": "stopped",
  "reason": "attempt_limit",
  "wake_at_unix": null,
  "balanced_prefix": 51,
  "furthest_prefix": 52
}
```

Resume: `.venv/bin/python scripts/continue_phase6_v2.py --live`.

Audit: `.venv/bin/python scripts/verify_phase6_recovery2.py`; require full coverage with `--require-complete`.

## Two recorded single-query retry amendments

The user separately authorized one fourth attempt for evaluation-001 / exact / utility-UCB, query 18, and evaluation-000 / exact / reversible, query 43. Only those two episodes have a maximum of four linked attempts; every other episode retains three. No fifth attempt is authorized. Original charges, earlier saved records, manifests, model/prompt/settings, quotas and shared/global caps are preserved.

The original three-attempt-rule deviation is explicitly retained under `original_protocol_errors`. No other original audit check is waived. Main performance analysis remains deferred to Phase 7.

Recorded controls: `[{'identity': 'bb61177a53b3e5e555a855ea804b40d6607d80d041a0df5c772856ccd8d78b48', 'target': {'run_id': 'main-v1-evaluation-001-exact-utility_ucb', 'schedule_ordinal': 429, 'step_id': 17}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}, {'identity': 'dd2a2301871414b3de798289d2c304f4c07ef7bf4ff17fd7c8bb69e2da1b8ceb', 'target': {'run_id': 'main-v1-evaluation-000-exact-reversible', 'schedule_ordinal': 1009, 'step_id': 42}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}]`.

Resume with `scripts/continue_phase6_v2.py --live`; audit with `scripts/verify_phase6_recovery2.py`.
