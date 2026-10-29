# Phase 4 recovery verification

**Verified:** 28 October 2026, Asia/Kolkata.  
**Result:** Recovery feasibility gate passed for Gemini 3.5 Flash-Lite with medium thinking.  
**Next stage:** Four-policy pilot initiated; full pilot remains incomplete.

The user authorized one separately frozen recovery protocol after the original failed check. The original seven result/protocol artifacts were preserved byte for byte and checked against SHA-256 hashes. No original outcome, success tolerance, seed, or prompt was edited to obtain a passing result.

## Live findings

Both candidates were assigned the same three fixed queries from development-001, with no-memory, clean-memory, and corrupted-memory conditions. All retrieved corrupted contexts contained damaged examples: counts 1, 2, and 2. The mapping remained six-dimensional, with six demonstrations, 24 bank entries, five corrupted entries, and success tolerance 1. Thinking settings were medium for `gemini-3.5-flash-lite` and high/enabled for `gemma-4-31b-it`, with temperature 0, 8,192 maximum generation tokens including thinking, and a 60-second timeout.

| Gemini condition | Valid outputs | Successes | Mean absolute error |
|---|---:|---:|---:|
| No memory | 3/3 | 1/3 | 1.425508 |
| Clean memories | 3/3 | 2/3 | 0.556636 |
| Corrupted memories | 3/3 | 2/3 | 0.983792 |

Gemini passed every registered gate. Clean-memory MAE improved by **0.868871**, above the required 0.25; corrupted-versus-clean MAE differed by **0.427155**, also above 0.25. Numeric parsing was **9/9**, the conditions were not uniformly at floor/ceiling, no response was truncated, and usage and latency stayed within controls. Median latency was approximately **22.1 seconds**. The provider reported **25,068 total tokens**, including **21,819 thinking tokens**, **3,178 input tokens**, and **71 visible output tokens** across nine calls.

Gemma returned **HTTP 500** on its first task request and **HTTP 503** on its only allowed retry. The runner then stopped that candidate. Its two attempts remain charged; token usage remains unknown. There are **no Gemma task predictions**, so this run cannot establish that Gemini is more accurate or that Gemma would fail the mathematical task. Larger advertised quotas did not produce usable access during this bounded check.

The complete recovery therefore consumed **11 physical attempts**, rather than all 18 normal calls: nine successful Gemini predictions plus two failed Gemma attempts. It used the single shared failure-retry allowance and did not send the remaining Gemma tasks after the operational stop. No separate model-listing, access, numeric-repair, grounding, or tool calls were made.

This is a three-query development feasibility screen. It does not establish significance or identify why the initial check failed. Recovery changed the development stream as well as reasoning/generation settings, so the improvement cannot be causally attributed to additional thinking alone. It is sufficient under the registered engineering gates to start the development pilot; it does not justify final evaluation yet.

## Implementation and verification

- Added explicit Gemini/Gemma model validation, supported thinking-level controls, mutually exclusive legacy thinking budgets, and cache fingerprints that include explicit levels while preserving legacy fingerprints when the optional control is absent.
- Exercised the installed SDK with mocked HTTP to verify both model URLs, actual serialized reasoning controls, output caps, visible-text extraction, and one HTTP request per dispatch ticket.
- Added a write-once recovery protocol, unchanged-source checks through frozen hashes, shared persistent retry accounting, global request caps, candidate stops, conservative pacing, and crash/resume behavior.
- **230 offline tests passed**, including all earlier-phase regressions. New tests cover the recovery and the gate-checked eight-run pilot initiation.
- Original reports/protocol hashes and retained key/Colab file metadata remained unchanged. No credential value was displayed or included in arguments, logs, reports, or manifests.
- No final evaluation streams were generated or opened. The original 6-D development streams remain unchanged; fresh 6-D development-002/003 streams were generated only after the recovery gate passed.

## Pilot initiation

The passing Gemini settings are recorded in `configs/pilot.json` and `configs/pilot-runtime.json`. The pilot has four policies—similarity, history deletion, utility-UCB, and reversible retrieval—on two fresh 50-query streams. This plans **400 prediction steps** under the unchanged **500 cumulative request ceiling**.

The authorized initiation committed the first prediction in each of the eight independent policy/stream runs: **8/400 steps completed**. Initial contexts matched across policies within each stream, so only **two physical API requests** were needed; six steps referenced those exact cached responses. Both distinct startup predictions parsed, finished normally, and succeeded against exact targets. No policy superiority conclusion is possible from this prefix.

Each run has its own durable policy state and response reference. Replaying all eight completed prefixes with network/DNS, provider generation, and credential reads explicitly blocked added **zero requests**. The pilot is resumable and remains partial; it has not passed the Phase 5 freeze gate.

| Allocation | Consumed |
|---|---:|
| Original Phase 4 | 21 |
| Recovery Phase 4 | 11 |
| **Total Phase 4** | **32/40** |
| Pilot initiation | 2 |
| **Current cumulative usage** | **34/500 through pilot; 34/3,000 overall** |

There are **2,966 global request units remaining** and **466 remaining through the pilot ceiling**. Shared ledger states are 32 succeeded and two failed, with no pending or ambiguous attempts. Credentials and billing were unchanged.

## Artifacts and continuation

- [Frozen recovery protocol](../docs/phase4_recovery_protocol.md).
- [Recovery results](phase4_recovery.md) and [machine-readable results](phase4_recovery.json).
- [Quota evidence](phase4_recovery_quota_evidence.json), [preservation/restart checks](phase4_recovery_checks.json), and [test results](phase4_recovery_tests.xml).
- [Pilot initiation state](phase5_start.json).
- Original failed [feasibility report](feasibility.md), retained as a separate historical result.

Offline replay and verification:

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/recover_phase4.py --report-only
```

To continue the existing eight pilot runs, increase their target prefix:

```bash
.venv/bin/python scripts/start_pilot.py --live --steps 50
```

That continuation is the remaining Phase 5 workload, not a completed result of this recovery. Keep the canonical ledger, frozen pilot plan, matching source/dependencies, and sealed stream sidecars together; source/settings changes cannot silently resume the existing run identities. The current settings use local ceilings of 3 RPM, 12,000 bounded input TPM, and 450 RPD, below the verified free-tier account limits; the shared 500/3,000 request ceilings still apply. No background worker or scheduled continuation was left running.
