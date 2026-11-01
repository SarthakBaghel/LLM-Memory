# Phase 6 single-query recovery amendment

Historical first exception. On 31 October the user separately approved a second named query; see [phase6_recovery2.md](phase6_recovery2.md) for the current combined continuation/audit commands. The first authority and its frozen source files remain unchanged.

Authorized by the user on 30 October 2026 after a proposal for **one delayed additional attempt of the exact interrupted query**, with unchanged model, prompt and settings and all prior charges retained. This amendment does not select a method or alter settings using final-evaluation performance.

## Exact scope

- Run: `main-v1-evaluation-001-exact-utility_ucb`.
- Query: index 17 (query 18), frozen schedule ordinal 429.
- Original state: 429 committed predictions, intact replay, three charged ambiguous timeout attempts for this unfinished episode. The global ledger stood at 571 requests, including 230 main attempts and 19 shared extras.
- Ordinary allowance remains three attempts per episode. **Only this episode may have one fourth attempt.** The additional attempt must start at least five minutes after the last original timeout. No fifth attempt, additional model-access probe, automatic answer repair, or grant to another episode is authorized.
- The fourth attempt consumes the existing shared 100-extra allowance and remains subject to the unchanged 450-RPD, 3-RPM, input-token and cumulative 3,000 caps. There is no refund or counter reset.

## Preservation and implementation

The original scientific/execution protocol, frozen sources, run manifests and method parameters are not rewritten. A separate write-once `runs/phase6-recovery-one-shot.json`, matching public `reports/phase6_recovery_amendment.json`, and canonical SQLite amendment/control record bind this exception to the exact request fingerprint, prompt/selection/prior-state hashes, original three attempt records, all 429 earlier episode records, all 24 manifests, and the new recovery source hashes.

`scripts/phase6_recovery.py` reserves and dispatches at most one additional ticket for the existing episode and run ID. SDK retries remain disabled. A saved response is replayed into the **original unchanged runner**, which performs ordinary parsing/scoring and exactly one policy update. A completed invalid numeric answer remains a failure. Crashes after reservation or saved response persistence reuse the same authorized attempt; a lost response remains charged ambiguous loss and does not grant another call. If the additional dispatch fails, stop for review.

`scripts/verify_phase6_recovery.py` runs the original full replay/accounting audit, validates all amendment bindings, and recognizes only the single authorized fourth linked attempt. It retains the original `episode_attempt_limit` deviation under `original_protocol_errors` and explicitly labels the amended report. Any other fourth attempt, fifth target attempt, source/request/history mutation, replay mismatch, or budget/quotas violation fails verification. No main success/MAE comparison is inspected.

The original verifier remains unchanged and correctly flags the documented deviation after a fourth attempt exists. From this amendment onward, use the amendment-aware commands:

```bash
.venv/bin/python scripts/continue_phase6.py                     # freeze/check amendment, zero requests
.venv/bin/python scripts/continue_phase6.py --live --recovery-only  # at most one authorized dispatch
.venv/bin/python scripts/verify_phase6_recovery.py              # offline amended integrity/coverage
.venv/bin/python scripts/continue_phase6.py --live              # resume unchanged balanced main schedule
.venv/bin/python scripts/verify_phase6_recovery.py --require-complete
```

Daily continuation is re-enabled only after the authorized episode commits and the amended audit passes. Future permanent stops still require review. This exception is not a general relaxation of the main retry rules, and Phase 7 remains outside execution scope.
