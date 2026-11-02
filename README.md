# U-Mem: Reliable Memory Retrieval under Noisy Feedback

Project documents: [final scope](PROJECT_SCOPE.md) and [phased implementation plan](IMPLEMENTATION_PLAN.md).

Phases 0–6 are complete: [all 24 main runs reached 100 predictions](reports/phase6_completion.md), using 1,944 cumulative requests. Phase 7 provides offline analysis and public replay; see the [final report](reports/final_report.md), [analysis definitions](docs/phase7_protocol.md), and [reproduction verification](reports/phase7_verification.json). The selected model remains `gemini-3.5-flash-lite` with medium thinking. The [frozen scientific protocol](reports/protocol_freeze.json), original failed results, and historical phase reports remain unchanged. No new model requests are needed for Phase 7.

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

Live execution requires `--live`, a live-stage configuration with an explicitly selected model, and a verified, model-matched local quota/free-tier record. The default offline/null-model configuration refuses live execution before key access. The recovery passed the task-validity gate and selected explicit settings in `configs/pilot.json` and `configs/pilot-runtime.json`.

See [Phase 3 verification](reports/phase3_verification.md) and [runner specification](docs/runner_specification.md). The implementation includes response caching, durable accounting, quota pauses, bounded retries, single-writer locking, and crash recovery. SDK tests use mocked HTTP and synthetic keys. These checks do not establish live Gemini availability or scientific performance.

## Phase 4 feasibility

```bash
.venv/bin/python scripts/check_feasibility.py
.venv/bin/python scripts/check_feasibility.py --live --report-only
```

The first command runs isolated offline tests. The second rebuilds the live report from persisted responses, with no key access or new requests. The completed `--live --run` check also reuses its saved responses without new calls. Do not delete the ledger or frozen plan to repeat an experiment.

The initial check consumed 21 requests: three numeric checks and six matched queries across no memory, clean memories, and corrupted memories. All 21 responses parsed. Mean absolute errors were 3.5950, 3.5950, and 4.1829, respectively. That initial setting failed the useful-signal gate; its report is preserved as a historical result.

The model is `gemini-3.5-flash-lite`; AI Studio showed free-tier ceilings of 15 RPM, 250,000 input TPM, and 500 RPD. These are account limits, not guaranteed sustainable throughput or remaining daily capacity. The API key and Colab access files remain unchanged. See [feasibility specification](docs/feasibility_specification.md) for the original design, gating, scheduling history, restart rules, and redacted quota verification.

## Phase 4 recovery and pilot initiation

The separately frozen [recovery protocol](docs/phase4_recovery_protocol.md) compared reasoning-enabled Gemini with Gemma on the first three queries of development-001. Gemini's nine outputs parsed and passed the gates: no-memory MAE 1.4255, clean MAE 0.5566, corrupted MAE 0.9838. Gemini used medium thinking with an 8,192-token generation cap. Gemma returned HTTP 500 and then 503, exhausting the single shared retry allowance; no Gemma prediction-quality conclusion is possible.

Recovery used 11 calls, so Phase 4 ended at **32/40**. The original failed reports were retained and hash-checked. This is a tiny development feasibility result, not evidence that additional reasoning caused the improvement: recovery also used a different development stream.

```bash
.venv/bin/python scripts/recover_phase4.py
.venv/bin/python scripts/recover_phase4.py --report-only
```

The first command runs recovery tests offline; the second rebuilds its report from persisted results without reading credentials or sending requests.

The pilot uses fresh development-002 and development-003 streams, each with 50 queries, and similarity, history deletion, utility-UCB, and reversible retrieval. Its initial prefix committed one step in each of eight independent runs, using two physical requests and six cached responses. At initiation, the shared ledger recorded **34 requests consumed, 2,966 remaining**; the cumulative pilot ceiling remained 500. This historical prefix established checkpoint continuity; current completion and freeze status are reported in the Phase 5 section below.

```bash
.venv/bin/python scripts/start_pilot.py --live --steps 1
```

Repeating that prefix commits no extra steps or requests. Increasing `--steps` continues all eight runs toward their 50-step targets under the persisted controls and shared ledger. Pilot settings, quotas, data seals, and source provenance are frozen in `runs/pilot-plan.json`; changing them cannot silently resume those existing runs. See [pilot initiation](reports/phase5_start.json).

## Phase 5 full pilot

Completed: 400/400 noisy-feedback predictions, 16/16 exact-feedback control steps, and 18/18 memory-control records; all normal predictions parsed. Reversible retrieval scored 34/100 successes, utility-UCB 33/100, similarity 35/100, and history deletion 25/100. This small pilot supports proceeding with the frozen comparison; it does not demonstrate controller superiority. There were three suppressions, five reconsiderations, and no restorations; two suppressed entries had correct stored outputs. See the [verification and limitations](reports/phase5_verification.md).

The full continuation preserves the eight original run IDs, checkpoints, settings, and frozen scientific sources. It uses balanced prefixes through all 400 prediction steps, plus fixed clean-memory and small exact-feedback controls. Eight unused Phase 4 planning units are explicitly reassigned to those controls: 32 consumed feasibility + 400 normal + 28 control + 40 extra attempts = 500 maximum. Exact cache savings remain unused.

```bash
.venv/bin/python scripts/run_phase5.py --live
.venv/bin/python scripts/analyze_phase5.py --freeze
```

The first command resumes the fixed pilot and controls. The second audits all selections, request identities, scores, feedback, policy events, and final states offline, then writes `reports/pilot.md` and `reports/protocol_freeze.json`. Fresh final-evaluation manifests are generated only if all predeclared gates pass; no final inference is part of Phase 5. A blocked or inconclusive freeze decision is reported explicitly.

Progress is checkpointed in `runs/phase5-progress.json` and the canonical ledger. The original Phase 4 result files are immutable snapshots: avoid rerunning the original `check_feasibility.py` report writer after the recovery has been frozen, because rewriting those snapshots would invalidate their recorded hashes. The separate recovery and Phase 5 analyzers write their own reports.

## Phase 6 main experiment

The implemented grid contains 24 independent runs: four policies × three sealed evaluation streams × exact/noisy feedback, each with 100 queries. A frozen rotating schedule advances every run by one query before the next query index. The unchanged local controls allow at most 3 RPM, 12,000 bounded input TPM, and 450 requests per Pacific day. A quota pause retains the exact next slot; daily resumption preserves each policy's state and the shared cache.

```bash
.venv/bin/python scripts/verify_phase6_recovery4.py --require-complete    # completed 2400-prediction integrity gate
```

The original runner supports `--prefix N` and `--max-new-attempts N`; the amendment-aware continuation above resumes the full frozen schedule until its next quota pause, terminal stop, or completion. Neither path resets the run or budget. Two workers cannot own the main grid concurrently. The original full offline mock covers all 2,400 steps, simulated daily resets, failures, ambiguous crashes, cache replay, invalid text, allocation boundaries, and independent exact/noisy state. Its 262-test checkpoint is retained in [phase6_tests.xml](reports/phase6_tests.xml); the recovery expansion passes 275 tests in [phase6_recovery_tests.xml](reports/phase6_recovery_tests.xml).

The persisted main allocation is at most 2,400 first attempts plus 100 shared extra attempts, with three attempts per episode and the original 3,000 cumulative cap. Main performance comparisons are deferred to Phase 7; current reports expose coverage, parsing and integrity. **An integrity-passing partial batch is incomplete.** Only all 24 × 100 verified episode records complete Phase 6.

Keep the earlier `reports/protocol_freeze.json` and `reports/phase5_verification.json` as historical frozen snapshots. After Phase 6 starts, use its own verifier rather than rerunning prior-phase report writers: those writers include current ledger totals and could rewrite a frozen input. The Phase 5 freeze's `main_inference_executed: false` describes its creation time; current execution status is in `runs/phase6-progress.json` and the Phase 6 verification report.

### Historical execution checkpoints

The following dated records describe earlier checkpoints. The final state is [2,400/2,400 verified predictions](reports/phase6_completion.md), with four individually authorized retry amendments, including [query 92](docs/phase6_recovery4.md). The Phase 6 recurring follow-up was deleted after completion.

On 30 October, execution stopped at 429 predictions after three timeouts for evaluation-001 / exact / utility-UCB, query 18. The user authorized one delayed additional attempt for that query alone. It succeeded, adding one valid prediction and one request (571 → 572 cumulative). The other 429 saved records, original three charges, and all frozen source/manifests/settings remain intact. See the [bounded amendment](docs/phase6_recovery.md), [recorded authority](reports/phase6_recovery_amendment.json), and [recovery verification](reports/phase6_recovery.md). All other queries retain three attempts; there is no fifth attempt or general retry relaxation. The original verifier remains unchanged and flags that documented fourth attempt; use the amendment-aware commands above. That recovery checkpoint passed **275 tests**; its source and authority remain preserved below the later amendments.

On 31 October, a different three-timeout stop occurred at 1,009 predictions: evaluation-000 / exact / reversible, query 43. The user separately authorized one fourth attempt for that episode. It returned a valid numeric output and committed exactly once, advancing coverage to 1,010 and cumulative requests from 978 to 979. The first exception, all 1,009 saved records, all original charges, and frozen settings/manifests remain intact. Both named episodes have a maximum of four attempts; every other episode retains three and no fifth is authorized. See the [second amendment](docs/phase6_recovery2.md), [recorded authority](reports/phase6_recovery2_amendment.json), and [verification](reports/phase6_recovery2.md). The v2 checkpoint passed **285 tests**; its commands/verifier remain preserved as history. Current v3 continuation and audit commands appear above.

After a further three-timeout stop at 1,244 predictions, the user requested continuing and completing the current daily batch. A third named exception covers only evaluation-002 / exact / reversible, query 52. Its fourth attempt returned a valid numeric output and committed once, advancing coverage to 1,245 and cumulative usage from 1,143 to 1,144. See the [third amendment](docs/phase6_recovery3.md) and [recovery verification](reports/phase6_recovery3.md). All previous authorities and records remain intact. Only these three named episodes may have four attempts; every other episode retains three. The latest suite passes **295 tests**. Use the v3 commands above; historical commands/verifiers remain preserved. The v3 CLI also accepts `--max-new-attempts N`, counting the recovery and all later normal/retry reservations within that invocation. The current batch is bounded to 285 additional requests, filling the remaining 450-request Pacific-day allowance if no new stop occurs.

That bounded Pacific-day batch completed normally: **285 additional requests, 411 additional predictions, and 450/450 recorded quota-window requests**. Its final audit passes with no new transport failures or parse failures. Coverage at that checkpoint is **1,655/2,400**, with 745 remaining; the main study is still incomplete. The worker exited and the daily continuation remains active. See the [completed batch report](reports/phase6_batch_2026-10-31.md) and [accounting checks](reports/phase6_batch_2026-10-31.json).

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

## Phase 7 analysis and reproduction

```bash
.venv/bin/python scripts/summarize_results.py
.venv/bin/python scripts/verify_phase7.py
# To verify using a separately installed pinned environment:
.venv/bin/python scripts/verify_phase7.py --python /absolute/path/to/fresh-venv/bin/python
```

Analysis first requires the complete four-amendment Phase 6 audit, then independently regenerates streams and replays parsed predictions, selections, scores, feedback, events and states offline. The primary noisy-feedback reversible-minus-UCB contrast uses three paired streams and the frozen 10,000-resample, seed-777 exploratory bootstrap. Invalid text remains failure, MAE excludes invalid outputs with denominators retained, and unrestored suppression episodes remain censored. No API key or model call is used.

Outputs include `reports/main_results.csv`, all paired effects, five PNG/SVG figures, `reports/final_report.md`, a sanitized replay input, and `reports/phase7_reproducibility.tar.gz`. The archive excludes the ledger, credentials, local quotas, raw response caches, and evaluator sidecars. See `REPRODUCE.md` inside it for standalone commands. The verification report records byte-identical artifact replay and the isolated mock-provider restart test. Phase 8 extensions remain outside the completed core study.
