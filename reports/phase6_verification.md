# Phase 6 main-experiment verification

Status: **completed**; integrity checks passed: **True**.

Coverage: **2400/2400** committed predictions across 24 independently initialized runs. Missing: 0. Performance analysis is deferred to Phase 7.

| Run | Committed / planned | Parse failures | State | Replay errors |
|---|---:|---:|---|---|
| main-v1-evaluation-000-exact-similarity | 100/100 | 0 | completed | [] |
| main-v1-evaluation-000-exact-history_delete | 100/100 | 0 | completed | [] |
| main-v1-evaluation-000-exact-utility_ucb | 100/100 | 0 | completed | [] |
| main-v1-evaluation-000-exact-reversible | 100/100 | 1 | completed | [] |
| main-v1-evaluation-000-noisy-similarity | 100/100 | 0 | completed | [] |
| main-v1-evaluation-000-noisy-history_delete | 100/100 | 0 | completed | [] |
| main-v1-evaluation-000-noisy-utility_ucb | 100/100 | 0 | completed | [] |
| main-v1-evaluation-000-noisy-reversible | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-exact-similarity | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-exact-history_delete | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-exact-utility_ucb | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-exact-reversible | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-noisy-similarity | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-noisy-history_delete | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-noisy-utility_ucb | 100/100 | 0 | completed | [] |
| main-v1-evaluation-001-noisy-reversible | 100/100 | 0 | completed | [] |
| main-v1-evaluation-002-exact-similarity | 100/100 | 1 | completed | [] |
| main-v1-evaluation-002-exact-history_delete | 100/100 | 0 | completed | [] |
| main-v1-evaluation-002-exact-utility_ucb | 100/100 | 0 | completed | [] |
| main-v1-evaluation-002-exact-reversible | 100/100 | 1 | completed | [] |
| main-v1-evaluation-002-noisy-similarity | 100/100 | 1 | completed | [] |
| main-v1-evaluation-002-noisy-history_delete | 100/100 | 0 | completed | [] |
| main-v1-evaluation-002-noisy-utility_ucb | 100/100 | 0 | completed | [] |
| main-v1-evaluation-002-noisy-reversible | 100/100 | 0 | completed | [] |

Global errors: `[]`.

Cumulative requests: 1944/3000; remaining: 1056. Main first/extra/total attempts: `{'first_attempts': 1559, 'extra_attempts': 44, 'physical_attempts': 1603, 'unlinked_attempts': 0}`. States: `{'succeeded': 1559, 'ambiguous': 42, 'failed': 2}`.

Recorded project/model daily dispatches (Pacific): `{'2026-10-29': 230, '2026-10-30': 407, '2026-10-31': 450, '2026-11-01': 450, '2026-11-02': 66}`.

Source/dependency checks, evaluation regeneration and seals, manifest identities, ordered schedule coverage, every saved prompt/selection/score/feedback/event and final state, attempt linkage, daily/minute quotas, and cumulative subcaps are checked offline. The policy receives public memory and observed feedback only. Invalid completed answers remain failures; failed/ambiguous requests remain charged.

An incomplete report is an interruption/coverage report, not a completed matched comparison. Resume the same canonical ledger; retain all partial runs. No main success rates, MAE curves or policy comparisons are inspected to tune settings during execution.

Current checkpoint:

```json
{
  "status": "completed",
  "reason": null,
  "wake_at_unix": null,
  "balanced_prefix": 100,
  "furthest_prefix": 100
}
```

Resume: `.venv/bin/python scripts/continue_phase6_v4.py --live`.

Audit: `.venv/bin/python scripts/verify_phase6_recovery4.py`; require full coverage with `--require-complete`.

## Four recorded single-query retry amendments

The user separately authorized one fourth attempt for evaluation-001 / exact / utility-UCB, query 18, evaluation-000 / exact / reversible, query 43, evaluation-002 / exact / reversible, query 52, and evaluation-000 / noisy / reversible, query 92. Only those four episodes have a maximum of four linked attempts; every other episode retains three. No fifth attempt is authorized. Original charges, earlier saved records, manifests, model/prompt/settings, quotas and shared/global caps are preserved.

The original three-attempt-rule deviation is explicitly retained under `original_protocol_errors`. No other original audit check is waived. Main performance analysis remains deferred to Phase 7.

Recorded controls: `[{'identity': 'bb61177a53b3e5e555a855ea804b40d6607d80d041a0df5c772856ccd8d78b48', 'target': {'run_id': 'main-v1-evaluation-001-exact-utility_ucb', 'schedule_ordinal': 429, 'step_id': 17}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}, {'identity': 'dd2a2301871414b3de798289d2c304f4c07ef7bf4ff17fd7c8bb69e2da1b8ceb', 'target': {'run_id': 'main-v1-evaluation-000-exact-reversible', 'schedule_ordinal': 1009, 'step_id': 42}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}, {'identity': '44d2382100c0caec642d424b0e435ea80aef17232d4890154ee66fe731ad432d', 'target': {'run_id': 'main-v1-evaluation-002-exact-reversible', 'schedule_ordinal': 1244, 'step_id': 51}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}, {'identity': 'f7d5cfe1be4163151ad76b998de7453682a150a8e8ad2c2b39c22cbf3d8ced03', 'target': {'run_id': 'main-v1-evaluation-000-noisy-reversible', 'schedule_ordinal': 2200, 'step_id': 91}, 'ordinary_attempt_limit': 3, 'target_attempt_limit': 4, 'authorized_extra_attempt_present': True, 'outcome': 'completed', 'all_other_original_checks_retained': True}]`.

Resume with `scripts/continue_phase6_v4.py --live`; audit with `scripts/verify_phase6_recovery4.py`.
