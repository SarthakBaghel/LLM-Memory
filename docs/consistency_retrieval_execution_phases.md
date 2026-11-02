# Consistency retrieval extension: executable phases

Planning revision: 3 November 2026. Use **Phase 8.0–8.6** when requesting this work, so these steps cannot be confused with the completed original Phases 0–7. All seven implementation/execution phases are currently **not started**.

The [bounded test plan](consistency_retrieval_test_plan.md) remains the scientific authority. This guide splits its A–E milestones into independently implementable and verifiable units. It changes no algorithm, stream ID, model setting, score, gate, request allocation, or stop rule. The original plan and its verification record remain preserved.

## Execution map

| Phase | Work | Mode | Maximum additional charged attempts | Prerequisite |
| --- | --- | --- | ---: | --- |
| **8.0** | Protocol, baseline inventory, and extension layout | Offline | 0 | Existing study complete |
| **8.1** | Consistency selector and public-data boundary | Offline | 0 | 8.0 verified |
| **8.2** | Linked accounting, limits, and durable recovery | Offline | 0 | 8.0 verified |
| **8.3** | Two-arm runner, full mock audit, and execution freeze | Offline | 0 | 8.1 and 8.2 verified |
| **8.4** | Development screen and gate decision | Live, then offline analysis | 220 | 8.3 verified |
| **8.5** | Fresh evaluation confirmation | Live, then offline analysis | 630 | 8.4 complete **and its scientific gate passes** |
| **8.6** | Final analysis, reproduction, and closeout | Offline | 0 | Terminal outcome from 8.4 or 8.5 |
| **Total** | 800 planned predictions plus 50 shared extras | | **850** | Confirmation is conditional |

Implementation can proceed in numerical order. Phase 8.2 depends on 8.0 rather than on the selector; this does not require parallel agents. Completing one phase does not silently execute the next. A request to “implement and verify Phase 8.1,” for example, completes the selector milestone with zero API calls. Live execution belongs only to 8.4 and 8.5.

The paths below are **planned deliverables**, not commands or files already implemented. Establish a consistent extension namespace in 8.0, such as `umem/consistency/`, `scripts/consistency/`, `tests/consistency/`, and `reports/consistency/`. Keep journals, raw responses, evaluator sidecars, access metadata, and response caches under ignored private storage. Add new files instead of modifying frozen sources.

## Phase 8.0 — establish the protocol and baseline

**Implement:**

1. Inventory the original ledger, completed-run coverage, frozen source hashes, saved Phase 7 verification, and private checkpoint identities without reading credential contents or rewriting historical reports.
2. Record the scientific specification from the bounded plan: two static arms, the exact fixed filter, original Gemini settings and prompt, six demonstrations, strict parser, tolerance 1, and the existing advancement gates.
3. Reserve the identities `development-120`, `development-121`, and `evaluation-003` through `evaluation-005` in the extension protocol. Record development 100–119 as previously seen. Do not generate/select alternative seeds or inspect new outcomes.
4. Define the extension configuration and artifact layout, run identities, fixed schedules, public/evaluator interfaces, and linked-accounting design. Record the proposed 220/630 allocations; do not activate live dispatch.

**Verify:** Reconcile the currently recorded 1,944 original attempts and 1,056 remaining units; check frozen identities and saved completion evidence; confirm stream IDs are unused in the recorded inventory. If the original baseline has changed, report that mismatch instead of accepting a new starting count. Check that `1944 + 220 + 630 = 2794 <= 3000`.

**Deliver:** Extension protocol/configuration, baseline inventory, seen-data inventory, and a phase verification report. Freeze scientific choices now; seal the final implemented source hashes in 8.3 after code exists.

**Done when:** The specification and accounting design are internally consistent, original artifacts are unchanged, and zero requests were added. Commit this verified preparation milestone locally.

## Phase 8.1 — implement the consistency selector

**Implement:**

1. Implement the exact public-bank fit: seed 1729, 128 six-row draws, condition limit `1e8`, least median absolute residual, first-minimum tie rule, and relative residual threshold `1e-7`.
2. Return eligible IDs and an audit reason. Use the unchanged similarity ranking and prompt ordering to choose six original memories. Keep the prescribed baseline fallback for failed fitting, deficient consensus/rank, or non-finite refit; never repair stored outputs.
3. Expose only public records to the selector. Keep regression coefficients and numerical predictions out of its prompt-facing output.
4. Reproduce the already-seen development 100–119 numerical diagnostic as an explicitly exploratory report. Do not use fresh screen or confirmation outcomes to tune the selector.

**Verify:** Deterministic selection, ties, clean/corrupted banks, singular subsets, insufficient consensus, fallback, unchanged stored values, and exactly six unique original examples. Confirm evaluator-label/target or feedback changes cannot alter selections for an identical public bank. Verify that solver results and evaluator data cannot enter prompts.

**Deliver:** Selector module, focused tests, exploratory diagnostic, and verification report.

**Done when:** All selector/boundary checks pass without changing the fixed rule or adding requests. Detector accuracy is reported separately from LLM performance. Make a local milestone commit.

## Phase 8.2 — implement accounting and recovery

**Implement:**

1. Build the explicitly linked extension accounting journal from the frozen original prefix; preserve the canonical original ledger. Enforce both aggregate usage and extension limits rather than treating the new journal as a fresh budget.
2. Enforce separate development `200 + 20` and confirmation `600 + 30` pools, at most three physical attempts per episode, no transfer of unused extras, maximum extension usage 850, and cumulative usage at most 3,000.
3. Commit one-use reservations before dispatch. Preserve every failure, cancellation, ambiguous charge, saved response, and partial episode. Implement restart replay and whole-worker exclusion, including the original main-worker lock.
4. Carry recorded prior usage into the conservative 450/Pacific-day, 3-RPM, and 12,000-bounded-input-TPM controls. Check the immutable original prefix before dispatch and refuse a changed prefix. Add classified quota checkpoint/resume behavior.

**Verify:** Simulated boundary exhaustion, simultaneous workers, stale/replayed tickets, source/prefix changes, Pacific-day rollover, quota errors, and crashes at dispatch/persistence/commit boundaries. Confirm a saved response resumes without a new request and uncertain dispatched work remains charged. Confirm original fourth-attempt exceptions cannot apply to extension episodes. Use mock attempts only.

**Deliver:** Accounting/recovery module, fault-injection tests, aggregate reconciliation specification, and verification report. All mock journals remain isolated from production history.

**Done when:** Limits, interruption accounting, and exactly-once commits pass; original production state is unchanged; real request count remains 1,944. Make a local milestone commit.

## Phase 8.3 — integrate, audit, and freeze the executable experiment

**Implement:**

1. Integrate both arms with unchanged original prompt formatting, model/decoding settings, parser, scorer, and exact-request cache semantics. Add an explicit live switch; default entry points perform offline checks only.
2. Implement the two fixed balanced schedules, phase-specific progress, daily checkpoints, and independent integrity verifier. Support resumption of the earliest unfinished slot without resetting any allocation.
3. Freeze the implemented selector and execution source identities before creating new stream manifests. Generate the specified streams once, with the original generator/seeds and 100 queries each; seal evaluator sidecars separately. Do not inspect their detector quality or performance to select/revise streams.
4. Run the full 200- and 600-prediction schedules using synthetic/mock fixtures. Exercise interruption and restart, identical-request cache reuse, quota pauses, invalid outputs, and every attempt cap. Do not use fresh holdout model outcomes for testing.
5. Finalize source/configuration/manifest hashes and the explicit extension allocation authority. Keep all provider dispatch disabled during this milestone; prepare the later live entry points and their actual usage documentation.

**Verify:** Complete mocked coverage, reproducible selections/prompts, independent run identities, correct scoring/denominators, valid cache provenance, and aggregate reconciliation. Verify original frozen sources, historical completion evidence, and the Phase 7 reproduction archive identity remain intact. Direct any newly generated audits to extension reports rather than overwriting historical outputs.

**Deliver:** Runner and verifier, sealed manifests, final execution freeze, complete mock verification, and documentation of implemented commands for 8.4/8.5.

**Done when:** The entire offline gate from the bounded plan passes, access files are preserved, and zero real requests have been added. Commit the frozen implementation. A failed offline gate blocks both live phases.

## Phase 8.4 — run and decide the development screen

**Execute:** Run two arms × two new development streams × first 50 queries = **200 logical predictions**. Maximum **220 charged attempts**, including at most 20 shared extras. The first scheduled request checks access. Checkpoint at quota pauses and resume the same schedule; do not create a replacement run or extra probe.

**Verify before analysis:** Four runs have 50 committed predictions each; all source, prompt, response, cache, ordering, and accounting checks pass. Retain invalid outputs as failures and interrupted prefixes as incomplete. Do not inspect performance comparisons before full coverage.

**Pass gate:** Each arm has at least 95% valid outputs over its 100 tasks; the candidate's success-rate gain is positive in both streams and averages at least 5 percentage points; pooled paired-valid-query MAE is no worse; and there is no fallback, missing coverage, integrity error, or unresolved permanent stop. Report individual-valid MAE and all denominators too.

**Deliver:** Audited development results and a fixed pass/stop decision, with request reconciliation.

**Done when:** The complete screen is audited and its decision recorded. If it fails, skip 8.5 and proceed to 8.6 with a negative result. If interrupted permanently, record the interruption and proceed to an incomplete closeout without claiming a scientific pass. Commit stable verified batches, decisions, or material interruptions locally.

## Phase 8.5 — run conditional held-out confirmation

**Entry requirement:** Phase 8.4 passed every gate with the unchanged candidate. An implementation-only pass or partial coverage does not qualify.

**Execute:** Run two arms × three reserved evaluation streams × 100 queries = **600 logical predictions**. Maximum **630 charged attempts**, including 30 shared extras. Keep the frozen settings, order, scorer, and filter. No intermediate performance comparison or method tuning is allowed.

**Verify:** Six runs have 100 committed predictions each and the full extension integrity/aggregate-accounting audit passes. Apply the same advancement criteria to the three evaluation streams: valid outputs at least 95% per arm, positive effect in each stream, mean gain at least 5 percentage points, no worse paired-valid MAE, and zero fallback or integrity/coverage failure.

**Deliver:** Complete audited confirmation inputs and all three paired effects, or an explicit interruption report. Commit verified stable batch and completion/interruption milestones locally.

**Done when:** Complete coverage and gate status are documented, or a terminal interruption is documented honestly. Do not extend the sample, change settings, or consume the remaining global reserve to improve the result.

## Phase 8.6 — analyze, reproduce, and close

**Implement:** Produce the separate extension report and tables, development/confirmation decisions, exposure and detector diagnostics, invalid-output counts, resource reconciliation, and sanitized offline replay bundle. Preserve the original negative study unchanged.

**Verify:** Reproduce selections, scoring, tables, gates, and request totals offline. For completed confirmation, show all three effects and the predeclared exploratory stream bootstrap (10,000 resamples, seed 777). Do not pool development with confirmation or claim three streams establish a general agent-memory improvement. Audit public artifacts for secrets and private execution state.

**Deliver:** A final decision of screen unsuccessful, confirmation unsuccessful, confirmation passed at this limited task-specific scale, or execution incomplete, supported by the relevant artifacts. If the screen fails, confirmation is marked **not run**, never complete.

**Done when:** Reproduction/integrity checks pass for the available coverage, the limitations and resource accounting are explicit, and a final local milestone commit is made. No additional API calls, automatic new experiment, push, or recurring continuation is included.

The next actionable request is **“implement and verify Phase 8.0.”**
