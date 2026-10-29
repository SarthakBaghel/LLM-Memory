# Phase 6 implementation and execution status

Implementation and offline verification completed on 29 October 2026. **The real main experiment is in progress, not complete.** Current live coverage, missing runs, quota checkpoint, and accounting are in [phase6_verification.md](phase6_verification.md), its [JSON](phase6_verification.json), and ignored `runs/phase6-progress.json`.

## Delivered

- `scripts/phase6_support.py`: frozen-source/data/dependency preflight, durable main allocation earmark, 24 independently initialized manifests, a rotating 2,400-slot schedule, whole-worker lock, shared first/extra-attempt caps, atomic progress checkpoints, bounded batch execution, and restart recovery.
- `scripts/run_phase6.py`: offline preflight by default; live execution only with `--live`; optional balanced-prefix or hard new-request limits; same-state resumption after quota resets; no key access for preflight or early return from a future daily-quota pause.
- `scripts/verify_phase6.py`: network-blocked, read-only replay and coverage/accounting audit. It verifies every public selection/prompt, response identity, score and exact/noisy feedback mask internally, policy event/state, schedule, retry cap, and daily/minute limits. Main performance analysis is deferred to Phase 7.
- `tests/test_phase6.py`: 20 new offline tests, including a complete 2,400-step synthetic grid across simulated Pacific-day resets, transient and daily failures, crash points before/after response persistence and state commit, ambiguity accounting, invalid-output retention, idempotent continuation, concurrent-worker exclusion, source/data refusals, allocation boundaries and tamper detection.
- [Execution protocol](../docs/phase6_protocol.md), updated README/plan, frozen private execution record and SQLite schedule/checkpoint, and current interruption/verification reports.

The complete regression suite passed **262 tests** in 83.78 seconds; see [phase6_tests.xml](phase6_tests.xml). Synthetic model responses establish implementation behavior only. They are not scientific performance results.

## Live verification and continuation

The first real balanced prefix committed **24/24** valid numeric predictions using three Gemini requests and 21 exact cache matches. Its offline replay passed. The same run IDs then continued into the current daily batch; the live second-worker attempt correctly returned `busy` without dispatching a request.

The main worker continues until the frozen daily cap, a classified stop, or full completion. A read-only audit is queued behind its worker lock to refresh coverage when this invocation releases the lock. A daily continuation in this chat is active under automation ID `complete-phase-6-daily-batches`, at **1:35 p.m. Asia/Calcutta time**. This time is after Pacific midnight in both daylight-saving and standard time. Each continuation preserves the ledger/state, observes the 450-per-day/3-RPM controls, audits the resulting batch, and pauses itself on completion or an actionable failure. It does not start Phase 7 or change scientific settings.

The local machine must be powered on, the desktop app running, and the project accessible for scheduled local work. See the [official scheduled-task documentation](https://learn.chatgpt.com/docs/automations?surface=app). If a scheduled time is missed, the same live command can resume from the saved checkpoint; quotas and attempt limits remain enforced.

The frozen main allocation is 2,400 first attempts plus 100 extras, within the original 3,000 cumulative ceiling. Pilot-end consumption was 341, so at most 2,841 total are planned even if the entire main allowance is consumed. Cache savings and unused pilot units are not reassigned.

## Preservation and scientific boundary

All original scientific and earlier executor/analysis sources are unchanged. The original seven Phase 4 result hashes, frozen Phase 5 report/protocol hashes, and metadata of all seven retained access files match their baselines; see [phase6_preservation.json](phase6_preservation.json). The Gemini key and Colab access were retained. No model switch, policy tuning, evaluation-result selection, or earlier-phase report rewrite occurred.

No main success rates or MAE comparisons were inspected to decide how to proceed. The task remains operationally incomplete until all 24 runs reach 100 committed episodes and `scripts/verify_phase6.py --require-complete` passes. Any quota or terminal stop retains an explicit report of missing coverage; partial survivors are not presented as a completed matched comparison.
