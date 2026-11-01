# Query-92 recovery decision recorded and verified

The user's 1 November 2026 instruction, “add recovery decision,” is recorded as one authorized fourth attempt for `main-v1-evaluation-000-noisy-reversible`, query 92 (step 91, ordinal 2200). Its immutable authority is pending. **No live recovery request has been made.**

New v4 recovery, continuation, and verification scripts preserve all earlier implementations and chain validation through all three prior grants. The one additional attempt uses the existing shared-extra allocation; failure stops without a fifth attempt. Saved responses replay exactly once, and completed invalid text is never repaired. The decision and operational commands are in [the fourth recovery document](../docs/phase6_recovery4.md).

## Verification performed

- Targeted offline recovery tests: **12 passed**, no failures, errors, or skips. They cover idempotent preparation, cooldown without dispatch, one reservation/update, failure without a fifth attempt, crashes around reservation/persistence/state commit, lost-response exhaustion, invalid-output retention, prior-authority preservation, rejection of a fifth or unrelated fourth attempt, and balanced schedule resumption. [Public JUnit report](phase6_recovery4_tests.xml); the original report remains private, and only its hostname was redacted in the public copy.
- The v4 offline preparation completed with network/DNS denied and **zero requests added**. Its initial wrapper invocation needed the scripts import path; the corrected invocation completed successfully.
- `.venv/bin/python scripts/verify_phase6_recovery4.py`: **integrity passed**, no audit errors, **2,200/2,400** committed and **200 missing**. Earlier grants remain completed; the new grant is pending with no attempt ID. [Combined verification](phase6_recovery4_verification.json).
- Canonical reservations remain **1,806/3,000**, with **378/450** current-Pacific-day dispatches. The blocked episode still has exactly three charged attempts. Main first/extra/physical consumption remains **1,422/43/1,465**.
- All **56** recorded original and recovery source hashes match. Historical Phase 4/5/protocol/interruption reports and the prior v3 verification remain unchanged. Retained access-file metadata is unchanged. The worker lock is free.

The initial draft's import references were corrected before successful testing and before the authority was frozen. Tests used metered mock providers and temporary studies; no earlier-phase report writer or live experiment was rerun.

The real experiment checkpoint remains **stopped / attempt_limit**, and automatic continuation remains **PAUSED**. This milestone records a decision and verifies its implementation; it does not claim a completed recovery or completed daily batch. Before the authorized live attempt, keep the Mac on power, awake, and with its lid open. Once the recovery commits, audit it with the v4 verifier before ordinary continuation or updating/re-enabling the recurring follow-up. Scientific settings, caps, and Phase 7 deferral remain unchanged.
