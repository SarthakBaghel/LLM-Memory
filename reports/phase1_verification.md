# Phase 1 verification

**Verified:** 28 October 2026, Asia/Kolkata.  
**Result:** Phase 1 benchmark, stream tooling, prompts, and evaluator implemented and verified offline.  
**Tests:** 113 passed, including the existing Phase 0 suite.  
**Gemini usage:** 0 reservations, 0 dispatches, 3,000 global units remaining. Model remains unselected.

## Implemented components

| Requirement | Implementation | Evidence |
|---|---|---|
| Independent stream families | `umem/benchmark.py`, existing namespaced PCG64 seeds | Distinct family/index mappings and data; fresh-process determinism checked with different Python hash seeds |
| Six-dimensional hidden mapping | Uniform coefficients in `[-2,2)`; targets computed with `math.fsum` | Targets independently checked against displayed, rounded inputs |
| Public/evaluator separation | Public stream records and separate evaluator sidecars | Public payload excludes hidden weights, target labels, corruption identities, feedback masks, and seed provenance; public loader never opens sidecars |
| Controlled memory corruption | Five seeded entries shifted by `+3` or `-3` times the success tolerance | Exactly five changed outputs; mapping, inputs, queries, and masks unaffected by corruption-count changes |
| Independent feedback corruption | Exact-count seeded flip masks | Ten flips per 50-query development stream; twenty per 100-query fixture; changing feedback quality changes no public inputs or targets |
| Canonical numerical retrieval | `umem/retrieval.py` | Cosine normalization, deterministic ID tie-breaking, zero-vector convention, dimension checks, and overflow-resistant scaling tested |
| Common prompt renderer | `umem/prompts.py` | Identical selected sets produce identical text regardless of policy scores, roles, or selection order; numerical precision preserved |
| Strict parsing and scoring | `umem/evaluator.py` | Numeric/exponent forms, missing/malformed/nonfinite/out-of-range output, malicious text, exact threshold boundaries, and feedback flips tested |
| Numerical solvability diagnostic | `umem/diagnostics.py` | Known linear-system recovery, corrupted-output effects, and retained rank-deficient fixtures tested |
| Versioned sealed artifacts | `umem/stream_io.py` | Byte reproduction, round-trip regeneration, corruption detection, canonical paths, no overwrite, and failed-publication cleanup tested |
| Offline preparation CLI | `scripts/prepare_streams.py`, `umem/prepare.py` | Actual generation and verification of two development streams; no budget change; evaluation diagnostics forbidden |

No adaptive policies or live inference runner are implemented by this phase. Basic nearest-neighbor selection exists only as the shared retrieval utility and numerical-diagnostic selection rule.

## Benchmark definition

Defaults inherit dimensions, counts, tolerance, and seeds from `configs/phase0.json`. Additional distribution choices live in `configs/benchmark.json`.

- Each stream has an independently sampled hidden six-dimensional linear mapping.
- Inputs are drawn from an equal mixture with scalar centers `-0.5`, `0`, and `0.5`, using standard deviation `1` for each feature.
- Features are rounded to three decimal places **before** targets are computed. Targets use those exact displayed feature values.
- Clean bank outputs have no base noise. Five of 24 stored outputs receive seeded signed perturbations of magnitude `3.0`, with the current success tolerance `1.0`.
- The five-of-24 corruption fraction is **20.8%**, rather than claiming an exact 20% for this bank size.
- Initial-bank and query input vectors are unique and disjoint within a stream. Sampling retries only resolve duplicate displayed inputs; no query is filtered based on prediction quality or matrix conditioning.
- Feedback flip counts use nearest-integer rounding with ties upward. The flip mask is fixed before any prediction and shared across methods using the stream.
- Policy seed changes do not affect generated data, evaluator records, provenance hashes, or exported bytes. Policy seeds are excluded from generation provenance.

These are explicit reconstruction choices. They do not reproduce the original paper's reported model, bank size, task count, or numerical results.

## Generated development artifacts

| Stream | Memories | Queries | Corrupted entries | Feedback flips |
|---|---:|---:|---:|---:|
| `development-000` | 24 | 50 | 5 | 10 |
| `development-001` | 24 | 50 | 5 | 10 |

Each stream has three linked files:

1. `manifests/development/development-NNN.json`: public numerical examples and query inputs.
2. `runs/streams/development/development-NNN/evaluator.json`: ignored, owner-only evaluator data and reproducibility recipe.
3. `manifests/development/development-NNN.seal.json`: canonical paths and hashes for public data, evaluator data, and the generation recipe.

The private sidecars are mode `0600` within mode `0700` stream directories, beneath the project's private `runs/` directory. Public artifacts are never silently overwritten. The seal is published last, and loaders require it. Seals provide integrity checks, not protection against someone deliberately rewriting content and recomputing its hashes.

Keep sidecars and public manifests together in durable local state. The privileged loader verifies hashes and exact regeneration under the pinned runtime. The public loader can load only the public records without reading hidden data.

## Numerical diagnostic results

For each query, select the same six nearest memories and fit a local least-squares model. The clean-output diagnostic replaces selected outputs with evaluator-only true values; the stored-output diagnostic uses the actual stored values.

| Stream | Rank-deficient selections | Maximum condition number | Clean-output maximum error | Stored-output fit MAE |
|---|---:|---:|---:|---:|
| `development-000` | 0 / 50 | 1,153.42 | `1.02e-13` | 8.5843 |
| `development-001` | 0 / 50 | 320.60 | `7.99e-15` | 5.8950 |

All 100 selected matrices had rank six, and all queries were retained. The diagnostics show that the clean local systems are numerically solvable and that perturbed outputs can substantially affect an exact fit. Ill-conditioned systems can amplify those perturbations.

**These are privileged numerical diagnostics, not Gemini predictions, task-success results, or evidence that U-Mem improves retrieval.** Whether a free Gemini model can use the numerical demonstrations effectively remains the Phase 4 task-validity check.

See [complete diagnostics](phase1_diagnostics.json) and [public prompt example](phase1_prompt_example.txt).

## Evaluation-data handling

The generator supports a separate `evaluation` family, sealed export, and verified reload. This path is tested with temporary fixtures; development diagnostics explicitly reject evaluation streams.

Main-study evaluation streams have **not** been generated in this workspace. Their generation command is documented in [the evaluation directory](../manifests/evaluation/README.md) for use after Phase 5 freezes development choices. The generator does not need model predictions to seal a stream and emits no evaluation-diagnostic report.

Family separation and immutable records are application boundaries against accidental leakage; they are not an adversarial process sandbox. Future policies must continue receiving only public records and observed feedback through the defined interface.

## Output and evaluation conventions

- Every normal prompt contains six demonstrations and a query. The no-memory diagnostic requires an explicit opt-in.
- Presentation order is recomputed from public similarity and stable IDs, independently of internal policy scores. The renderer returns the canonical selection for future persistence and feedback routing.
- Example outputs use round-trip-safe `.17g` formatting. Inputs use the configured fixed decimal precision; rendering refuses to silently round an input to a different value.
- Only one finite numeric response is accepted. Code, explanations, JSON strings, code fences, NaN/infinity, excessive length, and float64 overflow/underflow are rejected. Parsing never evaluates response text.
- Success is an inclusive absolute-error comparison using decimal representations, avoiding binary-subtraction artifacts at the tolerance boundary. Absolute errors are retained as decimal strings, including errors outside float64 range.
- Invalid or missing text from a completed inference is an unsuccessful task response with a separate parse-error category. A later transport failure must remain pending at the runner boundary and must not be passed to this evaluator as a model response.
- Only `ObservedFeedback` goes to a policy. A designated feedback flip can invert either a successful or failed task outcome, including a format failure, without changing the evaluator's true result.

## Verification performed

```bash
.venv/bin/python -m pytest -q --junitxml=reports/phase1_tests.xml
.venv/bin/python scripts/prepare_streams.py --family development --streams 2 --queries 50
.venv/bin/python scripts/prepare_streams.py --family development --streams 2 --queries 50 --verify-only
.venv/bin/python scripts/check_environment.py
.venv/bin/python -m pip --no-cache-dir check
```

The generation command was executed once; subsequent checks used `--verify-only`. All 113 tests passed, dependencies remain consistent, and the Phase 0 environment checker still passes with zero budget delta. Credential contents were not read; retained access-file sizes, modification times, and modes match the earlier preservation snapshot.

## Evidence and exit criteria

- [Verification summary and source/artifact hashes](phase1_verification.json)
- [JUnit results](phase1_tests.xml)
- [Numerical diagnostic summaries](phase1_diagnostics.json)
- [Development stream 000](../manifests/development/development-000.json)
- [Development stream 001](../manifests/development/development-001.json)

Phase 1 exit criteria are satisfied: versioned development data, a sealed evaluation generator, exact scoring, common prompts, and numerical diagnostics are available and verified without model access. The remaining work begins with Phase 2's adaptive policies and state-transition behavior.
