# Phase 8.1: fixed consistency selector

This milestone implements the selector in the [bounded plan](consistency_retrieval_test_plan.md), [phase guide](consistency_retrieval_execution_phases.md), and unchanged [Phase 8.0 scientific configuration](../configs/consistency/extension.json). It makes no API calls, activates no allocation, and leaves all five fresh reserved stream IDs untouched. The selector/execution freeze for a live experiment remains Phase 8.3.

## Implemented interface

`ConsistencySelector(public_bank)` fits the public 24-entry, six-dimensional bank once. Its immutable `audit` contains the bank identity, eligible IDs, reason, number of usable subset fits, and chosen draw index. It contains no coefficients, numerical solver prediction, residual score, truth label, or repaired output. `select(public_query)` returns six original `SelectedMemory` records in the existing cosine/ID order. `render(public_query)` uses the unchanged original renderer with three-decimal inputs and original stored-output formatting.

The selector accepts only the existing public `MemoryBank` and `Query` contracts. It has no evaluator or feedback argument and imports no evaluator, generator, or model provider. Its bank is immutable; new queries do not refit it or update eligibility. Bank container order does not affect its canonical identity or fitting order.

The fixed implementation uses PCG64 seed 1729 per bank, all 128 six-row draws, 2-norm condition cutoff `1e8`, first minimum of the median absolute residual, and inclusive residual cutoff `1e-7 * max(1,max(abs(stored_outputs)))`. There is no early exit at a perfect fit. The mask needs at least six entries with rank six. A finite least-squares refit is checked and discarded; it never expands the original mask or changes stored outputs. No expected number of corrupt memories is used by the selector.

Fit/consensus failures return baseline eligibility over all 24 entries, so retrieval remains the original six-example similarity selection. Reasons distinguish no usable subset, insufficient consensus, deficient consensus rank, failed refit, and non-finite refit. A malformed public-bank shape is a contract error rather than a substitute task or silent fallback.

`selection_geometry(public_bank, selection)` reports the selected matrix's rank and condition number separately. It is never called by the selection/prompt path and cannot add diversity or change ordering. Non-finite conditions are represented as null in public diagnostics.

## Offline diagnostic and verification

```bash
.venv/bin/python -m pytest -q tests/consistency

# Initial capture, using only the previously seen development 100–119.
.venv/bin/python scripts/consistency/phase81.py --write-report

# Recompute and compare with the saved Phase 8.1 records; no report overwrite.
.venv/bin/python scripts/consistency/phase81.py
```

The command validates Phase 8.0 before and after the diagnostic, holds original-worker exclusion during computation, and denies socket operations. It has no live option or model adapter. It regenerates the already-disclosed development 100–119 in memory, writes no stream manifests or evaluator sidecars, and never generates development 120–121 or evaluation 003–005.

Evaluator data enters only the separate diagnostic module after the public bank is fitted. It measures corruption rejection, selected corrupted slots, and local numerical least-squares accuracy; those solver coefficients/results never reach the selector or prompt. The public report exports aggregate errors and counts, hashes, and selection geometry, not raw targets, coefficients, per-query numerical predictions, or evaluator sidecars.

The diagnostic checks reproducibility of the previously reported 20-bank/2,000-query CPU result. It does **not** apply a live development gate or establish that Gemini improves. Perfect numerical accuracy instead illustrates the benchmark's known noiseless linear structure. No threshold search, new model probe, fresh stream inspection, or method selection is part of this milestone.

Saved artifacts are [diagnostic](../reports/consistency/phase81_diagnostic.json), [milestone identities](../reports/consistency/phase81_manifest.json), and [verification](../reports/consistency/phase81_verification.json). Existing records must match offline replay; the command refuses mismatches instead of overwriting them. Phase 8.0 and original-study historical records remain unchanged. Phase 8.2, linked accounting and recovery, is next.
