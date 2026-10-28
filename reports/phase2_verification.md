# Phase 2 verification

**Verified:** 28 October 2026, Asia/Kolkata.  
**Result:** Offline policy implementations and state transitions verified.  
**Tests:** 145 passed, including all earlier phase regression tests.  
**Gemini requests:** Zero; all 3,000 global units remain. No model is selected.

## Implemented

- Six policies: no-memory diagnostic, similarity, history deletion, smoothed utility, utility-UCB, and the reversible controller.
- An explicit no-reconsideration ablation for the controller.
- Pure selection/observation with immutable state, bank/configuration binding, and stale-feedback checks.
- Exact default-boundary beta probabilities without adding a SciPy dependency.
- A six-active-entry floor for deletion and suppression; every normal context still contains six distinct examples.
- Seeded, least-exposed-first probation scheduling, restricted to relevant suppressed entries and at most one ordinary context slot.
- Restoration into a fresh evidence epoch while preserving the old epoch and transition snapshots.
- Strict, versioned state and selection JSON codecs; checkpoint replay produces identical results.
- A deterministic mock-response harness that exercises the policies and the Phase 1 prompt/evaluator integration without a provider or network access.

The complete formulas, thresholds, cold-start rules, tie-breaking, source deviations, and checkpoint requirements are in [the policy specification](../docs/policy_specification.md).

## Verification results

| Behavior | Evidence |
|---|---|
| Cold start | All unobserved entries have neutral utility; memory policies initially select the same nearest six |
| Conservative suppression | One failure does not suppress; the controlled four-failure fixture does |
| Reversible recovery | One entry suppressed after task 4; probation on tasks 5 and 10; restored after the second success |
| Old evidence retained | Restored entry archives two successes, four failures, and its probation/opportunity counters before starting epoch 1 |
| Persistent bad feedback | Twenty-failure fixture reconsiders four times and never restores |
| Permanent deletion | History-deleted entry is absent from subsequent selections and never restored |
| Missing relevant opportunities | Opposite-direction queries produce zero probation attempts and zero failed-probation counts for the excluded entry |
| Repeated suppression | The same entry can be suppressed again after a restored epoch accumulates negative feedback |
| No-reconsideration ablation | Entry stays suppressed; no probation or restoration; same number of scripted prediction steps |
| Active floor | Floor guards prevent both methods from reducing active eligibility below six |
| Utility effect | Failed examples are demoted by utility ranking while similarity selection ignores outcomes |
| UCB effect | Under controlled repeated successes, UCB explores unseen alternatives where plain utility continues exploiting the same set |
| Fair probation | Six stable eligible entries each receive one of the first six probation slots; fixed seeds reproduce the order |
| Resume equivalence | State/selection round trips preserve selections, events, prompts, and final states for every policy |
| Workflow integrity | Future/stale queries, stale selections against newer states, changed selection entries, incompatible policies/configs, modified banks, and inconsistent counters rejected |
| Truth boundary | Observation accepts only observed feedback; importing policies does not import the evaluator, its private contracts, or Gemini SDK |

These are controlled implementation checks, not empirical evidence of an accuracy improvement.

## Offline harness

The saved harness report contains **11 passing behavior checks**, **115 scripted fixture responses**, and **300 development integration responses** (six policies times 50 queries on `development-000`).

Seven-entry recovery fixtures set the utility weight to zero to isolate transitions and preserve a six-entry floor. These test settings are not substituted for the configured development method. The development-data integration uses the actual configured parameters and existing Phase 1 data.

The integration provider intentionally constructs scripted answers from evaluator targets, then routes them through the actual prompt/evaluator/observed-feedback interfaces. It checks counter conservation and data flow; it is not a model and cannot estimate predictive performance. No Gemini client is constructed, no request reservation is made, and the CLI installs the offline network/DNS guard.

See [full traces and final states](phase2_offline.json) and [JUnit test evidence](phase2_tests.xml).

## Source-method limits

The history baseline is an adaptation: the paper's RegAgent minimum frequency is five, whereas our current configured development default is three. The UCB baseline adapts RetroAgent's retrieval idea with count-smoothed utility rather than its EMA and different score/filtering conventions. Both differences are explicit in the specification. No paper-level reproduction or superiority claim is made.

## State and persistence boundary

Selections are issued against a particular state digest. Once a newer state is supplied, the old selection cannot update it. All changes occur after an observed task outcome, and selection itself leaves state unchanged.

These pure functions do not provide database-level exactly-once commits. A caller could recompute the same update from the same old state; Phase 3 must atomically persist response, episode identity, policy state, and events. This phase verifies JSON restart equivalence and the policy logic, not the live runner's crash recovery.

## Regression and preservation checks

- Existing Phase 1 manifests and evaluator sidecars reload and regenerate correctly without overwriting.
- Their artifact bytes match the earlier Phase 1 verification hashes.
- The Phase 0 environment check and dependency consistency check pass.
- The global ledger remains at zero reserved/dispatched attempts.
- Credential and access-helper metadata remain unchanged; credentials are not read or modified.
- Held-out main-evaluation streams remain ungenerated.

## Re-run

```bash
.venv/bin/python -m pytest -q --junitxml=reports/phase2_tests.xml
.venv/bin/python scripts/verify_policies.py
.venv/bin/python scripts/prepare_streams.py --family development --streams 2 --queries 50 --verify-only
.venv/bin/python scripts/check_environment.py
.venv/bin/python -m pip --no-cache-dir check
```

The policy command regenerates only its offline verification report. It does not regenerate the sealed development streams, execute an LLM experiment, choose a Gemini model, or spend API budget.

## Exit criteria

Phase 2 exit criteria are satisfied: the four core policies and two auxiliary baselines work offline, controlled fixtures distinguish their behavior, the candidate's transitions and ablation are tested, and a policy specification records implementation details and adaptations.

Phase 3 can now implement the provider boundary, live-capable experiment runner, and transactional response/episode recovery. Free-tier model access and empirical numerical-task validity remain Phase 4 checks.
