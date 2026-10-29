# Phase 5 verification

Verified 29 October 2026. **Phase 5 is complete and all predeclared engineering gates passed.** The exploratory main protocol is frozen in [protocol_freeze.json](protocol_freeze.json). Phase 6 inference has not started.

## Implemented and executed

- A resumable, balanced continuation of the original eight pilot runs: four policies × two independent development streams × 50 tasks = 400 predictions. Existing IDs, first-step records, model settings, checkpoints, cache, and scientific source hashes were preserved.
- Independently initialized exact-feedback controls for utility-UCB and reversible retrieval: two streams × four queries × two policies = 16 steps.
- The first three queries per development stream under no memory, clean memory, and original corrupted memory: 18 logical diagnostic records. Corrupted contexts match similarity-pilot requests. Evaluator targets never enter policy updates or provider requests.
- A persisted, write-once execution protocol and cumulative allocation guard; offline audit of all selections, prompt bytes, request fingerprints, scores, designated feedback flips, policy events, and final states; reports and standalone plots; conditional main-protocol freeze.

Executor: `scripts/run_phase5.py` and `scripts/phase5_support.py`. Offline audit/report/freezer: `scripts/analyze_phase5.py`. Details and gates were recorded before live continuation in [phase5_protocol.md](../docs/phase5_protocol.md) and ignored `runs/phase5-execution.json`, whose canonical copy is retained in SQLite.

Model: `gemini-3.5-flash-lite`, medium thinking, temperature 0, 8,192 output-token cap, 60-second timeout. The six-dimensional task, six demonstrations, tolerance 1, bank of 24 with five corrupted outputs, policy parameters, and ten feedback flips per 50-query stream were unchanged.

## Pilot outcome

| Policy | Stream 002 successes / 50 | Stream 003 successes / 50 | Pooled successes / 100 |
|---|---:|---:|---:|
| Similarity | 18 | 17 | 35 |
| History deletion | 15 | 10 | 25 |
| Utility-UCB | 19 | 14 | 33 |
| Reversible | 19 | 15 | 34 |

Reversible-minus-UCB success differences are 0 and +0.02, averaging +0.01. All 400 normal outputs parsed. Offline replay found no integrity mismatches. Every normal run has exactly ten true/observed-feedback disagreements, and every exact-feedback control has zero. All 24 memories reached at least four exposures in each reversible run.

Reversible retrieval produced three suppressions and five actual reconsiderations, but **no restorations**. Two suppressions involved memories with correct stored outputs; the other involved a corrupted output. Their unrecovered episodes remain censored after 16, 10, and 4 relevant opportunities. Thus the pilot exercises suppression/reconsideration but does not demonstrate successful recovery or accurate causal blame assignment. The two correct-output entries illustrate the limitations of assigning one co-retrieved task outcome to six memories. History deletion reached the six-entry floor in both streams, deleting 18 entries per stream.

The reversible/UCB contexts were identical on 42% of steps in each stream and shared about 88% of selected IDs on average. The methods are related, but their contexts were not uniformly identical. Similarity achieved the highest pooled binary success here. Two development streams and a one-success advantage over UCB do not establish superiority, statistical significance, or general robustness.

## Fixed memory diagnostic and exact-feedback control

| Condition | Valid outputs | Successes | Mean absolute error |
|---|---:|---:|---:|
| No memory | 6/6 | 4/6 | 1.285957 |
| Clean memory | 6/6 | 3/6 | 0.944430 |
| Corrupted memory | 6/6 | 3/6 | 1.199760 |

Clean-memory MAE improves by **0.341527**, exceeding the 0.25 gate. Corrupted-minus-clean MAE is **0.255331**, just above the 0.25 gate. Binary success did not improve with clean memory on these six queries. This is a small, fragile MAE feasibility result, not a general memory-benefit claim. No diagnostic label updates a pilot policy.

The small exact-feedback controls have reversible-minus-UCB success differences of 0 and 0. All 16 predictions reused matching saved responses; cache identity was audited. This valid reuse and four-query prefix provide weak non-degradation evidence and do not establish a feedback-noise interaction. The full exact-feedback comparison remains in the main design.

## Verification and accounting

- **242 tests passed**, including complete offline mock execution, restart/cache reuse, bounded failures, allocation caps, score-tamper detection, partial/noncompetitive freeze rejection, immutable successful freeze, and plot generation. Network and DNS are blocked during tests. See [phase5_tests.xml](phase5_tests.xml).
- The full real pilot and controls replay offline without credentials or network. Source hashes match the original frozen pilot and executor; both development bundles regenerate exactly. No policy or task parameter was tuned after inspecting pilot outcomes.
- The final analyzer writes [pilot.md](pilot.md), [phase5_verification.json](phase5_verification.json), [success curves](phase5_success.png), and [eligibility trajectories](phase5_eligibility.png). Both figures were visually inspected.
- **341 cumulative physical requests**: 32 feasibility and 309 pilot/control attempts. The latter comprise 297 normal first attempts, 11 control first attempts, and one extra attempt following a transient failure. All 341 reservations were dispatched; none remain unresolved. Through Phase 5, 307 additional requests were used beyond the saved 34-request initiation.
- The persisted maximum remains 500 through the pilot and 3,000 globally. The explicit planning allocation is 32 + 400 + 28 + 40 = 500; actual usage is below every subcap. Cache savings remain unused. There are 2,659 global request units remaining.
- Median successful pilot/control response latency was about 18.1 seconds. The continuation and controls took about 114 minutes at the fixed 3-RPM scheduling limit. Known physical-attempt token totals: 145,963 input, 3,437 output, 1,060,995 thinking, 1,210,395 total. The failed attempt has unknown token usage; these known sums are not complete billing totals.
- All seven original Phase 4 result hashes match. Metadata of all seven retained access files, including Gemini/Colab access, is unchanged; secret contents were not printed. See [phase5_integrity.json](phase5_integrity.json).

## Frozen next experiment

Three fresh sealed evaluation bundles contain 100 queries each, separate from development data. Their creation verifies regeneration and seals only; no final predictions, fitting, method selection, or performance diagnostics are performed. The frozen main design is four policies × three independent streams × 100 queries × exact/noisy feedback = 2,400 normal predictions. The primary contrast is reversible-minus-UCB true success under 20% flipped feedback; exact feedback and the noise interaction are secondary. Invalid completed outputs count as failures; transport errors are charged and do not update policy state. Analysis uses paired stream differences with explicit disclosure of only three independent streams.

The [frozen JSON](protocol_freeze.json) records model, decoding, dependencies, scientific/executor/analysis source hashes, formulas and thresholds, task generator, data seals, seeds, scheduling, retry/missing-data rules, request caps, analysis units, and parameter-selection history. A different frozen protocol cannot silently overwrite it. **Phase 6 is the next authorized implementation stage when requested; this phase performs no main-study inference.**

Reproduce the offline audit and confirm the same freeze without additional requests:

```bash
.venv/bin/python scripts/run_phase5.py
.venv/bin/python scripts/analyze_phase5.py --freeze
.venv/bin/python -m pytest -q --junitxml=reports/phase5_tests.xml
```

Retain the ignored canonical ledger, frozen plans, checkpoints, response cache, and evaluator sidecars with the public manifests. Do not delete them to restart the experiment.
