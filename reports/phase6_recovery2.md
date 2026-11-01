# Second Phase 6 recovery verification

**The separately authorized query-43 recovery succeeded on 31 October 2026.** Exactly one additional Gemini request returned a valid numeric output and committed once. Today's balanced batch is resumed, and the existing daily continuation is active again with the combined amendment-aware audit. Phase 6 remains in progress.

## Exact authority and real result

The user answered yes to the [concrete second proposal](phase6_recovery_proposal_2026-10-31.md). It covered only `main-v1-evaluation-000-exact-reversible`, query index 42 (query 43), after its three original charged timeout attempts. The [second amendment](phase6_recovery2_amendment.json) and matching private file/SQLite control were frozen before dispatch; they bind the exact prompt/request/selection/prior state, original attempts, all earlier records, manifests, new source hashes, and the first amendment's hash.

- Recovery advanced committed predictions **1,009 → 1,010** and cumulative requests **978 → 979**.
- The target has exactly four linked attempts, with the original three ambiguous timeouts retained. No fifth attempt was made or authorized.
- Main accounting at that commit: **610 first attempts + 28 shared extras = 638 physical attempts**, within the unchanged first/extra/daily/global limits. The original main allowance remains 2,400 first attempts plus 100 extras; there is no refund or enlargement.
- The new response parsed successfully. One earlier invalid numeric output already existed in the preserved 1,009-record prefix and remains counted as a task failure; it was not repaired or removed.
- The combined offline audit passes. It explicitly reports both separately authorized fourth attempts and retains the original three-attempt-rule deviation. Every other episode retains the three-attempt limit, with all other original audit checks enforced.

The original scientific/execution protocol and source files, the first recovery's three frozen source files and authority, all 1,009 previous episode records, the original three target attempts, and all 24 run manifests are preserved. Model, medium thinking, temperature, output-token cap, original 60-second timeout, request bytes, feedback conditions, evaluator, policies and schedule were not changed. No main success-rate/MAE comparison or Phase 7 analysis was inspected to choose the recovery.

## Implementation evidence

**285 tests passed** in the combined regression suite; see [phase6_recovery2_tests.xml](phase6_recovery2_tests.xml). Ten new tests exercise both narrow grants together, zero-request preparation and cooldown, one charged dispatch/update, repeated invocation, failure without a fifth attempt, reservation/response/state-commit crash recovery, invalid text without repair, prior-history/first-grant preservation, rejection of a fourth attempt on a third episode, and balanced continuation.

Separate implementation: `scripts/phase6_recovery2.py`, `scripts/continue_phase6_v2.py`, and `scripts/verify_phase6_recovery2.py`. Their hashes are frozen in the second amendment; prior source versions were not edited. The pre-second-recovery snapshots are retained in [phase6_before_recovery2.json](phase6_before_recovery2.json) and [phase6_before_recovery2.md](phase6_before_recovery2.md).

Current coverage is in [phase6_verification.md](phase6_verification.md) and [phase6_verification.json](phase6_verification.json). The batch uses a temporary `caffeinate -i` assertion to prevent Mac idle sleep while the worker runs, without changing persistent power settings. The existing daily continuation remains at **1:35 p.m. IST**, now using the v2 commands and the same quota/budget controls. Any new permanent stop still requires review; no general retry relaxation was granted.
