# U-Mem | Evidence for a paper on retrieval under noisy feedback

**Working title — Reversible memory suppression under noisy feedback in LLM regression tasks**

The strongest paper in this repository is a controlled study of a failed hypothesis. If a prediction made with six examples is wrong, which example should the agent stop retrieving? U-Mem gives all six the same feedback, waits for repeated evidence, and lets suppressed examples earn another chance. On three held-out streams, that strategy lost to utility with exploration every time. A later diagnostic found that even a perfectly clean context did not improve pooled model success.

This guide covers the public research record through commit `284ceb3` (4 November 2026), reviewed on 19 December 2026. The [original scope](../../PROJECT_SCOPE.md) describes intentions. The [frozen experiment](../../reports/protocol_freeze.json), [analysis definitions](../phase7_protocol.md), and completed results govern the paper. The last two studies below have separate questions and samples.

| Evidence | What actually ran | What it supports |
|---|---|---|
| [Main comparison](#main-results) | 4 policies × 2 feedback conditions × 3 streams × 100 steps | A paired estimate of performance under a fixed design |
| [Consistency filter and reader comparison](#can-a-cleaner-prompt-help) | 2 development streams × 50 queries × 2 retrieval rules, then offline solver replay | A diagnostic of what the selected examples contain and what each reader extracts |
| [Code repair](#why-the-code-repair-pilot-stopped) | 20 calibration pairs and 12 harder development pairs | Evidence of a ceiling in these fixtures. Held-out repair performance remains unknown |

**Writing aids** · [Draft abstract](#draft-abstract) · [Methods](#how-one-prediction-works) · [Policy rules](#how-the-policies-differ) · [Mechanism evidence](#what-happened-to-the-memories) · [Related work](#positioning-and-citations) · [Reproduction](#how-to-check-the-evidence) · [BibTeX](references.bib)

## Draft abstract

Retrieval policies often assign the outcome of a task to every example in its context. We studied whether temporary suppression and scheduled reconsideration improve this approach when feedback is unreliable. We evaluated four retrieval policies on three matched streams of sequential linear prediction tasks using Gemini 3.5 Flash-Lite. Each stream contained 24 fixed demonstrations, including five incorrect outputs. The model received six examples per prediction. We varied whether the policy received exact outcomes or 20 flipped outcomes per 100 tasks. Across 2,400 predictions, the prespecified noisy-feedback comparison favored utility with upper confidence bound exploration over reversible suppression by 5.0 percentage points (42.33% versus 37.33%). The reversible policy suppressed 27 of 57 correct entries in the noisy condition and restored eligibility in two of 31 suppression episodes by the end of the stream. In a separate development study, a consistency filter removed all 126 corrupted demonstration slots. Least-squares success rose from 41% to 100%, while model success changed from 37% to 35%. These exploratory findings distinguish three questions in memory evaluation. Can a policy identify unreliable examples, can it recover excluded entries, and can the model use the information that retrieval preserves?

## How one prediction works

Here, a memory is a stored numerical input and output. A **stream** is a new hidden mapping, a bank of examples, an ordered query sequence, and a feedback mask. A **run** gives one policy its own state on one stream in one feedback condition. A **reader** consumes a six-example prompt and predicts the query output. Learning occurs in the retrieval state. Model weights and bank contents stay fixed. The system adds no predictions to memory, performs no fine-tuning, and uses no learned embedding model.

1. **Generate a world.** Draw six coefficients independently from uniform `[−2, 2)`. For each input choose one center uniformly from {−0.5, 0, 0.5}, then draw six independent normal coordinates conditional on that center, each with standard deviation 1. Round the inputs to three decimals and reject duplicates across bank and queries. Compute the target `y = wᵀx` using those displayed coordinates and no intercept. There is no noise in query targets.
2. **Corrupt the bank once.** Sample five of 24 example IDs without replacement. Add either +3 or −3 to each selected output. This makes 20.83% of the bank incorrect. The other 19 outputs agree with the mapping. All eight runs within a main stream share that bank.
3. **Retrieve and present.** Select six eligible examples. Present them in descending cosine similarity, breaking ties by ascending ID, regardless of the policy's ranking score. Render stored outputs with 17 significant digits. The common prompt identifies a fixed linear mapping, warns that some examples may be inaccurate, and asks for one finite number. The model receives no eligibility labels, prior outcomes, hidden weights, corruption flags, or target.
4. **Score locally.** A valid response must contain a single finite number after trimming, with optional sign, decimal and exponent. The parser rejects responses longer than 256 characters and values outside its supported range. Decimal arithmetic applies the inclusive criterion `|prediction − y| ≤ 1`. Invalid completed answers count as failures and receive no repair call. Infrastructure failures leave policy state unchanged pending recovery.
5. **Return one bit.** Exact feedback equals true success. Noisy feedback inverts it at exactly 20 seeded positions per 100 queries. Every policy shares the flip positions within the stream, although their underlying answers can differ. Each of the six selected examples gets the same observed bit once. Unselected examples receive no outcome update. True success stays separate for evaluation.
6. **Advance once.** Commit the episode, retrieval state, and events. The next query sees the revised eligibility and evidence. Exact and noisy runs start from separate fresh states. An identical request can reuse a saved answer while applying its own feedback mask.

**Why shared credit matters.** Suppose the model predicts 3.2 for a target of 4.0. The absolute error is 0.8, so this is a true success. At a flipped position all six examples accrue a failure, even if every stored output is correct. Conversely, a wrong answer can reward all six. Even exact feedback identifies only the quality of the joint prediction. The example is illustrative.

The model was `gemini-3.5-flash-lite` with medium thinking, temperature 0, an 8,192-token generation cap including thinking, and a 60-second timeout. Temperature zero does not guarantee identical generations. The generator uses NumPy PCG64 with separate stream-specific random sequences. Base seeds for mapping, bank, queries, perturbations, feedback and policy are 101, 202, 303, 404, 505 and 606 respectively. The [seed derivation](../../umem/seeds.py) incorporates stream identity so evaluation-000 differs from development-000.

Implementation sources include the [generator](../../umem/benchmark.py), [distribution parameters](../../configs/benchmark.json), [retrieval order](../../umem/retrieval.py), [exact prompt](../../umem/prompts.py), [scoring code](../../umem/evaluator.py) and [evaluation manifests](../../manifests/evaluation/).

## How the policies differ

Let `S = (1 + cosine(query, memory)) / 2`, using 0.5 for a zero-vector comparison. For each memory let `s` and `f` count observed successes and failures in its current evidence period, `n = s + f`, and `N` be total completed exposures across the bank. With a Beta(1,1) prior the posterior mean is `μ = (1 + s) / (2 + n)`. The common utility score is `Q = S + 0.2(2μ − 1)`. Its adjustment stays within ±0.2. At initialization, utility is neutral and exploration is zero.

| Main policy | Selection and update rule |
|---|---|
| Similarity | Take the six highest S values. Feedback has no effect on ranking. |
| History deletion | Rank by S. Permanently exclude a selected entry once n ≥ 3 and s/n < 0.5. |
| Utility-UCB | Rank by `Q + 0.2 √[ln(1 + N) / max(n, 1)]`. The upper confidence bound bonus favors less exposed entries. All remain eligible. |
| Reversible | Rank active entries by Q. Apply the suppression, reconsideration and restoration procedure below. |

Rank up to 24 active candidates by score, then similarity, then ID. When several exclusions qualify, process lower empirical success first, then higher exposure, then ID. Both exclusion policies keep at least six active entries. Deletion changes eligibility permanently within that run. The underlying bank remains available for auditing.

**Suppression.** After an ordinary exposure, require at least four observations and `Pr(p < 0.5) ≥ 0.95` under Beta(1+s, 1+f). Four failures and no successes yield 31/32, enough to suppress if the floor permits. Here p concerns success associated with selection. Adaptive selection, shared outcomes and varying query difficulty undermine any interpretation as calibrated evidence of individual harm.

**Reconsideration.** On every fifth task, find suppressed entries in the original bank's 12 nearest neighbors. If any qualify, replace the lowest-ranked normal selection with the one tried least often since suppression. A deterministic seeded tie-break uses stream, ID and evidence period. Reorder the six for presentation. Testing a suppressed entry costs one ordinary slot, with no seventh example or extra request.

**Restoration.** Use only new probation outcomes for the restoration test. Require at least two and `Pr(p > 0.5) ≥ 0.8` under a fresh Beta(1,1) prior updated with those outcomes. Two successes give 7/8. Archive the old evidence, restore eligibility and restart the active counters. A restored item may be suppressed again.

The primary comparison changes **both the exploration strategy and eligibility rule**. It compares two complete policies. Plain utility, no memory and a switch disabling reconsideration exist in code, but none received a full main grid. The results cannot separate the contribution of each component. See the [policy specification](../policy_specification.md), [implementation](../../umem/policies/core.py), and [probability calculations](../../umem/policies/posterior.py).

## Main results

The experiment finished all 24 runs on 2 November 2026. The same 300 distinct query positions recur across eight policy-condition combinations. **Three independently generated streams provide the replication.** The 100 sequential decisions in each run are dependent, and identical inputs can share a model response across runs. Each stream contributes equally to the estimate.

For stream j and feedback condition c, compute `D(j,c) = 100 × (success rate of reversible − success rate of utility-UCB)` in percentage points (pp). The primary estimate is the mean of the three noisy D values. The secondary interaction subtracts exact D from noisy D within each stream. The [freeze](../../reports/protocol_freeze.json) specified this comparison before main inference. The detailed [analysis protocol](../phase7_protocol.md) was committed as `f8ebd7d` after collection and before computing results. Describe this sequence as an internal protocol freeze. There is no evidence here of an external preregistration.

| Contrast, pp | Stream 000 | Stream 001 | Stream 002 | Mean | Exploratory 95% interval |
|---|---:|---:|---:|---:|---:|
| Noisy, primary | −6 | −2 | −7 | **−5.00** | [−7, −2] |
| Exact, secondary | −14 | −9 | −3 | −8.67 | [−14, −3] |
| Noisy minus exact, secondary | +8 | +7 | −4 | +3.67 | [−4, +8] |

![Each dot represents one paired stream. All reversible-minus-UCB gaps are negative under noisy and exact feedback.](../../reports/figures/phase7_paired.png)

*Figure 1. Each panel shows all three stream differences. The dashed line marks the mean. Positive values in the first two panels favor reversible retrieval. The third panel asks how the gap changes with feedback noise.*

The percentile bootstrap drew three paired streams with replacement 10,000 times, seed 777. There are only 27 possible ordered draws of three streams, so additional resampling cannot provide new independent evidence. Report the individual effects alongside the intervals. An interval excluding zero here is weak evidence for generalization. The interaction varied in direction, and all three noisy effects remained negative.

### All policies and denominators

Each stream column gives true successes out of 100. The success percentage includes all 300 planned predictions per row. Mean absolute error (MAE) and median absolute error pool only the valid outputs in that row. Lower error is better. Each row contains 1,800 demonstration slots.

| Feedback | Policy | 000 | 001 | 002 | Total | Success | Valid | MAE | Median | Corrupted slots |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Noisy | Similarity | 46 | 43 | 45 | 134 | 44.67% | 299 | 1.5706 | 1.1433 | 355 (19.72%) |
| Noisy | History deletion | 29 | 41 | 23 | 93 | 31.00% | 300 | 2.2827 | 1.8212 | 494 (27.44%) |
| Noisy | Utility-UCB | 43 | 43 | 41 | 127 | 42.33% | 300 | 1.5594 | 1.2171 | 360 (20.00%) |
| Noisy | Reversible | 37 | 41 | 34 | 112 | 37.33% | 300 | 1.7679 | 1.4623 | 410 (22.78%) |
| Exact | Similarity | 46 | 43 | 45 | 134 | 44.67% | 299 | 1.5706 | 1.1433 | 355 (19.72%) |
| Exact | History deletion | 15 | 32 | 22 | 69 | 23.00% | 300 | 2.5111 | 2.0161 | 483 (26.83%) |
| Exact | Utility-UCB | 45 | 47 | 40 | 132 | 44.00% | 300 | 1.4741 | 1.1497 | 379 (21.06%) |
| Exact | Reversible | 31 | 38 | 37 | 106 | 35.33% | 298 | 1.8953 | 1.5084 | 350 (19.44%) |

**Interpretation.** Similarity achieved the highest observed success in both settings. Utility-UCB achieved the lowest MAE in both. The threshold metric treats a narrow miss and a large miss alike, so rankings can differ. Similarity ignores feedback, yielding the same choices and cached answers in both conditions. Treat this equality as a consistency check. The focus on UCB as the adaptive comparator was fixed before evaluation.

**Additional descriptive checks.** Under noisy feedback the two adaptive policies both solved 79 queries, reversible alone solved 33, UCB alone solved 48, and both missed 140. The resulting 15-success deficit explains the five-point gap. Observed positive feedback would have counted 128 successes for reversible and 133 for UCB, obscuring much of the true difference. Similarity also received 128 positive signals despite 134 true successes. Use held-out truth for performance. The policy-visible signal is unsuitable as a replacement endpoint.

Source tables include [per-run results](../../reports/main_results.csv), [group results](../../reports/group_results.csv), [paired differences](../../reports/paired_differences.csv), and [per-step outcomes](../../reports/phase7_results.json). The additional checks and memory breakdowns are descriptive summaries of saved records, computed by [evidence.py](evidence.py). They were not additional prespecified tests.

## What happened to the memories?

| Reversible policy measure | Noisy | Exact |
|---|---:|---:|
| Correct entries ever suppressed, distinct within each bank | 27/57 (47.37%) | 35/57 (61.40%) |
| Corrupted entries ever suppressed, same definition | 4/15 (26.67%) | 9/15 (60.00%) |
| Mean fraction of relevant correct-entry opportunities spent suppressed | 24.13% | 32.17% |
| Suppression episodes, including repeats | 31 | 45 |
| Probation slots used out of 60 scheduled tasks | 47 | 51 |
| Episodes restored before the end | 2 | 2 |
| Episodes still suppressed at the end | 29 | 43 |

The denominator for correct entries is three banks × 19. Each feedback condition reuses those banks. One correct entry in the exact condition was suppressed again after restoration, which explains 45 episodes for 44 distinct entries. The noisy controller excluded a larger fraction of correct entries than of corrupted ones. In that condition its prompts also contained 50 more corrupted slots than UCB's. Under exact feedback, reversible selected 29 fewer corrupted slots than UCB yet achieved 26 fewer successes. **A cleaner set of demonstrations by this measure did not guarantee higher success.**

A relevant opportunity occurs when the original unfiltered bank places an entry in the top 12. The opportunity metric measures how often a correct entry was already suppressed just before such a query. Compute a fraction per stream, then average the three fractions. An eligible probation slot is a different count. Many entries may be relevant, but only one can return on a scheduled task.

The [restoration log](../../reports/restoration.csv) records 76 episodes. The four restored entries all had correct stored outputs. In noisy streams 000 and 001 the intervals ran from queries 23 to 55 and 52 to 65, spanning 18 and 8 relevant opportunities. In exact streams 000 and 002 the intervals ran from 19 to 35 and 8 to 20, spanning 11 and 7 opportunities. The triggering task is excluded and the restoration task included. The other 72 episodes are right-censored at query 100, including one with zero subsequent opportunities. Four observed returns do not estimate eventual recovery, typical recovery time or the causal value of probation.

**Two examples from the event log.** In noisy stream 001 at query 21, the model's absolute error was 0.6561, within tolerance. A flipped bit turned this into a failure for all six entries. The controller then suppressed the correct entry `m-016`. Across the noisy runs, three correct-entry suppressions immediately followed a flipped true success. In noisy stream 000 a different bank's `m-016` was suppressed after query 23, tried again on queries 30 and 55, and restored after those two observed successes. The first example shows a misleading update. The second shows the recovery rule operating. Neither tells us how the model would have done had that entry been omitted.

History deletion removed 18 of 24 entries in every run, including 44 of 57 correct entries per feedback condition. It reached the six-entry floor after queries 11, 18, 11 under noisy feedback and 14, 17, 11 under exact feedback, in stream order. From the following query onward every active entry had to appear, although display order could vary. This loss of choice offers a plausible explanation for weak deletion performance. A controlled threshold or floor comparison would be needed to test it.

**A mechanism worth discussing.** Every policy's pooled true success was below 50%. The suppression rule compares a memory's associated success against an absolute 50% threshold. If a reader struggles even with correct examples, the rule can accumulate strong evidence against useful items. Selection bias, correlated examples, reader errors, and noisy credit could all contribute. The present data cannot distinguish these explanations. See the [event log](../../reports/events.csv), [state trajectories](../../reports/trajectories.csv) and [censoring figure](../../reports/figures/phase7_restoration.svg).

## How the study reached the main experiment

| Stage | Evidence and decision |
|---|---|
| [0](../../reports/phase0_verification.md)–[1](../../reports/phase1_verification.md) | Established the pinned runtime, request accounting, seeded generator, public records, evaluator-only truth, prompt renderer, sealed streams and numeric tests. |
| [2](../../reports/phase2_verification.md)–[3](../../reports/phase3_verification.md) | Implemented six policies, optional reconsideration ablation, immutable checkpoints and a resumable runner. Mock tests covered retries, stale state, caching and recovery. These were engineering checks. |
| [4, initial feasibility](../../reports/feasibility.md) | Three arithmetic checks plus six queries in three conditions on development-000. All 21 parsed. No-memory, clean and corrupted MAEs were 3.5950, 3.5950 and 4.1829. Clean examples failed the required 0.25 improvement. |
| [4, separate recovery](../../reports/phase4_recovery.md) | Three queries on development-001 with medium thinking gave Gemini MAEs 1.4255, 0.5566 and 0.9838 in the same order. Gemma produced HTTP 500 and 503 with no usable quality comparison. The stream and inference settings changed together, so reasoning alone cannot explain the improvement. |
| [5, pilot](../../reports/pilot.md) | Four policies × two fresh 50-query streams (002–003), ten flips per stream. Out of 100 each, similarity solved 35, deletion 25, UCB 33, reversible 34. All 400 outputs parsed. Three suppressions, five reconsiderations, zero restorations. The study passed the development gates with unchanged parameters. |
| [6, main](../../reports/phase6_completion.md) | Sealed evaluation-000–002 reached 100 steps in each run. Coverage, costs and integrity were checked during execution. Four narrow retry amendments are documented below. |
| [7, analysis](../../reports/phase7_implementation.md) | Reconstructed outcomes, produced paired summaries and figures, and packaged the original study for offline reproduction. |

The [pilot gates](../phase5_protocol.md) required ≥95% valid normal outputs, completion and replay, informative memory controls, sufficient exposure and transitions, and bounded performance deficits. Reversible had 24 entries with at least four exposures on each stream, above the required 12. Noisy gaps were 0 and +2 pp against requirements of at least −10 per stream and −5 on average. The 16 exact-control predictions reused saved responses over four queries per stream for the two adaptive policies. The gap was zero against an average floor of −12.5 pp.

The pilot also compared six queries in three memory conditions. MAE was 1.2860 without examples, 0.9444 with clean examples, and 1.1998 with corrupted examples. Differences of 0.3415 and 0.2553 passed the 0.25 margins, the latter narrowly. Binary successes were 4, 3 and 3 respectively. This control supported proceeding under the chosen error metric. It provides little basis for a general benefit of adding memory. No policy parameter grid was run.

## Can a cleaner prompt help?

The follow-up changed the question. Instead of inferring reliability from joint feedback, it used the known linear structure to screen a bank once. Neither arm learned from feedback. This is a **separate development experiment** using the same numerical reader, prompt and task definition. Its results cannot be added to the original three streams.

### Structural filtering and the advancement decision

Phases 8.0–8.3 established a [protocol](../../configs/consistency/extension.json), [selector](../consistency_selector.md), [linked request accounting](../consistency_accounting.md) and [execution freeze](../../reports/consistency/phase83_implementation.md). The filter sees all 24 public input/output pairs together. Gemini still sees only six.

1. In ID order, form the bank matrix and stored output vector. Use PCG64 seed 1729 per bank to sample 128 subsets of six distinct rows. Reject ill-conditioned fits above a 2-norm condition number of 10⁸.
2. Fit a linear map to each usable subset. Choose the first minimizer of the median absolute residual across all 24 rows. Retain rows with absolute residual at most `10⁻⁷ × max(1, max |stored output|)`.
3. Require at least six retained rows, rank six and a finite least-squares refit. The refit cannot expand the mask. On failure use ordinary similarity. Otherwise present the six nearest surviving entries with their original outputs. No coefficients, solver answers or corrected labels enter the model prompt.

On 20 previously seen development banks (100–119), the [offline diagnostic](../../reports/consistency/phase81_implementation.md) rejected exactly the five corrupted entries per bank. Corrupted slots fell from 2,555/12,000 to zero. A numerical solver succeeded on all 2,000 filtered queries. This tested the generator's mathematical structure without Gemini.

The [live development screen](../../reports/consistency/phase84_results.md) used the first 50 queries each from fresh development-120 and 121. Both arms returned 100 valid answers without fallback.

| Stream | Similarity successes | Filtered successes | Change | Similarity MAE | Filtered MAE |
|---|---:|---:|---:|---:|---:|
| 120 | 17/50 | 13/50 | −8 pp | 1.8153 | 2.3289 |
| 121 | 20/50 | 22/50 | +4 pp | 1.3506 | 1.1553 |
| Combined | 37/100 | 35/100 | −2 pp | 1.5830 | 1.7421 |

Advancement required complete audited coverage, ≥95% validity per arm, no fallback, positive gains on both streams, mean gain ≥5 pp, and no increase in paired MAE. The last three performance requirements failed. **The planned 600 confirmation predictions on evaluation-003–005 were never run.** The earlier 800-slot mock covered both stages using synthetic responses. The [live audit](../../reports/consistency/phase84_results.json) shows 200 development and zero confirmation predictions.

### What the reader comparison adds

Phase A retrospectively passed each of the same six-example sets to a least-squares reader. It fitted the original stored values and predicted the query without access to its target. All 200 selected matrices had rank six. For six independent equations in six unknowns, an exact noiseless context determines the target up to numerical error. A corrupted right-hand side can also be fit exactly, but it can imply the wrong mapping and very large query errors.

| Retrieval | Corrupted slots | Gemini success | Gemini MAE | Least-squares success | Least-squares MAE |
|---|---:|---:|---:|---:|---:|
| Similarity | 126/600 | 37/100 | 1.5830 | 41/100 | 24.6544 |
| Filtered | 0/600 | 35/100 | 1.7421 | 100/100 | 4.76 × 10⁻¹⁵ |

Only 77 prompt pairs changed. On these the solver went from 18 to 77 successes, while Gemini went from 28 to 26. The 23 identical pairs shared model responses and yielded nine Gemini successes and 23 solver successes in each arm. This separates **information available** from **information used**. The large solver gain establishes recoverability under a known linear model. The small Gemini decline cannot identify its reasoning process or show that corruption benefits it. Filtering changed both which examples appeared and whether their outputs were correct. See the [reader report](../../reports/consistency/phase_a_reader_ablation.md) and [grouped results](../../reports/consistency/phase_a_reader_ablation.json).

## Why the code repair pilot stopped

This pilot asked whether a controlled example swap can teach a selector which memories help. It uses test outcomes on Python functions, a different task and supervision signal. Keep it in an appendix or a separate benchmark-development note.

**Phase B.** The [fixture generator](../../umem/repair_pilot/benchmark.py) created 12 worked repairs across four families, 20 calibration tasks across two families and 30 held-out tasks across three more families. Each family reuses a template with varying parameters. All 62 buggy fixtures failed at least one test, and all 62 references passed eight tests each in [offline verification](../../reports/repair_pilot/phase_b_verification.json). The model saw a specification, a buggy function and three worked repairs within 4,096 demonstration bytes. The scorer kept tests and target repairs private, checked a restricted Python subset and used isolated subprocesses with operation and time limits. The host rejected a process memory cap. This [harness](../../reports/repair_pilot/phase_b.md) was designed for bounded synthetic fixtures.

**Phase C.** The [selection code](../../umem/repair_pilot/calibration.py) ranks by cosine similarity of token counts over descriptions and buggy code. A deterministic hash chooses one eligible replacement preserving the other two slots. The absolute relevance gap must be ≤0.25 and example-size difference ≤80 bytes. Arm order alternates. The maximum observed calibration prompt difference was 53 bytes. The target is the change in fraction of tests passed. A standardized ridge regression with penalty 1 uses changes in overall, description and code similarity, incoming relevance and normalized position. The learned policy accepts only a strictly positive best prediction.

| Development check | Families | Relevance | Matched swap | Pairs differing in test count |
|---|---|---:|---:|---:|
| [Calibration](../../reports/repair_pilot/phase_c_completion.md) | Count within interval, first multiple | 20/20 tasks, 160/160 tests | 20/20 tasks, 160/160 tests | 0/20 |
| [Harder screen](../../reports/repair_pilot/difficulty_completion.md) | Deferred credit, bounded closest pair, window with descent | 12/12 tasks, 144/144 tests | 12/12 tasks, 144/144 tests | 0/12 |

The all-zero training targets gave zero coefficients and intercept. The learned policy therefore retains the baseline everywhere. The 30 held-out tasks (signed distance, prefix removal and adjacent changes) received **zero model requests**. The [harder screen](../../reports/repair_pilot/difficulty_design.md) used four variants per new family and 12 tests per task. It required 3–10 baseline solves, ≥11 valid patches per arm, and differences for ≥3 valid pairs across ≥2 families. It failed on difficulty and variation. Every patch passed the available tests, which leaves effectiveness on unseen inputs and more demanding repairs unresolved. The experiments supply no learned-selector advantage or equivalence claim.

## Execution, interruptions and cost

A single worker advanced one query for all 24 runs before moving to the next index. It rotated stream and policy order and reversed condition order on alternate steps. The [runner](../runner_specification.md) reserved each physical attempt durably in SQLite, used a one-use dispatch ticket, persisted responses before scoring, and committed each policy update once. Exact matches reused responses. Main pacing used at most three requests per minute, 12,000 bounded input tokens per minute and 450 requests per Pacific day. These are historical local settings.

| Stage | Charged attempts | Running total | Accounting detail |
|---|---:|---:|---|
| Feasibility including recovery | 32 | 32 | 21 original plus 11 recovery |
| Pilot and controls | 309 | 341 | 308 saved responses and one failed attempt |
| Main experiment | 1,603 | 1,944 | 1,559 saved, 42 ambiguous and two failed |
| Consistency development | 178 | 2,122 | 177 saved, one ambiguous, 23 cached uses |
| Reader replay | 0 | 2,122 | Offline calculation |
| Repair calibration | 40 | 2,162 | No retries |
| Harder repair screen | 24 | **2,186** | No retries |

The original ceilings were 40 through feasibility, 500 through pilot, and 3,000 overall. The main grid used 44 of 100 allowed extra attempts. Its 1,559 saved responses plus 841 cross-run reuses account for all 2,400 predictions. Four invalid logical answers were retained. A successful transport can yield an invalid answer. The original study's 1,944 attempts and the latest aggregate 2,186 refer to different cutoffs. The latter incorporates linked follow-up records. Remaining arithmetic capacity does not imply an approved experiment.

**Resource reporting.** The main stage recorded 749,742 input, 17,697 output and 5,545,945 thinking tokens, totaling at least 6,313,384. Token and latency measurements are missing for 44 attempts. Median measured provider latency was 9.39 s and the 95th percentile 18.48 s. Time from reservation to terminal state can include machine sleep. Count tokens once per physical attempt, and avoid quoting a monetary cost from these counters. See [resources](../../reports/resources.json), [attempts](../../reports/attempts.csv) and [main completion](../../reports/phase6_completion.md).

**Protocol deviations and stops to disclose.**

- Four main episodes exhausted three charged timeouts. Each received one separately authorized fourth attempt and a valid response. These were [001 exact UCB query 18](../phase6_recovery.md), [000 exact reversible 43](../phase6_recovery2.md), [002 exact reversible 52](../phase6_recovery3.md) and [000 noisy reversible 92](../phase6_recovery4.md). Original charges remained. No fifth attempt was permitted. The Phase 7 accounting note corrected an earlier assumption about cache flags. These four responses count as physical generations.
- The [consistency interruption](../../reports/consistency/phase84_interruption.md) occurred at zero commits after one ambiguous network attempt. A roughly 190-microsecond discrepancy between two clock reads caused an integrity stop. The [recovery](../phase84_timestamp_recovery.md) preserved both timestamps and the charge, accepted that one discrepancy and sampled a single timestamp per operation going forward. The scientific screen then completed and failed its performance gate.
- The first [repair calibration launch](../../reports/repair_pilot/phase_c_preparation.md) stopped at a power check with zero charges. The subsequent completed calibration is the result of record. Neither this pause nor successful mock runs count as model evidence.

## Positioning and citations

Use the [five BibTeX entries](references.bib) as a starting bibliography. The comparison below concerns the methods that motivated the project. Only the four local policies in the main table were evaluated head to head.

| Prior work | Connection and boundary |
|---|---|
| [Xiong et al., ACL 2026](https://aclanthology.org/2026.acl-long.27/), [RegAgent appendix](https://arxiv.org/html/2505.16067v2) | Motivates experience following, history-based deletion and the numerical task. RegAgent uses six dimensions, six examples, 100 initial items with bounded noise, 4,000 tasks, and minimum deletion frequency five. U-Mem uses 24 fixed items with five ±3 shifts, 100 steps, minimum frequency three, a six-entry floor and explicit feedback flips. Published scores are not directly comparable. |
| [Zhang et al., RetroAgent](https://arxiv.org/html/2603.08561v6) | SimUtil-UCB motivates combining relevance, utility and exploration. U-Mem substitutes smoothed counts for moving-average utility, fixes the candidate pool, and omits the online reinforcement learning framework. |
| [Simsek, When to Forget](https://arxiv.org/abs/2604.12007) | Memory Worth frames outcome counters as conditional association. U-Mem tests a related evidence signal under joint selection, changing eligibility and corrupted feedback. |
| [Qian and Ren, EvoGraph-Mem](https://arxiv.org/abs/2608.11248) | Positive and negative evidence already inform memory activation and editing. U-Mem studies eligibility changes in a fixed numerical bank without graph updates or rewriting. |
| [Yang et al., MeClear](https://arxiv.org/abs/2609.09115) | Cooperative attribution addresses interacting evidence through additional interventions. U-Mem shares one outcome across six entries. The later repair swap changes one example but does not estimate general individual contributions. |

The defensible contribution is a **controlled measurement of suppression, recovery and downstream utility under a fixed inference budget**. Avoid priority claims about confidence thresholds, reversible memory or UCB. This bibliography checks the project's cited foundations and leaves a broader literature review for the manuscript.

## Suggested paper structure

1. **Introduction.** Open with the six-example credit problem. Ask whether reversible suppression improves true sequential success against utility-UCB under 20% flipped feedback. Introduce the separate question of whether removing corrupt examples is sufficient for a particular reader.
2. **Methods.** Give the generator, public/evaluator boundary, policy table and one worked transition. State the frozen parameters, pairing, source-method differences and decision to hold bank contents fixed.
3. **Primary results.** Lead with the −5 pp effect and all three paired gaps. Use [the paired plot](../../reports/figures/phase7_paired.svg) and the eight-row performance table. Include exact feedback and interaction as secondary analyses. The [summary plot](../../reports/figures/phase7_summary.svg) and [trajectories](../../reports/figures/phase7_trajectories.svg) supply alternate views.
4. **Mechanism analysis.** Show unique correct and corrupt exclusions alongside exposure and censoring. Use the [memory plot](../../reports/figures/phase7_memory.svg). Discuss the 50% reference level as a hypothesis, keeping a distinction between label correctness and contextual usefulness.
5. **Exploratory follow-up.** Show the two-reader table, identify the failed advancement gate and distinguish the structural filter from an adaptive policy. Keep the development examples separate from evaluation estimates.
6. **Discussion and appendix.** Bound the claim to this model, inference configuration and synthetic task. Include protocols, prompt, retry deviations, budget and public replay instructions. The repair ceiling is useful as a short appendix on benchmark selection.

### Limits and experiments that would resolve them

| Unresolved question | Why this record cannot settle it | Future design |
|---|---|---|
| Did reconsideration itself help? | UCB and reversible differ in more than one rule. Only four restorations occurred. | Pair plain utility, suppression without reconsideration, full reversible and UCB on new streams. Track time at risk. |
| Does feedback noise cause the deficit? | The gap also exists under exact feedback. Only one nonzero flip rate was studied. | Freeze a larger set of independent banks and multiple feedback rates. Separate bank quality from feedback quality in a crossed design. |
| Is the reader insensitive to wrong labels? | Filtering also changes example identities and matrix geometry. | Hold query, IDs and order fixed, varying stored labels only. Add a second reader and report matrix conditioning. |
| Can the effect generalize to real agents? | One numerical model setting, fixed memory, no new admissions, three independent streams and saturated repair templates. | Validate a non-ceiling task with unseen families and measurable swap variation before testing a learned selector. |

For a stronger statistical study, select a smallest meaningful effect and a stream-level precision target before collecting new data. Treat the three observed gaps as sparse planning information. Increasing adaptive steps on the same three banks cannot replace independent replication. None of these proposed studies is part of the completed evidence.

## How to check the evidence

The [public archive](../../reports/phase7_reproducibility.tar.gz) covers the core study through Phase 7. It contains pinned requirements, source, public configurations, manifests, sanitized numeric outputs, parser-error categories and expected artifacts. Regeneration recreates the evaluator truth from seeds and replays selections, scores, updates, events and state hashes. It does not regenerate Gemini outputs, authenticate the service or expose raw invalid text. The later development projects have their own saved audits and are outside this archive.

From the repository root, the first command below prints the supporting calculations using only saved public files and the Python standard library. The remaining commands use an existing environment with the [pinned dependencies](../../requirements.lock.txt) and write a fresh replay to a temporary directory. The archive's `REPRODUCE.md` covers standalone setup. Do not direct output into the historical report directory.

```sh
python3 docs/paper/evidence.py
python_bin="$PWD/.venv/bin/python"
replay_dir="$(mktemp -d)"
tar -xzf reports/phase7_reproducibility.tar.gz -C "$replay_dir"
(
  cd "$replay_dir" || exit 1
  "$python_bin" scripts/replay_phase7.py --input data/phase7_input.json --out regenerated &&
  diff -qr expected regenerated
)
```

**Verification record.** The [historical audit](../../reports/phase7_verification.json) used a fresh CPython 3.13.2 environment on macOS ARM64, 42 pinned requirements and a network-denied replay. The [test history](../../reports/phase7_implementation.md) explains its 324 distinct passing cases and isolated mock restart. Cross-platform byte identity remains unverified. For this brief, the archive checksum matched the saved verification. A separate extraction using the existing project environment replayed all 2,400 predictions with zero model calls. All 20 regenerated artifacts matched both the archive expectations and the repository copies byte for byte. The supporting script also reconciled the group metrics, paired task counts, suppression records, later development outcomes and 2,186 cumulative charges. The later screens were checked against their saved reports without rerunning inference.
