# Phase 3 verification

**Verified:** 28 October 2026, Asia/Kolkata.  
**Result:** Provider boundary and resumable runner implemented and verified offline.  
**Tests:** 187 passed, including all earlier-phase regressions.
**Production Gemini usage:** 0 reserved; 0 dispatched; all 3,000 request units remain.

## Implemented

- A live-capable Gemini adapter using the pinned SDK, explicit endpoint/settings, one SDK attempt, visible text extraction, token/latency metadata, and categorized failures.
- A one-use, database-backed dispatch ticket; reservation and dispatch are committed before a provider request.
- Shared SQLite persistence for responses, pending episodes, policy checkpoints, event logs, and exact-response cache references.
- Atomic reservation/linking and result/state commits, using savepoints inside budget transactions.
- OS-level single-writer ownership and immutable run identity checks across restart.
- Bounded retries, persistent attempt caps, quota/rate pauses, input/output controls, and Pacific daily reset accounting.
- A runner CLI that defaults to an isolated offline mock. Live mode remains gated by explicit model, live stage, and recorded free-tier/quota verification.
- A repeatable offline verification command and failure-injection fixtures.

See [runner specification](../docs/runner_specification.md) for exact controls, recovery semantics, caching, token-estimation limitations, and local/Colab handoff requirements.

## Crash/restart results

Each disposable fixture completes exactly one episode after resume:

| Failure point | Total mock calls | Simulated reservation units | Result |
|---|---:|---:|---|
| Before dispatch/reservation | 1 | 1 | Pending task resumes normally |
| After reservation | 1 | 1 | Existing reservation reused |
| After provider return, before response save | 2 | 2 | Lost response marked ambiguous; new bounded attempt |
| After response persistence | 1 | 1 | Saved response replayed locally |
| During state transaction | 1 | 1 | Partial result/state changes roll back together |
| After state commit | 1 | 1 | Completed episode is not applied twice |

Separate tests terminate an actual subprocess immediately after response persistence and during the SQL state transaction. Reopening the database recovers the saved response and commits the episode with zero additional provider calls.

The complete-stream fixture commits four tasks. Replaying the same requests in another run commits four cached episodes while retaining the original four request reservations. No extra calls are made for cached responses.

## Provider and operational tests

| Check | Result |
|---|---|
| Real SDK + `httpx.MockTransport` | Request formatting, fixed host, visible text, and reported token metadata verified with synthetic keys |
| Disabled automatic retries | Three runner attempts produce exactly three mocked HTTP calls, rather than hidden SDK retries |
| Disabled redirects | Default SDK HTTP transport has `follow_redirects=False`, verified without sending a request |
| Secret-safe failures | A synthetic API key echoed inside a permission error is absent from the SQLite dump |
| Invalid model text | One completed HTTP response becomes one task failure; no repair request |
| Timeout/network/transient/throttle | New attempts are charged; no policy feedback until a response completes |
| Permission/unknown quota/invalid request | Immediate stop; ordinary restart makes no new attempt |
| Daily quota | Task stays pending until Pacific reset; no feedback or premature retry |
| Retry/global budget exhaustion | Persistent caps stop requests without skipping the task |
| Minute request and token limits | Persistent gating before a new reservation/dispatch |
| Large retry delay | Paused timestamp returned without a long blocking sleep |
| Token-estimate exceedance | Actual usage retained and further dispatch stopped |
| Dispatch-ticket reuse | Second consumption rejected before another provider call |
| Failed reservation linkage | Entire reservation/link transaction rolls back before dispatch |
| Changed source/settings/data | Old run refuses incompatible resume |
| Concurrent worker | Second writer is refused |
| Default live configuration | Refused before constructing the client or reading real credentials |

All SDK HTTP traffic in tests is intercepted in memory. Synthetic keys and synthetic quota confirmations are confined to temporary test data; they do not assert that the user's live key, model access, or quotas have been verified.

## Resource accounting

`reports/phase3_offline.json` contains seven passing end-to-end checks and identical production budget snapshots before/after. Mock CLI runs use `runs/mock-experiments/` and label their counters as simulated; those counters do not subtract from the production allowance.

The real Gemini model remains unselected in `configs/phase0.json`. Actual free-tier availability, quota values, and numerical-task validity remain Phase 4 work. Optional thinking parameters are recorded but their compatibility with the eventual model is not claimed.

Input-token windows use a conservative byte-based estimate plus overhead, not an exact tokenizer. Server-reported counters are preserved, including unknown values. Lost responses have unknown token usage. No exactly-once external inference or exact total token-cost guarantee is claimed.

## Regression and preservation

- Phase 0 environment verification passes.
- Phase 1 sealed development streams and evaluator artifacts remain byte-identical and reload successfully.
- Phase 2's 11 offline policy checks still pass.
- Dependency consistency check passes; the environment is unchanged except for explicitly declaring already-installed `httpx` as a direct dependency.
- Retained credentials/access helpers have unchanged file metadata. Real credential contents were not read or modified; SDK tests read synthetic temporary key files only.
- Main evaluation streams remain ungenerated.

## Re-run

```bash
.venv/bin/python -m pytest -q --junitxml=reports/phase3_tests.xml
.venv/bin/python scripts/verify_runner.py
.venv/bin/python scripts/verify_policies.py
.venv/bin/python scripts/prepare_streams.py --family development --streams 2 --queries 50 --verify-only
.venv/bin/python scripts/check_environment.py
.venv/bin/python -m pip --no-cache-dir check
```

The runner smoke command uses disposable workspaces and leaves the production budget untouched. For a persistent mock run, use the example in the runner specification with a unique run ID; repeating the same committed prefix creates no new attempt.

Machine-readable evidence: [verification summary and source hashes](phase3_verification.json), [offline recovery checks](phase3_offline.json), and [full JUnit results](phase3_tests.xml).

## Phase boundary

Phase 3 exit criteria are satisfied: end-to-end offline execution, response-before-update recovery, atomic state commit, request accounting, caching, quota suspension, and bounded retries are implemented and tested. Live API checks and scientific performance experiments have not started.
