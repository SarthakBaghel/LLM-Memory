# Third Phase 6 recovery and bounded daily batch

**The authorized query-52 recovery returned a valid numeric output and committed once.** Coverage advanced **1,244 → 1,245**, and cumulative requests **1,143 → 1,144**. The current daily batch is continuing under a hard cap of **285 new reservations in total**, including the authorized recovery and every following normal/retry attempt.

## Exact authority and preservation

After being told that `main-v1-evaluation-002-exact-reversible`, query index 51 (query 52), had exhausted three timeout attempts, the user asked to continue and complete the current daily batch. The separately recorded [third authority](phase6_recovery3_amendment.json), its private write-once copy, and SQLite amendment/dispatch tables bind this one fourth attempt to the original request/prompt/selection/state, prior three attempt records, 1,244 earlier committed records, all 24 manifests, new source hashes, and prior recovery authority. Both earlier validators/authorities remain in force.

All three original ambiguous timeout charges remain unchanged. At recovery commit, main accounting was **766 first attempts + 37 shared extras = 803 physical attempts**. The unchanged global ledger also retains 341 earlier-stage requests. There is no refund, counter reset, model probe, completed-answer repair, fifth attempt or grant to a fourth episode. Every other query retains three attempts. The original model, medium thinking, temperature, generation-token cap, 60-second timeout, evaluator, policy formulas/state history, streams, feedback masks, schedule and quotas remain unchanged.

The combined v3 audit recognizes exactly the three separately authorized episodes and retains the original three-attempt-rule deviation explicitly. Every other original replay, identity, budget, quota and source check remains in force. Invalid completed answers elsewhere remain task failures; no main success/MAE comparison or Phase 7 analysis is inspected to choose recovery.

## Verification

**295 tests passed**; see [phase6_recovery3_tests.xml](phase6_recovery3_tests.xml). The ten new targeted cases cover all three authorities together, zero-request preflight/cooldown, one charged dispatch and policy update, repeated invocation, failure without a fifth attempt, reservation/response/state-commit crash recovery, invalid text without repair, prior authority/history preservation, rejection of an unapproved fourth elsewhere, and balanced resumption. The existing invocation-cap tests exercise the original scheduler's reservation guard, including retries.

Implementation is confined to new `scripts/phase6_recovery3.py`, `scripts/continue_phase6_v3.py`, and `scripts/verify_phase6_recovery3.py`; previous frozen source versions were not edited. Pre-third-recovery snapshots are retained in [phase6_before_recovery3.json](phase6_before_recovery3.json) and [phase6_before_recovery3.md](phase6_before_recovery3.md).

## Current quota batch

The recorded Pacific-day quota usage before recovery was **165/450**, leaving 285 requests. The combined invocation `caffeinate -is .venv/bin/python scripts/continue_phase6_v3.py --live --max-new-attempts 285` uses that remaining allocation, subject to the unchanged per-episode/shared/global caps. It stops on a required infrastructure stop, daily quota, invocation cap or full completion. Cached responses can complete additional logical steps without spending quota.

Mac power logs show sleep events during each earlier failed query-52 attempt. Temporary idle/system sleep assertions now remain active while the worker runs; persistent power settings are unchanged, and explicit/lid sleep can still interrupt the machine. Daily accounting follows Pacific time, so crossing local midnight does not reset the allocation.

Current coverage and verification are in [phase6_verification.md](phase6_verification.md) and [phase6_verification.json](phase6_verification.json). Completion of this bounded daily batch does not imply that all 2,400 predictions are complete. The endpoint and final accounting will be recorded after the batch exits; any new permanent stop still requires review.

## Verified endpoint

The bounded invocation completed normally at the configured daily quota: **450/450** requests for its Pacific window, **285/285** new physical attempts, and **411** additional committed predictions. Overall coverage is **1,655/2,400**; 745 remain. All 285 new requests returned saved successful transport responses, all newly committed outputs parsed, and no further retry or permanent stop occurred. The final v3 replay/integrity audit passes; all charges, frozen inputs/sources and access metadata are preserved. See the [completed batch report](phase6_batch_2026-10-31.md) and [accounting checks](phase6_batch_2026-10-31.json). The worker exited and released its lock. Daily continuation remains active for 1:35 p.m. IST after the next quota reset.
