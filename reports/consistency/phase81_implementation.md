# Phase 8.1 implementation and verification

Completed offline on 3 November 2026. The fixed public-bank consistency selector is implemented; linked live accounting and execution remain later phases.

The selector fits once per immutable public bank using the Phase 8.0 parameters without overrides: all 128 six-row draws, seed 1729, condition bound `1e8`, first least-median-residual fit, and inclusive relative residual threshold `1e-7`. It returns only eligibility IDs and audit metadata. Insufficient/singular/non-finite fits use the unchanged six-example baseline fallback. No refit expands the mask, no stored output is repaired, and no query changes eligibility. Original cosine/ID selection and prompt rendering are reused unchanged. Geometry is a separate descriptive calculation, with no effect on selection.

The [53-case test result](phase81_tests.json) contains 24 Phase 8.0 regression cases and 29 Phase 8.1 cases, all passed with zero failures, errors, or skips. Checks cover exact ties and 128-draw completion, bank-order invariance, single fitting, unchanged global RNG state, variable corruption counts, numerical failure/fallback paths, inclusive thresholds, no mask expansion, no diversity reranking, original stored-output formatting, immutable public contracts, rejected evaluator/feedback inputs, and model-free CLI behavior. One initial test expected “dimensions” where the original retrieval code says “dimension”; that assertion was corrected and the entire extension suite then passed.

A counterfactual diagnostic test changed hidden mapping weights, corruption labels, target values, and feedback flips while retaining the public bank/query inputs. All bank-mask and prompt-pair hashes remained identical; evaluator diagnostic scores changed. This verifies the intended public/evaluator boundary rather than allowing truth to select the memories.

## Reproduced exploratory diagnostic

Only the previously disclosed development streams **100–119** were regenerated, in memory, using the unchanged generator and seeds. No new manifest or evaluator sidecar was written. The [saved diagnostic](phase81_diagnostic.json) records every one of the 20 banks, including all counts, fallback states, error maxima, prompt hashes, and descriptive geometry.

- All **20/20** banks rejected exactly their five corrupted entries, with zero false-positive or false-negative rejections and zero fallbacks.
- The separate local numerical solver succeeded on **2,000/2,000** queries under tolerance 1; maximum recorded absolute error was **1.28e-14**.
- Across **12,000 selected slots per arm**, baseline similarity included **2,555** corrupted slots and filtered similarity included **0**. **353/2,000** paired prompts were identical because those baseline selections were already eligible.

These are structural detector and local numerical-solver results. No Gemini prediction or live advancement gate was tested. The method exploits this task's known noiseless linear structure; the result is not evidence of improved general memory management. Solver weights, raw numerical predictions, evaluator targets, and label sidecars are absent from the public diagnostic and never enter prompts.

## Preservation and replay

The offline verifier checked Phase 8.0 before and after computation. All **56** original frozen sources, **139** preserved original records, original private checkpoints/access metadata, and the Phase 8.0 scientific configuration remained unchanged. The canonical ledger still contains **1,944** charged attempts and the original **2,400** committed main predictions. All five reserved future stream IDs remain absent. No extension journal, allocation activation, or automation was created.

Executed validation:

```bash
.venv/bin/python -m pytest -q tests/consistency --junitxml=runs/consistency-phase81-tests-raw.xml
.venv/bin/python scripts/consistency/phase81.py --write-report
.venv/bin/python scripts/consistency/phase81.py
```

The final replay recomputed the diagnostic and matched its saved artifact and milestone identities. Protected baseline/configuration/ledger and Phase 8.1 artifact hashes and modification times remained unchanged. Existing Phase 8.1 records cannot be replaced by the command on mismatch. Raw test XML stays private; the public JSON preserves actual case outcomes. Socket access is denied by the verifier, and historical report writers were not rerun.

**Zero model requests were added. Phase 8.2, linked accounting and durable recovery, is next.**
