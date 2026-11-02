# Phase 7 implemented and verified

Phase 7 implements the analysis/reproducibility phase of the agreed plan. Its definitions were committed as `f8ebd7d` before main results were computed. The original scientific protocol, execution sources, four recovery authorities, completed ledger, and historical results remain unchanged.

## Delivered

- `umem/analysis.py`: independent seeded stream regeneration, Decimal-preserving response normalization, selection/request/origin/score/feedback/event/state replay, paired-stream contrasts, opportunity-based memory accounting, censoring, and resource summaries.
- `scripts/summarize_results.py`: complete amended Phase 6 gate, read-only sanitized export, tables, five PNG/SVG scientific figures, final report, checksums, and public-only reproducibility archive.
- `scripts/replay_phase7.py`: standalone network-denied public-data replay and an isolated restart-safe mock-provider smoke test.
- `scripts/verify_phase7.py`: safe archive extraction, all-member checksums, pinned-runtime validation, exact artifact regeneration, and production-ledger preservation checks.
- [Final report](final_report.md), [24-run table](main_results.csv), [all paired effects](paired_differences.csv), complete event/restoration/attempt/resource records, [public replay bundle](phase7_reproducibility.tar.gz), and [machine-readable verification](phase7_verification.json).

## Actual checks

The regression run passed **321 tests**. After the final Phase 7 refinements, its complete **17-case** suite passed again. The combined public JUnit report retains **324 distinct passing cases**: 307 unchanged legacy regressions from the full run plus the 17 final Phase 7 cases. It does not add overlapping executions as separate cases. Raw reports remain privately under ignored `runs/`; the new public report redacts the machine hostname and three secret-looking synthetic test parameter labels. [Combined test report](phase7_tests.xml).

Tests cover the paired primary/exact/interaction definitions, seeded bootstrap, finite/error-class normalization and decimal boundaries, all-task success versus valid-only error denominators, unique correct-memory counts, pre-query relevance independent of eligibility/feedback, restoration off-by-one boundaries, zero-opportunity censoring, unknown resource costs, duplicate attempts, complete 2,400-step mock replay, partial/tampered inputs, response-origin bindings, private/traversal archive rejection, and standalone figures/tables.

A **fresh isolated CPython 3.13.2 virtual environment** installed all **42 exact requirement pins offline** from compatible local cached wheels (including the Python-distributed pip wheel). `pip check` passed. The extracted public bundle then replayed all **2,400 predictions / 24 runs** without the original ledger or evaluator sidecars and regenerated all **20 expected CSV/JSON/Markdown/PNG/SVG artifacts byte-for-byte**. The metered mock smoke run committed three steps and, after reopening its isolated ledger, added zero further requests. No API key was loaded by either replay command.

All **56 frozen source hashes** and all **79 previously tracked public reports** are preserved. Retained access/helper metadata matches the private 2 November capture. The canonical ledger's file fingerprints and counts remain unchanged at **1,944 attempts and 2,400 main commits**. Phase 7 added **zero model requests**. Bundle-member and staged-data scans found no credentials, private-key material, local user paths, ledger, response cache, local quota file, or evaluator sidecar. The five figures were visually inspected. Cross-platform/Linux rendering and dependency installation are not claimed; verification used the available macOS ARM64 machine.

## Scientific outcome

The primary noisy-feedback comparison is **112/300 (37.33%)** true successes for reversible retrieval versus **127/300 (42.33%)** for utility-UCB: a mean paired difference of **−5 percentage points**, with stream effects **−6, −2, and −7 points**. The predeclared exploratory bootstrap interval is **[−7, −2] points**; only three independent streams underpin it, so no significance or power claim is made. The exact-feedback secondary contrast is also negative (**−8.67 points**).

The controller therefore did not demonstrate the intended improvement in this frozen study. The report recommends simplifying to utility-UCB for the adaptive comparison, while retaining similarity as a competitive simple reference. All secondary outcomes and censored suppression episodes are reported; no task, threshold, seed, model, denominator, or method was changed to obtain a passing result. No additional ablation or Phase 8 experiment was started.

The pre-analysis document's initial cache-flag assumption was corrected transparently after checking audited origins: the four charged recovery commits have `cache_hit=false`; all 841 recorded hits are cross-run reuse. The clarification is recorded in the Phase 7 definitions. It changes no estimator, denominator, bootstrap choice, source from the frozen experiment, or scientific result.
