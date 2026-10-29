# Phase 5 execution and freeze decision

This implements the development pilot from the agreed implementation plan. The user authorized completing Phase 5 after the reasoning-enabled Phase 4 recovery passed. The selected model and scientific code are unchanged: Gemini 3.5 Flash-Lite, medium thinking, temperature 0, 8,192 generation tokens, 60-second timeout, six-dimensional linear task, 24 initial memories, six retrieved demonstrations, five corrupt stored outputs, tolerance 1, and fixed policy parameters.

## Preserved pilot state and schedule

The eight existing runs retain their IDs, checkpoints, manifests, source hashes, and exact-response cache. The initial eight committed predictions are part of the 400-step pilot. New orchestration lives in scripts/ so the frozen umem modules are not modified to resume the study. Before continuation the command verifies every frozen scientific source hash against runs/pilot-plan.json. A separate write-once runs/phase5-execution.json records the executor hashes, allocation, controls, schedule, and gates. Its canonical record is also saved in the ledger's phase5_protocol table.

Run four policies—similarity, history deletion, utility-UCB, and reversible retrieval—on fresh development-002 and development-003, 50 sequential queries each. The predetermined feedback-flip masks contain ten flips in each stream. Exact targets remain in the evaluator. Continue by balanced prefixes: every run reaches step n before any run reaches n+1, with deterministic rotations of policy order and stream order. One sequential worker owns dispatch and every episode uses the existing durable runner transaction, single-writer lock, one-use provider ticket, bounded retry, and cache rules. Only operational completeness, errors, hashes, and budgets are monitored during execution; policies and task parameters are not tuned.

## Allocation and controls

The original Phase 4 used 32 of its 40 reserved planning units. Explicitly reassign the unused eight planning units to small exact-feedback controls. This changes no recorded attempt or hard ceiling:

| Item | Maximum requests |
|---|---:|
| Phase 4 actually consumed | 32 |
| Normal pilot predictions, including initiation | 400 |
| Additional control first attempts | 28 |
| Shared extra physical attempts | 40 |
| Cumulative maximum | 500 |

The 28 control allowance covers 12 no-memory/clean calls and at most 16 exact-feedback policy steps. Corrupted-memory reference prompts for the clean diagnostic reuse matching similarity-pilot responses; they do not allocate more calls. Any further exact cache matches reduce physical consumption. Savings stay unused. Reservations and ambiguous calls are never refunded.

The additional diagnostic uses the first three queries in each pilot stream, fixed before continuing. Query IDs, exact prompt bytes, and evaluator-only targets are in the frozen execution JSON. Compare no memory, clean memories, and the original corrupted contexts. These outputs never update pilot policy state.

The exact-feedback control runs utility-UCB and the reversible controller for the first four queries of each pilot stream, independently initialized, with all feedback flips disabled. It uses separate run IDs and policy state. It is only eight predictions per policy, so it checks a limited non-degradation condition; it cannot establish exact-feedback superiority or broad robustness. The main study retains the full exact-feedback comparison.

An allocation guard wraps the existing ledger reservation method without changing recorded attempts or the frozen runner. It atomically enforces 400 normal first attempts, 28 control first attempts, and 40 shared extra attempts across run IDs and restarts, in addition to the original cumulative 500/3,000 caps. Each episode/control has at most three physical attempts. Completed invalid answers are task failures and are not repaired through another generation call. Other account activity can consume shared quota; quota pauses retain checkpoints. Configured local limits remain 3 RPM, 12,000 bounded input TPM, and 450 RPD.

## Offline verification and metrics

After execution, replay each policy from its public initial bank using stored observed feedback. Re-render and compare every selection and prompt, recompute each numeric score and designated feedback flip, compare policy events, and verify the final saved state. The exact-feedback controls must show zero disagreement with true feedback; noisy streams must show their predetermined ten flips. No API calls are used for replay.

Report per stream and policy: true and observed success, valid-output MAE, corrupted-example exposure, cached predictions, per-memory exposure counts, normalized exposure entropy, Gini coefficient, top-six exposure share, counts of suppression/deletion/reconsideration/restoration/floor guards, correct-memory suppression/deletion, relevant suppressed-memory opportunities, and restoration delay. Unrestored suppressions are censored rather than recorded as successful recovery. Corrupted or correct labels do not establish individual causal harm or usefulness; assigning a task's outcome to six examples remains associational credit assignment.

Token totals count each physical pilot attempt once. Missing response counters remain unknown. Report parsing coverage, physical attempts, shared extra attempts, latency, and cumulative consumption. Two streams are the independent units; the pilot does not support significance or publication-level superiority claims.

## Prespecified freeze gates

These operational margins were fixed in the execution protocol before the remaining pilot results were inspected:

- All 400 normal steps, all 16 exact-control steps, and all 18 logical memory-control predictions are present.
- Offline replay matches selections, scores, feedback, events and final states, with at least 95% valid numeric normal-pilot predictions.
- In the six-query memory diagnostic, clean MAE improves over no memory by at least 0.25, and absolute corrupted-versus-clean MAE differs by at least 0.25.
- In each reversible run at least 12 of 24 memories have four or more exposures. Across the two runs there is at least one suppression and two actual reconsideration exposures. No transitions is not treated as mechanism success.
- Reversible-minus-UCB noisy success is at least -0.05 on average across streams, and at least -0.10 in each stream.
- In the tiny exact-feedback control, reversible-minus-UCB success is at least -0.125 on average across streams (one of eight predictions). This coarse gate is weak evidence and must be reported as such.
- All allocation and cumulative request caps hold.

Passing these gates supports an exploratory main comparison, not a claim that the controller is better than UCB. If the controller is worse or its mechanism is not exercised sufficiently, report the blocked/inconclusive result, retain UCB as the simpler engineering option, and avoid spending main-study requests. Do not change thresholds after viewing pilot outcomes.

## Deliverables and conditional freeze

reports/pilot.md and reports/phase5_verification.json contain results, replay checks, coverage, metrics and interpretation. Static plots show per-stream success and eligibility trajectories. reports/protocol_freeze.json records either explicit blockers or a self-contained frozen model/settings/method/analysis plan. Only a passing decision permits generation of three new, sealed 100-query evaluation bundles. Generation produces manifests and private truth sidecars; it performs no final-evaluation inference or performance diagnostic.

The main frozen design remains four policies × three independent streams × 100 queries × two feedback conditions = 2,400 normal predictions. The primary contrast is controller minus UCB true success under noisy feedback. Exact-feedback and interaction contrasts are secondary. Analysis uses matched stream differences and exploratory stream-level uncertainty; no individual task is treated as an independent adaptive sample. Invalid completed text counts as failure, while infrastructure losses remain incomplete until bounded recovery; unmatched survivors cannot establish a full comparison.

```bash
.venv/bin/python scripts/run_phase5.py            # preflight/freeze, no requests
.venv/bin/python scripts/run_phase5.py --live     # complete/resume pilot and controls
.venv/bin/python scripts/analyze_phase5.py --freeze  # offline audit and conditional freeze
```

Retain the canonical SQLite ledger, frozen plans, exact source/dependency versions, and sealed public/private stream files. No secret, SSH state, billing setting, or model is changed by this phase.
