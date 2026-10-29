# Experiment runner and Gemini boundary

**Implementation:** Phase 3, runner/response schema 1.  
**Validation:** Offline mocks, real process termination, and the installed SDK using mocked HTTP. Initial Phase 4 [failed its task-validity gate](../reports/feasibility.md); the separate [reasoning-enabled recovery passed](../reports/phase4_recovery_verification.md), and the four-policy pilot has started.

## Commands and state locations

The default runner is an offline mock. It installs a network/DNS guard and uses an isolated simulation ledger:

```bash
.venv/bin/python scripts/run_experiment.py --run-id example-mock-v1 --policy reversible --steps 2
.venv/bin/python scripts/run_experiment.py --run-id example-mock-v1 --policy reversible --steps 2
.venv/bin/python scripts/verify_runner.py
```

`--steps` limits the committed prefix of the stream. Repeating a prefix already completed performs no new prediction; increasing the limit continues from saved state. Omit it to process the entire stream. A partial prefix reports `step_limit`; a complete stream reports `completed`.

Mock data lives under `runs/mock-experiments/experiment-ledger.sqlite3`. Its reservation/dispatch numbers are **simulated**, not Gemini use. The verification command uses disposable simulation workspaces and records production budget before/after in `reports/phase3_offline.json`.

Live mode requires explicit `--live`, a live-stage experiment configuration with an explicit model, and local quota metadata containing model-matched limits, a timestamp, `source: ai_studio`, and `free_tier_confirmed: true`. The default configuration remains offline with `model_id: null`, so it refuses live execution before reading credentials. Phase 4 saved verified AI Studio limits and its recovery selected `gemini-3.5-flash-lite` with medium thinking. The pilot-start command recomputes the recovery gates before constructing a provider. The original access-probe path is documented in [feasibility specification](feasibility_specification.md); the separate recovery is in [recovery protocol](phase4_recovery_protocol.md).

Live execution always uses the canonical `runs/experiment-ledger.sqlite3`; there is no CLI argument to replace its path. The runtime controls live in `configs/runtime.json`; the local quota example remains explicitly unverified. All runtime and quota records use strict schemas.

## Frozen run identity

Each run records the full experiment/runtime/quota configuration, actual policy parameters and ablation flag, policy signature, provider namespace, model/settings, prompt version, stream/evaluator hashes, Python/dependency versions, and source hashes. Benchmark settings must agree with the sealed stream recipe.

Changing these inputs requires a separate run ID; resuming the old ID is rejected. Reassigning controls on an already constructed runner also fails. The same run ID can extend its requested prefix because execution chunk size does not change the scientific configuration.

The policy sees only public query/bank records and observed feedback. The provider receives only the rendered prompt, model/decoding controls, and optional thinking budget. Hidden targets and masks remain in the evaluator/runner boundary.

## One worker and atomic persistence

`runner.lock` is an OS-managed exclusive lock held through an invocation, including dispatch and waiting. A second runner for that ledger exits with `WriterBusy`. Process termination releases the lock automatically.

The runner adds tables to the existing budget database for run manifests/states, episodes, attempt links, dispatch accounting, response blobs, and exact-request cache references. Nested budget operations use SQLite savepoints inside the enclosing transaction. Durable reservations are never refunded.

The sequence for a new task is:

1. Load the committed policy state and next query; select and render canonical demonstrations.
2. Persist the pending episode with its selection, prompt, request digest, and original state digest.
3. Reuse an exact completed response if available. Otherwise enforce size/rate/attempt limits.
4. Atomically reserve one budget unit and link the attempt to the pending episode.
5. Commit a dispatch marker and quota reservation, then issue a one-use dispatch ticket.
6. The provider atomically claims that ticket before sending its single request.
7. Persist the response, available usage, success status, and cache reference together.
8. Parse/evaluate locally and pass only observed feedback to the policy.
9. Atomically commit the episode result, events, response reference, and next policy state.

A result cannot be committed twice against an advanced state. A failed transaction rolls back both the episode result and the state update. A response saved earlier can be replayed locally without another inference.

## Recovery behavior

| Interruption | Resume behavior |
|---|---|
| Before reservation/dispatch | Resume the pending episode; no prior unit consumed |
| After a committed reservation, before dispatch | Reuse the still-reserved attempt |
| After dispatch with no persisted response | Mark the attempt ambiguous and charge it permanently; bounded retry uses a new attempt |
| After response persistence | Replay parsing, feedback routing, and state update locally |
| During episode/state transaction | Roll back both; replay the saved response |
| After episode/state commit | Continue at the next step; never apply that feedback twice |

The implementation does not promise exactly-once external inference. A server may have completed a request whose response was lost. That ambiguity is recorded, token usage may be unavailable, and the original attempt stays charged.

## Exact-response cache

Cache identity includes provider/adapter/SDK namespace, exact prompt bytes, model identifier, temperature, maximum output tokens, and optional thinking budget or explicit thinking level. A non-null level changes the fingerprint; omitted levels retain legacy fingerprints. Different selected examples or generation settings therefore require different requests. A changed scientific run can reuse a completed response only when its wire-generation inputs are identical.

Cached episodes reference the original attempt; they do not create a new request reservation or quota dispatch. The response is evaluated using the current run's truth/feedback condition. A malformed but completed answer is also a completed response: it is not silently repaired through another generation call.

`cached_episodes` is local response reuse. It is distinct from server-reported `cached_input_tokens`.

## Gemini SDK boundary

The key is read only while constructing `GeminiProvider`, from the retained owner-only key file. The module does not read credentials or create clients at import time. No key value is placed in the run configuration, database, request hashes, CLI arguments, or reports.

The adapter fixes the Developer API endpoint and API version, explicitly disables Vertex/enterprise routing, and uses the installed SDK with `HttpRetryOptions(attempts=1)`. HTTP redirects, automatic function calling, and continuation are disabled; the runner owns retries. Each dispatch ticket can be claimed once, preventing reuse for another provider request.

The installed SDK's retry options define attempts as including the original call; official troubleshooting documentation also describes automatic retries. This was checked in local SDK source and verified by counting actual mocked HTTP requests. [SDK documentation](https://googleapis.github.io/python-genai/), [Gemini troubleshooting](https://ai.google.dev/gemini-api/docs/troubleshooting).

The adapter reads visible text rather than thought parts. It records reported input, output, thinking, total, cached-input, and tool-input token counts, latency, and finish reason. Missing counters remain `null`, not assumed zero. A short visible answer is not treated as proof of low total token use. Recovery verified Gemini medium thinking with actual token metadata; Gemma high/enabled serialization was checked offline, but live Gemma returned HTTP 500/503 without task outputs. Thinking budgets and levels are mutually exclusive.

SDK errors become closed error categories. Raw exception messages, response bodies, request headers, and key values are not stored or printed. Completed invalid text is recorded as a task failure with its parse category, while the HTTP attempt remains successful. Transport failures do not update policy evidence.

## Limits, pauses, and retries

- The original cumulative budget ceilings apply: 40 through feasibility, 500 through the pilot, 3,000 overall.
- Per-episode attempt count is persisted, defaulting to three. Restart does not reset it.
- Runtime defaults: 30-second HTTP timeout, bounded exponential backoff starting at one second and capped at 15 seconds, 16,000 prompt bytes, and the experiment's configured output-token cap.
- Long server retry delays return a paused status with a wake timestamp rather than blocking the worker indefinitely.
- Minute/day request usage and conservative input-token reservations persist across runs for the same model. Daily windows use Pacific calendar dates, including DST. [Quota documentation](https://ai.google.dev/gemini-api/docs/rate-limits).
- Input-token reservation is prompt UTF-8 byte length plus 128 tokens of configured overhead. This deliberately conservative estimate may reduce usable throughput; it is not an exact tokenizer guarantee. Actual input usage raises the reservation if necessary, and an estimate exceedance stops further dispatch for inspection.
- Input-token window checks, prompt-byte bounds, and API output limits are enforced. Unknown thinking usage and lost-response token counts are reported as unknown; no exact global token-cost guarantee is claimed.
- Structured per-day quota errors pause until the next Pacific reset. Structured per-minute limits can receive bounded retries. Unknown or zero-capacity quota evidence stops instead of being guessed to be a short-term throttle.
- Permission and invalid-request errors stop immediately. A stopped run requires `--retry-stopped` after its cause is resolved; this does not reset the per-episode cap. Ordinary timed pauses can resume after their wake time.
- Limits track this ledger's own calls. Other software using the same project can consume shared server quota; server error handling remains necessary.

## Local/Colab handoff

Only one host may execute the experiment at a time. Stop the runner, let it close its database connection and release the lock, then transfer a consistent canonical database/checkpoint copy together with matching source, dependencies, and sealed stream artifacts. Provision credentials separately through the retained access boundary. Confirm hashes and committed step counts before continuing.

Do not run local and Colab workers concurrently against independent database copies. A filesystem lock cannot coordinate two separate copies. No remote handoff or Colab compatibility claim is made by Phase 3; the tested environment remains the local Python 3.13 CPU setup.
