# Phase 0 verification

**Verified:** 28 October 2026, Asia/Kolkata.  
**Result:** Phase 0 implemented and verified offline.  
**Gemini requests:** 0 reserved; 0 dispatched; 3,000 global units remaining.

## Implemented foundations

| Phase 0 requirement | Implementation | Verification |
|---|---|---|
| Separate project environment | `.venv/`, `pyproject.toml`, `requirements.lock.txt` | CPython 3.13.2, macOS ARM64, 8 logical CPUs; dependency imports and headless plotting succeed |
| Preserve Colab and Gemini access | Existing helpers and access files retained; report checks metadata only | Size, modification timestamp, and permissions match the pre-implementation metadata snapshot |
| Strict configuration | `umem/config.py`, `configs/phase0.json` | Invalid counts/rates, missing seeds, duplicate JSON fields, unknown sections, invalid models, and budget enlargement rejected |
| Immutable policy contracts | `umem/contracts.py` | Duplicate IDs, inconsistent dimensions, mutable containers, nonfinite inputs, and invalid feedback rejected |
| Separate evaluator truth | `umem/evaluation_contracts.py` | Public records exclude hidden mapping, true targets, corruption labels, and true feedback; evaluator records cannot enter a public memory bank |
| Independent seed namespaces | `umem/seeds.py` | Reproducible PCG64 streams; changing/advancing policy randomness does not change exogenous draws |
| Persistent cumulative budget | `umem/budget.py`, canonical ignored `runs/experiment-ledger.sqlite3` | Restart, stage/run changes, abrupt process exit, illegal transitions, duplicate reservations, and concurrent processes tested |
| Secret-safe output boundary | Strict configuration, `umem/security.py`, metadata-only checks | Synthetic API keys, bearer tokens, key/value credentials, private-key blocks, and exception text redacted |
| Offline environment and manifest | `scripts/check_environment.py`, `umem/phase0.py` | Network/DNS audit guard, zero ledger delta, source/configuration/dependency hashes and seed signatures |
| Ignore private runtime artifacts | `.gitignore` | Project environment, runs, caches, secrets, and actual local quota configuration excluded |

The project directory had approximately 14 GiB available before dependency installation. The environment report records the free bytes at its own verification time; available disk space may change independently.

## Test evidence

**55 tests passed; 0 failures; 0 errors.**

The concurrent-reservation test starts nine independent processes against a five-unit pilot ceiling. Exactly five reserve successfully and four are blocked. The crash test exits a subprocess immediately after a committed reservation and confirms that reopening the ledger retains the charged unit. All budget tests use temporary ledgers and synthetic model names, never the production ledger or Gemini service.

Additional checks passed:

- `pip check`: no broken requirements.
- Every installed package in `requirements.lock.txt` matches its exact pinned version.
- Current source-file hashes match `manifests/phase0_offline.json`.
- A new headless plotting process builds its font/cache data inside temporary project-local paths without requiring writable global font directories.
- The existing key, SSH pair, OAuth/session files, and two access helpers retain their original file metadata. No credential content was read for this check.

## Verified environment

| Component | Version |
|---|---|
| Python | 3.13.2 |
| SQLite | 3.45.3 |
| NumPy | 2.5.4 |
| Gemini SDK (`google-genai`) | 2.33.0 |
| Matplotlib | 3.11.2 |
| pytest | 9.1.1 |

The selected NumPy release requires Python 3.12 or newer. This dependency lock has been verified on this Mac's ARM64 environment. A separate Colab/Linux compatibility check remains necessary before moving execution there; no remote runtime or credential configuration was changed.

## Configuration and budget behavior

- Default stage is `offline`, with `model_id: null`. Live execution is refused unless a live stage and explicit model are supplied to the live-configuration guard.
- Benchmark defaults are six dimensions, a 24-entry bank, six retrieved examples, and five corrupted entries (20.8%). These are configuration values; task generation belongs to Phase 1.
- Candidate-controller defaults are provisional development settings, not frozen scientific conclusions. Policies themselves belong to Phase 2.
- Cumulative ceilings are 40 feasibility units, 500 units through the pilot, and 3,000 overall.
- A reservation consumes a unit permanently. Cancellation, failure, ambiguity, or a crashed process never refunds it. This may conservatively overcount a reservation that never reached the network.
- Persisted limits cannot be changed by reopening a ledger with different limits. New run names and restarts retain the same count.
- Every production experiment command must use `open_project_ledger`, which fixes the path independent of run/stage. A custom path is available only at the library boundary for isolated tests.
- The ledger records attempt identity, request hash, model, state, time, token usage, and categorized errors. It does not accept raw prompts, raw exception messages, or credentials.
- HTTP dispatch, automatic-SDK-retry control, response persistence, and transactional episode/policy recovery remain Phase 3 work. The ledger alone cannot account for requests sent outside that future provider boundary.

## Re-run verification

From the project directory:

```bash
.venv/bin/python -m pytest -q --junitxml=reports/phase0_tests.xml
.venv/bin/python scripts/check_environment.py
.venv/bin/python -m pip --no-cache-dir check
```

The check command uses a network/DNS audit guard, creates no Gemini client, reads no credential content, and refreshes the environment report and offline manifest. Project-local cache settings apply only to the verification process. The JSON verification summary and this report record the checks performed for this implementation.

## Evidence files

- [Environment report](phase0_environment.json)
- [Verification summary](phase0_verification.json)
- [JUnit test results](phase0_tests.xml)
- [Offline source/configuration manifest](../manifests/phase0_offline.json)
- [Pinned dependency set](../requirements.lock.txt)

## Phase boundary

All Phase 0 exit criteria are satisfied. No numerical task streams, retrieval-policy implementations, model predictions, or research results are claimed. Gemini authentication, free-tier model availability, actual quotas, and remote SSH connectivity have not been exercised by this phase. Phase 1 can now build the benchmark and exact evaluator on these foundations.
