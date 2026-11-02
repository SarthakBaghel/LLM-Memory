# Consistency-filtered retrieval: bounded extension plan

Status: proposed test design, 2 November 2026. This planning milestone makes **zero model requests** and does not activate an allocation or continuation. The completed Phases 0–7 remain the original study; this is a separate, explicitly task-specific follow-up, not a replacement for its negative result. See the [original final report](../reports/final_report.md) and [reproduction verification](../reports/phase7_verification.json).

## Question and limits of the claim

Does filtering numerically inconsistent stored examples improve Gemini's predictions compared with unchanged similarity retrieval, while giving the model exactly six original examples?

The proposed improvement replaces task-outcome-based memory credit with a structural consistency check on the public memory bank. It assumes this benchmark's known, noiseless six-dimensional linear task family. It does not learn a general memory-quality rule, test reversible suppression, or establish robustness to noisy feedback.

A previous exploratory CPU diagnostic identified the five corrupted entries in each of 20 development banks and solved their 2,000 queries numerically. That is evidence that the synthetic task has exploitable structure, **not evidence that filtered demonstrations improve an LLM**. Development indices 100–119 were used in that diagnostic and are now seen data. Reproduce that diagnostic as a labeled exploratory artifact during implementation; do not represent those streams as held out.

## Fixed comparison

| Item | Specification |
| --- | --- |
| Baseline | Existing similarity retrieval over all 24 original memories |
| Candidate | The same similarity retrieval, restricted to a consistency mask fitted once per public bank |
| Model | `gemini-3.5-flash-lite`, medium thinking, temperature 0, maximum 8,192 output tokens |
| Runtime | 60-second request timeout; SDK automatic retries disabled; at most three charged attempts per episode |
| Task | Existing generator and seeds; dimension 6; bank size 24; 5 corrupted stored outputs; input precision 3 decimals |
| Prompt | Existing template, ordering, and numeric formatting; exactly six original demonstrations |
| Scoring | Existing strict numeric parser and inclusive absolute-error tolerance 1; completed invalid outputs are failures |
| Feedback | Neither arm uses task feedback; there is no duplicate exact/noisy grid |
| Hardware | Local machine and installed NumPy; Gemini free-tier access; Colab is not required |

Use the original frozen model/runtime specification, not the older generic runtime file with a 30-second timeout. Do not change models if access fails. The first scheduled task request checks access; there are no separate model probes.

Both arms can read the same public bank. The candidate uses that whole bank to decide eligibility even though the LLM sees only six entries; disclose this structural advantage. No fitted weights, numerical solver answers, repaired memory outputs, residual scores, hidden mapping, corruption labels, query targets, or additional explanatory instructions enter either prompt. The candidate returns eligible memory IDs and an audit reason, not a query prediction.

### Deterministic consistency rule

Freeze this rule before generating the new test streams. Use the parameters from the exploratory diagnostic, with no threshold search:

1. Order bank entries by memory ID. Construct float64 `X` from public features and `y` from public stored outputs only.
2. Initialize `np.random.default_rng(1729)` separately for each bank. Draw 128 subsets of six distinct row indices, without replacement within each subset. Repeated subsets across draws are allowed.
3. Skip singular subsets and subsets whose default 2-norm condition number exceeds `1e8`. Solve `X_subset @ w = y_subset` for every usable subset.
4. Score each candidate by `median(abs(X @ w - y))` across the entire bank. Keep the first minimum in draw order; reject non-finite fits/scores.
5. Set `epsilon = 1e-7 * max(1, max(abs(y)))`. The initial eligible mask is `abs(X @ w_best - y) <= epsilon`. Do not force a particular number of rejected memories or use the known corruption count to choose them.
6. Require at least six eligible entries with feature-matrix rank six. Refit by ordinary least squares on these entries for offline diagnostic checks only; the initial mask remains the selection mask. A missing usable fit or non-finite refit triggers fallback.
7. Retrieve the top six eligible entries with the original cosine similarity, original ID tie-break, and original canonical prompt ordering. Do not add diversity, query conditioning, UCB bonuses, or output correction.
8. If fitting fails or fewer than six eligible entries are available, retrieve six using unchanged baseline similarity and record the fallback. Never omit the stream, replace its bank, or reduce the demonstration count.

Pin the Python/NumPy versions used to freeze this implementation. Log rank/conditioning of the six retrieved examples as a descriptive diagnostic only; do not use it to change selections. Evaluator truth is available only to the separate scorer and offline diagnostic reporter, never to the selector.

## Phase A — protocol and accounting preparation: zero API calls

Deliver a new extension protocol, configuration, source-hash manifest, and read-only baseline inventory under an extension-specific namespace. Preserve the existing source files, manifests, access files, canonical ledger, response caches, policy states, and historical reports. Add separate modules/scripts/tests instead of editing frozen scientific or execution sources. Do not rerun earlier-phase report writers.

At planning time the canonical ledger contains **1,944 charged attempts** against the original **3,000** global ceiling: **1,056 units remain**, but they are not already allocated to this extension.

The original runner/verifier assumes exactly the original main grid and its starting ledger count. Therefore, do not append extension runs as extra original main runs, reuse a pilot allocation, or choose a fresh ledger to reset the budget. Implement a separately identified extension accounting journal with an explicit link to the immutable original ledger prefix. Its aggregate authority must enforce:

`original charged attempts + all extension charged attempts <= 3000`

and the tighter proposed extension cap of 850. Freeze the original 1,944-attempt prefix, verify its identity before dispatch, and halt if it changes. A project-wide worker exclusion, including the existing main-worker lock, must prevent concurrent live workflows. Each extension reservation must commit atomically before dispatch and count reserved, failed, ambiguous, and cancelled attempts. Reconcile the original prefix plus every extension reservation after crashes; never release an uncertain charge. The extension audit must make both accounting histories visible while the original completion audit continues to pass against the original study.

This accounting and its crash/concurrency tests are prerequisites to live execution, not an invitation to weaken the existing budget guard. Record the new allocation explicitly at implementation freeze. Unused cache savings or retry capacity do not fund extra queries or additional variants.

Freeze the following stream IDs without inspecting their outcomes:

| Stage | Streams | Evaluated queries per stream |
| --- | --- | --- |
| Development screen | `development-120`, `development-121` | First 50 of a generated 100-query stream |
| Conditional confirmation | `evaluation-003`, `evaluation-004`, `evaluation-005` | All 100 |

These IDs have no existing manifest at planning time. Existing development 000–003, exploratory development 100–119, and original evaluation 000–002 are seen data. Check the seen-data inventory before generation. If a proposed ID was previously inspected elsewhere, stop to document a protocol amendment before substituting any ID; do not search seeds for favorable banks.

Keep the frozen generator and original seed tuple: mapping 101, bank 202, queries 303, perturbations 404, feedback 505, policy 606. Stream IDs supply distinct deterministic generation identities. Generate manifests and seal evaluator sidecars separately. Hold confirmation targets and performance results back until its entire comparison is complete; the selector reads public bank data automatically as specified.

Exit: allocation design, data separation, stream identities, settings, selection rule, metrics, gates, schedule, and source hashes are reviewable and frozen; original sources and saved completion/reproduction artifacts remain unchanged.

## Phase B — implementation and offline verification: zero API calls

Implement the new selector, two-arm schedule, restart-safe journal/cache integration, and independent verifier. Use installed dependencies and CPU execution; no training, GPU session, additional model, or paid service is needed.

Required checks:

- Reproduce the previously seen development 100–119 diagnostic from public records, then evaluate detector precision/recall and local numerical accuracy separately using evaluator truth. These results remain exploratory and are not the live gate.
- Test deterministic sampling/ties, clean and corrupted public banks, rank deficiency, no usable subsets, insufficient consensus, and fallback to exactly six original memories. Assert that selection does not mutate stored values.
- Enforce the public-only selector interface. Test that changes to evaluator labels/targets and observed feedback cannot change eligibility or selection for an unchanged public bank. Test prompt construction so solver weights/results and evaluator records cannot enter it.
- Verify identical-context prompts are byte-identical across arms; only the selected original examples can differ. Reuse a response only for an identical rendered request, model, and decoding settings, with explicit provenance.
- Run the complete development and confirmation schedules with a metered mock provider. Verify paired ordering, independent run identities, every planned denominator, and all original-source hashes.
- Inject crashes before/after dispatch, response persistence, and prediction commit. Verify no duplicate prediction/update, no uncharged retry, charged ambiguous loss, and restart replay without a new call where a saved response exists.
- Test the three-attempt episode limit, shared extra pools, 850 extension cap, aggregate 3,000 ceiling, concurrent workers, daily reset/quota pause, unavailable access, and attempts to alter the original ledger prefix.
- Confirm the original amended Phase 6 completion audit and saved Phase 7 reproduction verification remain valid. Write new reports under a separate extension directory; do not overwrite original reports.

Exit: every required check passes; live request count remains unchanged; a descriptive local implementation commit records the frozen extension. A failed offline gate means no live execution.

## Phase C — small live feasibility screen

Run both arms on the first 50 queries of each of the two new development streams: **200 logical predictions**, with **20 shared extra physical attempts**, for a maximum of **220 additional charged attempts**.

At each query index, execute both streams and both arms before advancing. Alternate stream order and arm order by query-index parity so baseline or candidate does not always run first. Resume the earliest unfinished slot. Keep every query, invalid answer, cache match, failure, and partial run.

Do not compare success/error during execution. After all four runs have 50 committed predictions and integrity passes, unlock development analysis. The candidate advances only if all these engineering gates pass:

1. At least 95% valid finite numeric outputs for each arm across its 100 planned predictions.
2. Candidate minus baseline true-success rate is strictly positive in **both** streams, and their equally weighted mean improvement is at least **5 percentage points**.
3. Candidate MAE is no worse than baseline on the common set of queries with valid predictions from both arms. Report this paired-set denominator, both arms' individual valid-output MAE, and invalid counts as well.
4. No bank-level fallback, missing coverage, source mismatch, accounting failure, or unresolved permanent stop.

These are practical screening thresholds, not a significance test. Compute success with all 50 planned queries per stream as the denominator; invalid completed outputs count as failures. Do not discard a difficult stream or retune the filter after a failed gate. If the screen fails, stop the live extension at no more than 220 attempts and report the result. If it passes, freeze the unchanged candidate and development decision before confirmation; there is no second variant-selection round.

## Phase D — conditional held-out confirmation

Only after Phase C passes, run both arms on the three reserved evaluation streams: **600 logical predictions**, with **30 shared extra attempts**, for a maximum of **630 additional charged attempts**. Do not transfer unused development extras to this pool.

At each query index, rotate the three stream IDs by index modulo three and alternate arm order by parity. Finish all six combinations before advancing. Preserve sequential order within each run. Inspect only operational coverage, validity, quotas, and integrity while running; release comparisons after all six runs reach 100 committed predictions and the extension audit passes.

Primary endpoint: candidate minus baseline true-success rate, paired within each of the three streams. Report every effect and their equally weighted mean. The same validity, positive-effect-in-every-stream, mean improvement of at least 5 percentage points, paired-valid MAE, zero-fallback, and completeness gates apply, using 100 queries per stream and 300 per arm.

Report a 10,000-resample paired-stream bootstrap interval with NumPy seed 777 and linear percentile endpoints, alongside all three effects. With only three independent streams this remains exploratory; do not claim a powered or conclusive general improvement, or treat the 300 correlated queries as 300 independent streams. Keep confirmation separate from development and from the original study.

Secondary diagnostics: selected corrupted-memory fraction using evaluator truth after execution; number of retained/rejected entries; detector precision/recall; fallback count; retrieved-matrix rank/conditioning; valid-output MAE; parse failures; physical requests/cache reuse; known token usage; provider latency and wall time. Unknown usage stays unknown. These explain the result and cannot change the primary decision.

## Resource limits and stop rules

| Stage | Planned predictions | Shared extras | Maximum charged attempts |
| --- | ---: | ---: | ---: |
| Protocol and offline checks | 0 | 0 | 0 |
| Development screen | 200 | 20 | 220 |
| Conditional confirmation | 600 | 30 | 630 |
| **Whole proposed extension** | **800** | **50** | **850** |

Worst case: **1,944 + 850 = 2,794 cumulative attempts**, leaving **206 unallocated** below the global ceiling. This is a maximum, not a target; exact cache reuse can reduce calls. Without cache savings, 800 first requests require at least two Pacific quota days under the 450/day local cap; prior/external usage and interruptions can make it longer. Do not promise completion in two days.

Retain conservative local limits of **450 requests per Pacific day, 3 RPM, and 12,000 bounded input TPM**, including usage carried from prior runs and any known shared-project activity. They are controls, not a guarantee of current provider entitlement. Classified provider daily-quota responses checkpoint and pause without probing. A later invocation resumes the same schedule after the recorded wake time. Do not start a recurring automation as part of planning.

Use at most three ordinary physical attempts per episode, within the relevant shared extra pool. The original four individually authorized fourth attempts belong solely to their named original episodes; none applies here. Invalid completed output is a scored failure, not an opportunity for another model answer. Access errors, a permanent stop, exhausted extras, integrity failure, or an altered original ledger prefix stop this extension for review. No fourth attempt, answer repair, model substitution, counter reset, cap enlargement, or seed replacement is part of this plan.

During local live execution, use temporary sleep prevention only while a worker runs, with AC power and an open lid as required by the established local workflow. Preserve SSH and Gemini credentials in their current private locations; no access details enter public artifacts.

## Phase E — decision, reproduction, and closeout: zero API calls

Produce a separate extension report, per-stream paired table, gate decision, detector/exposure diagnostics, attempt reconciliation, sanitized reproduction inputs, and offline replay verification. Show development and confirmation separately, including stopped/incomplete outcomes. Audit the public export for credentials, machine identifiers, raw responses, and private execution state. Make local milestone commits after offline verification, a stable completed quota batch or material interruption, and final verified analysis; do not push without instruction.

- If development fails: conclude that this fixed structural filter did not justify confirmation. Preserve the original negative study and stop spending on this candidate.
- If development passes but confirmation fails: report a non-confirmed development improvement and stop; do not promote a secondary metric or one successful stream.
- If confirmation passes: report a useful **task-specific retrieval improvement** at this small scale, with its structural assumptions and three-stream uncertainty. This is not validation of the original reversible controller or general agent-memory novelty.
- If numerical filtering succeeds but Gemini does not improve: report that removing corrupted examples was insufficient for the model's six-example inference. Do not give the model the numerical solver's answer to manufacture a pass.

The immediate next implementation step is Phase A/B only: isolated extension code and accounting, offline tests, and a protocol freeze. The live screen is a later, bounded execution milestone.
