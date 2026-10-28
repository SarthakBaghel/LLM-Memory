# U-Mem: Reliable Memory Retrieval under Noisy Feedback

Project documents: [final scope](PROJECT_SCOPE.md) and [phased implementation plan](IMPLEMENTATION_PLAN.md).

Phases 0–4 are implemented and verified. Gemini access and numeric parsing work, but Phase 4's scientific gate failed: clean demonstrations did not improve mean absolute error over no memory. Phase 5 has not started. See the [feasibility report](reports/feasibility.md) and [Phase 4 verification](reports/phase4_verification.md).

## Local setup and offline verification

The verified runtime is CPython 3.13 on macOS ARM64. The current dependency set requires Python 3.12 or newer. Dependencies are pinned in `requirements.lock.txt`; Linux/Colab compatibility has not yet been verified.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/check_environment.py
.venv/bin/python -m pip check
```

The check command blocks network connections and DNS, imports the CPU dependencies without creating a Gemini client, checks credential **metadata only**, and writes:

- `reports/phase0_environment.json`: runtime/dependencies, configuration, hashes, and request accounting.
- `manifests/phase0_offline.json`: reproducible offline configuration and source manifest.

The global ledger is `runs/experiment-ledger.sqlite3`, shared across run IDs and stages. Cumulative ceilings are 40 feasibility requests, 500 through the pilot, and 3,000 overall. Durable reservation units are never refunded. Responses and episode/policy state are now persisted transactionally in the same database. Do not delete it when resuming experiments. Its persisted limits cannot be enlarged by changing a configuration file.

`configs/phase0.json` retains its offline/null-model defaults. Phase 4 selected `gemini-3.5-flash-lite` for access checks and saved verified free-tier limits in ignored `configs/quotas.local.json`. Quota examples remain unverified templates.

## Phase 1 benchmark

Two 50-query development streams are available under `manifests/development/`, each with 24 initial memories, six demonstrations per query, five perturbed memory outputs (20.8%), and ten designated feedback flips. Hidden mappings, clean targets, corruption labels, and masks are stored separately under ignored `runs/streams/development/`.

Verify the existing streams without overwriting them:

```bash
.venv/bin/python scripts/prepare_streams.py --family development --streams 2 --queries 50 --verify-only
.venv/bin/python -m pytest -q --junitxml=reports/phase1_tests.xml
```

For a fresh checkout with no generated stream artifacts, omit `--verify-only` to generate them. Retain the public manifests, their `.seal.json` files, and local evaluator sidecars together. Seals prevent accidental content changes or overwrites; they are not an authentication mechanism. Dataset generation requires the pinned NumPy runtime for exact regeneration.

Distribution and perturbation choices are in `configs/benchmark.json`; dimensionality, bank size, retrieval count, tolerance, and seeds come from `configs/phase0.json`. Development defaults are provisional and must be frozen before final evaluation. Phase 4 tested the first six development queries; evaluation streams remain unused.

See [Phase 1 verification](reports/phase1_verification.md), [numerical diagnostics](reports/phase1_diagnostics.json), and [evaluation-stream preparation](manifests/evaluation/README.md). The least-squares diagnostic uses evaluator-only truth to check solvability; it is not LLM performance or evidence that our controller improves results.

## Phase 2 policies

Six policies are implemented: no-memory diagnostic, similarity, history deletion, smoothed utility, utility-UCB, and reversible suppression. The controller also supports a no-reconsideration ablation. State is immutable and explicitly initialized for a bank/stream; selections carry stale-state checks through rendering and observation. Old evidence is archived when an entry is restored.

```bash
.venv/bin/python -m pytest -q --junitxml=reports/phase2_tests.xml
.venv/bin/python scripts/verify_policies.py
```

The verification command runs scripted offline fixtures and writes `reports/phase2_offline.json`; it makes no Gemini calls. These fixtures test transitions and data flow, not predictive performance. See [policy specification](docs/policy_specification.md) for exact formulas, initialization, scheduling, checkpoint codecs, source-method adaptations, and the six-entry floor, and [Phase 2 verification](reports/phase2_verification.md) for evidence.

## Phase 3 runner

```bash
.venv/bin/python scripts/verify_runner.py
.venv/bin/python scripts/run_experiment.py --run-id example-mock-v1 --policy reversible --steps 2
```

The default runner uses a network-blocked mock and an isolated simulation ledger under `runs/mock-experiments/`. Repeat the same command to verify restart without extra dispatch. `--steps` is the target committed prefix; increase it to continue. Use a new run ID when source, model, settings, or data change.

Live execution requires `--live`, a live-stage configuration with an explicitly selected model, and a verified, model-matched local quota/free-tier record. The current offline/null-model configuration refuses live execution before key access. Actual account evidence is recorded by Phase 4; its failed task-validity gate currently blocks the pilot.

See [Phase 3 verification](reports/phase3_verification.md) and [runner specification](docs/runner_specification.md). The implementation includes response caching, durable accounting, quota pauses, bounded retries, single-writer locking, and crash recovery. SDK tests use mocked HTTP and synthetic keys. These checks do not establish live Gemini availability or scientific performance.

## Phase 4 feasibility

```bash
.venv/bin/python scripts/check_feasibility.py
.venv/bin/python scripts/check_feasibility.py --live --report-only
```

The first command runs isolated offline tests. The second rebuilds the live report from persisted responses, with no key access or new requests. The completed `--live --run` check also reuses its saved responses without new calls. Do not delete the ledger or frozen plan to repeat an experiment.

The completed check consumed 21 of its maximum 40 requests: three numeric checks and six matched queries across no memory, clean memories, and corrupted memories. All 21 responses parsed. Mean absolute errors were 3.5950, 3.5950, and 4.1829, respectively. Clean memories therefore failed the required useful-signal gate; no scale/tolerance search or pilot was started.

The model is `gemini-3.5-flash-lite`; AI Studio showed free-tier ceilings of 15 RPM, 250,000 input TPM, and 500 RPD. These are account limits, not guaranteed sustainable throughput or remaining daily capacity. The shared ledger has 2,979 of 3,000 units remaining, including 19 remaining within Phase 4. The API key and Colab access files remain unchanged. See [feasibility specification](docs/feasibility_specification.md) for the frozen design, gating, scheduling history, restart rules, and redacted quota verification.

## Retained Colab SSH and Gemini access

The Colab CLI, login/session state, SSH keys, Gemini API key, and access helpers have been retained.

From this directory, connect to the saved Colab session:

```bash
python3 scripts/umem_colab.py ssh -s umem-phase1
```

Check its status:

```bash
python3 scripts/umem_colab.py status -s umem-phase1
```

Colab access files are stored in `.cache/colab-state/`; the installed CLI is in `.cache/colab-cli/`. Colab sessions may expire and require reconnection.

The Gemini API key remains in `.cache/umem-secrets/gemini_api_key` with owner-only permissions. Read it directly from that file when needed; do not print it or commit it. To replace it using a hidden terminal prompt:

```bash
python3 scripts/configure_gemini_secret.py --replace
```

Cleanup was limited to this local project folder. Remote Colab and Google Drive files were not cleared.
