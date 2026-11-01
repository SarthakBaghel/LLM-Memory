# Fourth individually authorized Phase 6 recovery decision

On **1 November 2026**, after receiving the stopped-batch status and request for a recovery decision, the user instructed: **“add recovery decision.”** This records permission for **one delayed fourth attempt** of the current blocked episode only:

- Run: `main-v1-evaluation-000-noisy-reversible`.
- Query: **92**, step index **91**, frozen schedule ordinal **2200**.
- Starting checkpoint: **2,200/2,400** committed predictions, **1,806** cumulative requests, **378/450** requests in the current Pacific quota day, and main first/extra/physical counts **1,422/43/1,465**.

The three original ambiguous timeout charges remain charged. One additional request would use the existing shared 100-extra allowance, advancing cumulative reservations to 1,807 and extras to 44. If a response is saved and committed, coverage advances to 2,201. No fifth attempt, other fourth attempt, response repair, model probe, counter reset, or budget enlargement is authorized. The three earlier individually approved grants remain immutable.

## Preservation and failure rule

The prompt bytes, selected examples, prior policy state, model, thinking, decoding, request timeout, task, tolerance, scoring, feedback masks, schedule, independent run states, and original manifests remain unchanged. Local limits remain 450 requests per Pacific day, 3 RPM, and 12,000 bounded input TPM; main allocation remains 2,400 first attempts plus 100 extras, under the 3,000 cumulative ceiling. All failed and ambiguous charges remain retained.

Wait at least five minutes after the third timeout. If the additional dispatch fails or is ambiguous without a saved response, stop for review without a fifth call. A saved response is replayed through the original unchanged runner for exactly one commit/update; a completed invalid answer remains a task failure.

This is a separate immutable authority: `runs/phase6-recovery4-one-shot.json`, matching public `reports/phase6_recovery4_amendment.json`, and fourth SQLite amendment/dispatch records. It binds the exact request/prior state, original three attempts, all 2,200 saved prefix records, original manifests, the third amendment's hash, and the three new v4 source hashes. The parent validator checks all previous authorities and sources. Older implementations and historical interruption reports are preserved.

## Execution readiness and continuation

Recording the decision and running offline verification make **zero model requests** and leave the stopped checkpoint and paused automation intact. The live fourth attempt is a separate execution step using the authority recorded here. Before that step, keep the Mac **on power, awake, and with its lid open**: sleep overlapped all three failed attempts. Temporary sleep assertions do not change persistent power settings or guarantee protection against explicit/lid sleep.

```bash
.venv/bin/python scripts/continue_phase6_v4.py                         # freeze/check authority, zero requests
.venv/bin/python scripts/verify_phase6_recovery4.py                    # offline combined audit
caffeinate -is .venv/bin/python scripts/continue_phase6_v4.py --live --recovery-only
.venv/bin/python scripts/verify_phase6_recovery4.py
```

Only after that recovery commits and the amended audit passes may ordinary execution resume with `caffeinate -is .venv/bin/python scripts/continue_phase6_v4.py --live`. Recompute remaining daily allowance from the canonical ledger; the 72 units remaining at this decision include the one recovery request. Automatic continuation stays paused until the live recovery has committed, its audit passes, and its saved instructions are updated to recognize all four grants. No main success/MAE comparison or Phase 7 analysis informs this decision.

The v4 verifier retains the original three-attempt-rule deviation explicitly and permits four linked attempts only for the four named episodes. Every other episode still has a limit of three. Full completion still requires all 24 runs to reach 100 committed predictions and `.venv/bin/python scripts/verify_phase6_recovery4.py --require-complete` to pass.
