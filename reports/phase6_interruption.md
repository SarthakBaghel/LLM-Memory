# Phase 6 interruption requiring review

The scheduled continuation on 30 October 2026 found a terminal `attempt_limit` stop. It did not dispatch additional requests or override the frozen retry limit. Daily automation `complete-phase-6-daily-batches` is now **paused** pending review.

## Evidence

- **429/2,400** logical predictions are committed; **1,971** remain missing. All saved predictions parse, and the offline Phase 6 integrity audit passes.
- Every run completed at least 17 queries; 21 runs reached 18. The next scheduled slot is `main-v1-evaluation-001-exact-utility_ucb`, step index 17 (query 18).
- That unfinished episode has **three charged ambiguous attempts**, each categorized `timeout`. It exhausted the frozen three-attempt-per-episode allowance. Its outcome has not updated policy state.
- Main execution consumed **230 physical attempts**: 210 with saved successful transport responses and 20 ambiguous timeouts. These comprise 211 episode first attempts and 19 shared extra attempts.
- Cumulative consumption is **571/3,000** requests, leaving 2,429 units. The failure is an episode retry-limit stop, not exhaustion of the global budget or a daily-quota pause. A daily quota reset does not reset episode attempts.

## Preserved state and next decision

All run IDs, scientific settings, source hashes, manifests, checkpoints, cached responses, quota controls and budget accounting remain unchanged. Ambiguous timeouts remain charged. No retry counter was reset, no alternative model was probed, and no main success/MAE comparison was inspected. Phase 7 has not started.

Continuing this episode requires an explicit recovery decision consistent with the frozen protocol, or a separately documented protocol amendment; the scheduled follow-up cannot silently grant additional attempts. Until that decision, retain the complete partial grid and its interruption report rather than presenting unmatched survivors as a completed comparison.

Current coverage/replay evidence: [phase6_verification.md](phase6_verification.md) and [phase6_verification.json](phase6_verification.json).

## Resolution, 30 October 2026

The user subsequently authorized one delayed additional attempt for this exact episode. The separately frozen [amendment](phase6_recovery_amendment.json) granted only a fourth attempt for query 18, retaining every original charge and all other limits. That one call succeeded and committed a valid numeric output, advancing coverage from 429 to 430 and cumulative requests from 571 to 572. The amended replay audit passed. Normal balanced execution and the daily continuation were resumed. This interruption record is retained as history; see [recovery verification](phase6_recovery.md) and current Phase 6 coverage for subsequent progress. No further exception is granted by this resolution.
