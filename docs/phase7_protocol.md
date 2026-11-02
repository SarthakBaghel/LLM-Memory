# Phase 7: frozen analysis and offline reproduction

This implementation follows Phase 7 in `IMPLEMENTATION_PLAN.md` and the analysis rules already frozen in `reports/protocol_freeze.json`. Phase 6 and all four recovery authorities remain immutable. Analysis requires the complete amended Phase 6 audit to pass. It reads the canonical ledger through a read-only transaction and makes **zero new model requests**. No parameters, seeds, tasks, conditions, retry limits, or denominators are changed after seeing main outcomes.

## Estimands and denominators

- Primary: reversible minus utility-UCB true-success rate under 20% flipped feedback, paired within each of the three independent evaluation streams. Each run's denominator is all 100 planned, committed tasks, including invalid completed outputs as failures.
- Retain all three effects. Use the predeclared 10,000 paired-stream bootstrap resamples, NumPy seed 777, and linear 2.5/97.5 percentile endpoints. With n=3 this is exploratory and has weak coverage; no significance or power claim and no task-level independent-sample test.
- Secondary: the same exact-feedback contrast, the noisy-minus-exact contrast interaction within each stream, other policies versus UCB descriptively, and error/exposure/state/resource metrics. Label them secondary rather than selecting a different primary result.
- MAE and median absolute error use valid finite predictions only, with their denominator and invalid count always reported. Group error summaries pool valid predictions; also retain every stream's separate values. Cumulative curves are descriptive mean stream trajectories, with no inferential pointwise bands.

## Memory and recovery accounting

Reconstruct the original frozen policy state before and after every query, using observed feedback only. Evaluator truth labels are used only for offline metrics. Corrupted exposure is selected corrupted IDs / all selected IDs. Correctness of a stored memory is not evidence of contextual usefulness or individual causal harm.

Relevant opportunities are the original bank's top-12 similarity ordering before a query, independent of eligibility. Report unique originally correct IDs ever suppressed / all originally correct IDs, and pre-query suppressed-correct opportunities / all original-top-12 correct-memory opportunities. Report correct-entry deletion separately. Suppression starts after its triggering task, so that task is not counted as a suppressed opportunity. Reconsideration records probation slots, true/observed task outcomes, all relevant suppressed-memory opportunities, and scheduled tasks with at least one eligible reconsideration candidate.

Each memory/epoch suppression is a separate episode. Count future relevant opportunities through restoration, including the restoration task. Unrestored episodes are right-censored at stream end, including cases with zero opportunities. Retain task delays, relevant-opportunity counts, repeated suppressions, restored/censored counts, and their individual traces. Do not replace censoring with a zero restoration time or average only restored cases as if all recovered.

## Resources and public reproduction

Count every physical reservation/dispatch once by its owning run, including failed/ambiguous attempts and all earlier stages. Keep missing token/latency measurements unknown; known sums are lower bounds. Separate provider latency from reservation-to-terminal wall time, which can include system sleep and interruption. ~~Cache-hit flags include exact-cache replay of the four newly generated recovery responses~~ (accounting assumption corrected below). Distinguish logical response reuse from physical requests. Do not count reused response tokens repeatedly as new physical usage.

Produce per-run and grouped tables, all paired effects, descriptive success/error curves, exposure/suppression figures, event and censoring traces, and attempt/token/runtime accounting. Write `reports/final_report.md` with reconstruction choices, results, limitations, and an evidence-based continue/simplify/stop recommendation. No new ablation, parameter search, model call, or Phase 8 experiment is included.

The public replay input contains only parsed synthetic numeric predictions (decimal strings), parser error categories, audit hashes, public protocol metadata, aliased attempt references, and sanitized resource records. Valid predictions preserve decimal precision. Invalid outputs are replayed using canonical examples of their recorded parser-error category; raw invalid text and HTTP responses are not exported. Regenerate evaluation truth locally from the frozen generator/seeds rather than packaging evaluator sidecars. Verify regenerated selections, scores, events, and final-state hashes against the audited originals.

The reproducibility archive uses an explicit public-file allowlist, pinned dependencies, public configurations/manifests, replay input, analysis code, and expected artifacts with checksums. It excludes `.cache`, `.env`, local quota files, the SQLite ledger, private `runs/` state, evaluator sidecars, and response caches. Offline replay must regenerate tables and figures without model calls. Test an extracted archive, a fresh local environment, and a restart-safe metered mock-provider smoke run. Report any dependency-install portability limitation explicitly rather than describing a reused environment as a clean installation. Historical reports and frozen sources must not be regenerated or rewritten.

## Accounting clarification after audited export (2 November 2026)

The runner records `cache_hit=false` when it commits its own saved recovery response. The audited main data contain **841 cache-hit flags, all cross-run response reuses, and zero same-run cache-hit flags**. The four authorized fourth attempts are charged physical requests and must not be added to cache-hit counts. The earlier wording above confused response persistence/replay with the stored flag's narrower semantics. This corrects an accounting description only: no frozen estimator, denominator, metric definition, bootstrap choice, original experiment source, or result was changed.
