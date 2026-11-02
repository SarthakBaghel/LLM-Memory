# U-Mem: final report

## Question and scope

Does reversible, evidence-sensitive memory suppression improve sequential numerical prediction under imperfect feedback relative to utility-UCB retrieval? This is a scaled RegAgent-inspired six-dimensional synthetic reconstruction, not a reproduction of published scores or a general-agent robustness result. The [memory-management study](https://arxiv.org/abs/2505.16067v2) motivates experience-quality/deletion questions. [RetroAgent / SimUtil-UCB](https://arxiv.org/abs/2603.08561v6) motivates relevance/utility/exploration retrieval; its RL training and published benchmark scores are not reproduced.

The frozen design is four policies × three independent streams × exact/noisy feedback × 100 tasks = **2,400 committed predictions**. Each bank has 24 memories, five corrupted outputs, and six demonstrations per task. Noisy feedback flips 20 of 100 outcomes. Gemini 3.5 Flash-Lite, medium thinking, temperature 0, 8,192 output tokens, and the frozen policy parameters remain unchanged. Clean-memory feasibility and parameter choices used development data before the main freeze.

Reversible retrieval combines bounded smoothed utility, conservative suppression with a six-entry active floor, and fresh-evidence reconsideration/restoration in ordinary prompt slots. It is compared with similarity, irreversible history deletion, and utility-UCB. Shared task outcomes are associational evidence for all selected memories, not calibrated causal confidence.

## Primary paired comparison

Positive values favor reversible retrieval. The independent units are the three matched streams, not the 100 adaptive tasks. The primary denominator is all 100 tasks per run; invalid text remains failure.

| Contrast (percentage points) | Stream 000 | Stream 001 | Stream 002 | Mean | Exploratory 95% bootstrap interval |
|---|---:|---:|---:|---:|---|
| primary_noisy | -6.00 | -2.00 | -7.00 | -5.00 | [-7.00, -2.00] |
| secondary_exact | -14.00 | -9.00 | -3.00 | -8.67 | [-14.00, -3.00] |
| secondary_noise_interaction | 8.00 | 7.00 | -4.00 | 3.67 | [-4.00, 8.00] |

The predeclared bootstrap uses 10,000 paired-stream resamples, seed 777, percentile endpoints. With **n=3**, its support and coverage are weak. It is exploratory, not a significance test, power claim, or strong precision statement. Exact-feedback and noise-interaction contrasts are secondary; interaction is noisy minus exact within stream.

## Success and numeric error

| Feedback | Policy | Successes / 300 | Valid / 300 | Invalid | Pooled valid MAE | Median error |
|---|---|---:|---:|---:|---:|---:|
| exact | similarity | 134 | 299 | 1 | 1.5706 | 1.1433 |
| exact | history_delete | 69 | 300 | 0 | 2.5111 | 2.0161 |
| exact | utility_ucb | 132 | 300 | 0 | 1.4741 | 1.1497 |
| exact | reversible | 106 | 298 | 2 | 1.8953 | 1.5084 |
| noisy | similarity | 134 | 299 | 1 | 1.5706 | 1.1433 |
| noisy | history_delete | 93 | 300 | 0 | 2.2827 | 1.8212 |
| noisy | utility_ucb | 127 | 300 | 0 | 1.5594 | 1.2171 |
| noisy | reversible | 112 | 300 | 0 | 1.7679 | 1.4623 |

On the primary noisy condition, reversible achieved **112/300 (37.33%)**, versus **127/300 (42.33%)** for utility-UCB. The paired mean difference is **-5.00 percentage points**. Under exact feedback, the corresponding rates are 35.33% and 44.00% (secondary contrast).

MAE/median exclude invalid numerical outputs; success includes them as failures. Every per-stream result and denominator is retained in `main_results.csv`. Group errors pool valid predictions, whereas trajectories show mean stream curves descriptively.

![Success and error](figures/phase7_summary.png)
![All stream effects](figures/phase7_paired.png)
![Descriptive trajectories](figures/phase7_trajectories.png)

## Memory-state evidence

| Feedback | Stream | Policy | Correct IDs suppressed / 19 | Correct IDs deleted / 19 | Suppression episodes | Restored | Censored | Probation slots / eligible scheduled tasks |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| exact | 000 | history_delete | 0 | 14 | 0 | 0 | 0 | 0 / 0 |
| exact | 000 | reversible | 13 | 0 | 19 | 1 | 18 | 18 / 18 |
| noisy | 000 | history_delete | 0 | 15 | 0 | 0 | 0 | 0 / 0 |
| noisy | 000 | reversible | 8 | 0 | 10 | 1 | 9 | 19 / 19 |
| exact | 001 | history_delete | 0 | 15 | 0 | 0 | 0 | 0 / 0 |
| exact | 001 | reversible | 10 | 0 | 12 | 0 | 12 | 15 / 15 |
| noisy | 001 | history_delete | 0 | 13 | 0 | 0 | 0 | 0 / 0 |
| noisy | 001 | reversible | 3 | 0 | 3 | 1 | 2 | 13 / 13 |
| exact | 002 | history_delete | 0 | 15 | 0 | 0 | 0 | 0 / 0 |
| exact | 002 | reversible | 12 | 0 | 14 | 1 | 13 | 18 / 18 |
| noisy | 002 | history_delete | 0 | 16 | 0 | 0 | 0 | 0 / 0 |
| noisy | 002 | reversible | 16 | 0 | 18 | 0 | 18 | 15 / 15 |

The reversible runs contain **76 suppression episodes**, of which **4 were restored** and **72 remain censored**. Correct stored outputs were suppressed for an average 47.37% of originally correct entries under noisy feedback and 61.40% under exact feedback. These state transitions show that the mechanism operated; they do not establish that restoration improved predictions or that a suppressed entry caused a failure.

Relevant opportunities use the original bank's top-12 similarity order before eligibility changes. Suppression begins after its triggering task. Restoration intervals count subsequent relevant opportunities, including the restoration task; zero-opportunity and unrestored episodes remain right-censored. `restoration.csv` retains every interval, and `events.csv` retains suppression/reconsideration/restoration/deletion/floor events. Correct-entry deletion and suppressed-opportunity fractions are separate columns in the run table. A drop in corrupted exposure, or suppression of a correct entry, alone does not establish a task benefit or causal harm.

![Exposure and suppression](figures/phase7_memory.png)
![Recovery and censoring](figures/phase7_restoration.png)

## Requests, tokens, and runtime

Each physical attempt is counted once by its owning run. Cached logical uses do not duplicate token charges. The four recovery responses were generated once, persisted, and committed; they remain charged physical attempts. The audited runner does not mark those own-response recovery commits as cache hits. Unknown token/latency fields, including lost responses, remain unknown. Known token sums are lower bounds. Provider latency is distinct from reservation-to-terminal wall time, which includes sleep and interruptions.

| Stage | All charged attempts | Succeeded | Ambiguous | Failed | Other states | Known total tokens | Attempts with unknown tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| feasibility | 32 | 30 | 0 | 2 | 0 | 31727 | 2 |
| main | 1603 | 1559 | 42 | 2 | 0 | 6313384 | 44 |
| pilot | 309 | 308 | 0 | 1 | 0 | 1210395 | 1 |

`attempts.csv` retains all stages' attempts with aliased references, model, status/error category, timestamps, token fields, provider latency and wall time. `resources.json` retains known sums, missingness, median/p95 latency and counts. All 24 main runs completed; no unmatched or stopped run is omitted. Four narrowly authorized fourth attempts followed three charged timeouts each; every other episode retained three attempts, no fifth was permitted, and all charges remain in the original ledger.

The main stage used **1603 physical attempts**, with **1559 saved responses**. Recorded cache-hit flags total **841**: **0** are same-run response replays and **841** reuse another run's exact response. Same-run replay flags must not be counted as avoided physical attempts.

## Recommendation and limits

Simplify: retain utility-UCB as the practical default. The primary comparison does not show a consistent advantage for the more complex reversible controller; further validation would require a separate extension decision.

Similarity achieved 44.67% success under noisy feedback and remains an important simple reference. The primary contrast against UCB does not establish that UCB is globally best. No extra inference or post-result parameter change is used to reverse the observed result.

- Only three independent streams; exploratory intervals have weak coverage.
- Adaptive tasks and reused responses are not independent replications.
- Stored correctness and co-retrieval outcomes do not establish individual causal memory harm.
- Main experiment has fixed corrupted memory banks; no full crossed memory-quality study or new ablation.
- Public replay normalizes numeric outputs/error classes, not raw HTTP records; original ledger remains private.
- Four separately authorized fourth attempts followed charged timeouts; all deviations remain recorded.

## Reproduction

`phase7_reproducibility.tar.gz` includes allowlisted code, pinned requirements, public configurations/manifests, normalized synthetic predictions/error categories, and checksummed expected artifacts. It excludes credentials, local quota records, the ledger, raw response caches and evaluator sidecars. `scripts/replay_phase7.py --input data/phase7_input.json --out regenerated` regenerates evaluator truth from frozen seeds, replays all selections/scores/events/final states, and recreates these artifacts offline. Invalid free text is replaced only by a canonical member of the same parser-error category; original private response records were checked by the complete Phase 6 audit. Public hashes detect changes but do not independently authenticate an unavailable original API service.

The separate Phase 7 verification report records extraction/replay, artifact checksum comparisons, the fresh-environment/mock restart check, and zero new production attempts. No additional inference, method tuning, ablation or Phase 8 experiment is part of Phase 7.
