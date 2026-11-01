# Phase 6 single-query recovery verification

**The authorized recovery succeeded on 30 October 2026.** Exactly one additional Gemini request resolved the stopped query. Normal balanced Phase 6 execution and the existing daily continuation have resumed; the full main experiment remains in progress.

## Authority and exact change

The user approved the proposal for one delayed retry of `main-v1-evaluation-001-exact-utility_ucb`, query index 17 (query 18), after its original three attempts timed out. The exception is recorded before dispatch in [phase6_recovery_amendment.json](phase6_recovery_amendment.json), its private write-once counterpart, and canonical SQLite amendment/dispatch records. [Protocol details](../docs/phase6_recovery.md) explain the scope and verification.

Only this episode has a maximum of four attempts. Every other episode retains the original three-attempt limit. No fifth attempt, further exception, model probe, counter reset, refund, or completed-answer repair was authorized. The extra request uses the existing shared 100-extra allowance and unchanged daily/minute/global caps.

## Real result and preservation

- One new physical request; original global total **571 → 572**.
- Committed logical predictions **429 → 430**, with zero parse failures at that checkpoint.
- The target episode has exactly **four** linked attempts: the three original ambiguous timeouts remain unchanged; the fourth has a saved response and one committed policy update.
- Main accounting at recovery commit: 211 first attempts + 20 extras = **231 physical attempts**. Together with 341 earlier-stage requests, cumulative consumption is 572. Subsequent main execution increases these counters normally.
- Exact prompt/selection/request fingerprint, model, medium thinking, temperature, token cap, original 60-second timeout, and prior policy state were preserved. The retry occurred well after the minimum five-minute delay.
- All 429 earlier committed episode records, the original three attempt records, all 24 manifests, original scientific/executor/analysis source hashes, and frozen protocol/stream data remain bound to their pre-recovery hashes. The key/access files were not replaced or printed.
- The amended offline audit passed with no remaining integrity errors. The original verifier's `episode_attempt_limit` deviation is explicitly retained in `original_protocol_errors`; it is recognized only for this authorized fourth attempt. All other original audit checks remain in force.

The original pre-amendment coverage snapshots are retained in [phase6_before_recovery.json](phase6_before_recovery.json) and [phase6_before_recovery.md](phase6_before_recovery.md). The original scientific protocol and main execution JSON were not overwritten. Current amended coverage is in [phase6_verification.json](phase6_verification.json), [phase6_verification.md](phase6_verification.md), and the recovery verification JSON.

## Implementation validation

**275 tests passed**, including 13 new recovery tests; see [phase6_recovery_tests.xml](phase6_recovery_tests.xml). The new offline fixtures cover the exact 429-record interruption, cooldown without dispatch, one charged successful attempt, repeat invocation without duplicate updates, response/reservation/state-commit crashes, lost-response ambiguity without another retry, another timeout without a fifth attempt, invalid text without repair, frozen-source/request tampering, an unauthorized fourth attempt elsewhere, and resumption of the remaining balanced prefix.

New implementation is confined to `scripts/phase6_recovery.py`, `scripts/continue_phase6.py`, and `scripts/verify_phase6_recovery.py`, whose hashes are frozen in the separate amendment. No frozen original source was edited. Main success rates, MAE comparisons, method selection and Phase 7 analysis were not inspected to choose this recovery.

The same daily continuation (`complete-phase-6-daily-batches`) is active at **1:35 p.m. IST**, now using the amendment-aware continuation and verifier. Any new permanent stop still requires review. All 2,400 predictions and the final completion audit are still required to complete Phase 6.
