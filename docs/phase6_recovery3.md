# Third individually authorized Phase 6 recovery and today's bounded batch

On 31 October 2026, after being told that query 52 had exhausted three timeout attempts, the user asked to **continue today's run and complete it**. This records one delayed additional attempt for that current blocked episode only: `main-v1-evaluation-002-exact-reversible`, query index 51, frozen schedule ordinal 1244. The two earlier named exceptions remain unchanged. No fifth attempt or grant to any other episode is authorized.

Before recovery: 1,244/2,400 committed predictions, 1,143 cumulative requests, and 165 requests recorded in the current Pacific quota day. One additional request would advance consumption to 1,144 and, if a response is saved, coverage to 1,245. It uses the existing shared 100-extra allowance and unchanged daily/minute/global caps. All three prior charges, all 1,244 earlier records, original manifests, prompt/model/thinking/decoding/timeout and policy/evaluator/schedule remain intact. A five-minute cooldown follows the original timeout. A failed/ambiguous additional attempt stops without a fifth call; invalid completed text remains a task failure without repair.

Separate immutable authority: `runs/phase6-recovery3-one-shot.json`, public `reports/phase6_recovery3_amendment.json`, and third SQLite amendment/control tables. This binds the prior second amendment's hash, whose original validator also verifies the first grant, plus the exact request/prior state, original attempt records, saved prefix, manifests and new source hashes. All older source versions remain untouched.

The combined v3 verifier replays the original study and validates all three grants. Only the three specifically approved episodes may have four linked attempts; every other episode retains three. All other original audit checks remain in force and the original rule deviation remains explicit. No main performance comparison or Phase 7 analysis is used to choose execution settings.

```bash
.venv/bin/python scripts/continue_phase6_v3.py
caffeinate -i .venv/bin/python scripts/continue_phase6_v3.py --live --recovery-only
.venv/bin/python scripts/verify_phase6_recovery3.py
caffeinate -i .venv/bin/python scripts/continue_phase6_v3.py --live --max-new-attempts 284
.venv/bin/python scripts/verify_phase6_recovery3.py --require-complete
```

Alternatively, one combined invocation uses `caffeinate -is .venv/bin/python scripts/continue_phase6_v3.py --live --max-new-attempts 285`; its cap includes the authorized recovery and all subsequent normal/retry reservations. The extra temporary system-sleep assertion applies while on AC power; the idle-sleep assertion applies while the worker runs. Neither changes persistent power settings, and explicit/lid sleep can still interrupt the machine.

The example current-day cap is 285 total additional requests: the authorized recovery plus at most 284 normal/retry reservations after it. Recompute the remaining daily allowance from the canonical dispatch ledger if another process has used quota. The CLI invocation cap counts new reservations including retries and uses the original frozen scheduler/guard. All 24 runs remain independently initialized and balanced. Cache savings remain unused. Completion of this daily batch does not imply all 2,400 predictions are complete.

The worker uses a temporary Mac idle-sleep assertion while active, without persistent power changes. Keep the computer available; explicit/lid sleep can still interrupt local work. Daily accounting follows Pacific midnight, not local midnight. The next batch retains the exact frontier, all charges and policy state.
