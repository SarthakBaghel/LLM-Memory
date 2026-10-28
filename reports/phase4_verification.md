# Phase 4 implementation and verification

**Verified:** 28 October 2026, Asia/Kolkata.  
**Implementation:** Complete.  
**Live feasibility check:** Complete; access and parsing passed, useful clean-memory signal failed.  
**Decision:** Stop live experimentation; do not begin Phase 5.

The local CPU, retained free-tier key, and Gemini `gemini-3.5-flash-lite` were sufficient to execute the diagnostic. No Colab worker, GPU, paid service, account upgrade, or model training was needed. Authenticated AI Studio showed free-tier limits of 15 RPM, 250,000 input TPM, and 500 RPD for the project matched to the retained key's masked identifier. These limits do not establish current remaining quota or maximum sustainable throughput. Evidence is in [phase4_quota_evidence.json](phase4_quota_evidence.json); no full key or account email is recorded there.

The check used three arithmetic prompts and the first six sealed development queries, each evaluated with no memory, clean demonstrations, and corrupted demonstrations. Queries and selected IDs matched across conditions, condition order rotated, and all request prompts and the quantitative feasibility rule were frozen before dispatch. No evaluation streams were generated or inspected.

| Condition | Successes at tolerance 1 | Mean absolute error |
|---|---:|---:|
| No memory | 0/6 | 3.594980 |
| Clean demonstrations | 1/6 | 3.595040 |
| Corrupted demonstrations | 1/6 | 4.182879 |

All 21 HTTP inference responses contained valid numeric outputs, and all three basic checks were correct. Corrupted examples changed MAE by approximately 0.588 versus clean examples. Clean examples, however, did not improve MAE over no memory; their one additional threshold success is insufficient to establish a useful task signal. The prespecified clean-improvement threshold was 0.25 MAE units. This failed scientific gate is not a claim that the controller has been tested or that a different development task cannot work.

No tolerance adjustment was applied: the frozen rule allowed a single rescore only if every condition was entirely at floor or entirely at ceiling, and that trigger did not occur. No model, seed, prompt, or task search followed the failed comparison. Two query pairs had identical clean/corrupted prompt bytes because their retrieved examples contained no corruptions; their separate predictions also show generation variability at temperature zero. This tiny diagnostic cannot establish significance or a causal corruption effect.

The provider reported 6,432 input tokens, 227 output tokens, and 6,659 total tokens. Thinking-token counters were absent in all 21 responses and remain unknown. Median latency was approximately 1.36 seconds. Overall observed dispatch rate was approximately 2.43/minute across an 8.24-minute span, including initial one-per-minute pacing and the restart to verified five-per-minute controls. Scheduling changes were logged after five saved calls, with the scientific plan unchanged.

## Engineering checks

- **207 offline tests passed**, including all earlier-phase regressions. New coverage includes fixed matched prompts, one-use SDK dispatch, sanitized structured quota failures, permanent request charges, model fallback restrictions, persisted reservations, ambiguous-call handling, quota scheduling changes, exact decimal scoring, report-only operation, and feasibility gates.
- A production completed-run replay was executed with DNS/network access and credential reads explicitly blocked. It succeeded with **zero new requests**; the ledger stayed at 21 reserved and 21 dispatched.
- The live worker was interrupted between requests after five saved responses, then resumed without repeating any of them. All 21 final attempts are `succeeded`; none are pending or ambiguous.
- Both existing 50-query development bundles passed seal verification and exact regeneration.
- Retained Gemini key, Colab token/session/SSH files, and access helper scripts matched their original size, modification time, and permissions. None were replaced or modified.

Request accounting: **21/40** through Phase 4, **21/500** through the pilot, and **21/3,000** overall. Remaining allowances are 19, 479, and 2,979, respectively. No Phase 5 requests have been made. The shared database and frozen design must be retained; deleting them would invalidate accounting and reproducibility.

The next scientific step is a documented development-task repair that produces a useful clean-memory signal within the remaining Phase 4 allowance. It must precede the four-policy pilot. The failed gate does not justify spending the pilot or main-study allocation, selecting favorable evaluation seeds, or enabling billing.

## Artifacts and reproduction

- [feasibility.md](feasibility.md): full live findings, parsing examples, gate decision, token accounting, and attempt list.
- [phase4_verification.json](phase4_verification.json): machine-readable predictions, targets, per-query errors, conditions, usage, scheduling history, and source hashes at report generation.
- [phase4_checks.json](phase4_checks.json): production restart, metadata preservation, budget, and stream-integrity checks.
- [phase4_tests.xml](phase4_tests.xml): offline test results.
- [Feasibility specification](../docs/feasibility_specification.md): exact controls, gates, recovery, and quota handling.

```bash
.venv/bin/python scripts/check_feasibility.py
.venv/bin/python -m pytest -q
.venv/bin/python scripts/check_feasibility.py --live --report-only
```

The last command analyzes stored results and does not read the key or send requests. `configs/phase0.json` retains its offline defaults; `configs/quotas.local.json` stores verified local quota metadata, while `runs/feasibility-plan.json` and the canonical `runs/experiment-ledger.sqlite3` retain the frozen design and execution state.
