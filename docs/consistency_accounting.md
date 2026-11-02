# Phase 8.2: linked accounting and durable recovery

This milestone implements accounting from the [executable phase guide](consistency_retrieval_execution_phases.md) and unchanged [scientific specification](../configs/consistency/extension.json). It creates **no production journal, activation, model client, fresh scientific stream, or API request**. All executable integration checks use explicitly synthetic temporary workspaces.

## Original prefix and separate allocations

The original ledger stays immutable at 1,944 charged attempts. A live authority must reference its Phase 8.0 database/WAL fingerprints, source identities, private checkpoint identities, and metadata-only access inventory. Every reservation, dispatch, and ticket claim rechecks those identities. Credential contents and local quota files cannot be source-hash bindings. The journal never opens the original ledger for writing.

The linked totals are original charged attempts plus every extension reservation, including reserved, failed, ambiguous, and cancelled rows. Limits are persisted with the authority/configuration and rechecked rather than selected by run ID:

| Allocation | First episode attempts | Shared extras | Maximum attempts |
| --- | ---: | ---: | ---: |
| Development | 200 | 20 | 220 |
| Confirmation | 600 | 30 | 630 |
| Extension | 800 | 50 | 850 |
| Aggregate ceiling, all phases | | | 3,000 |

The worst permitted extension finishes at 2,794 total, with 206 unallocated. Cache savings do not add queries, enlarge extras, or fund another arm. Unused development extras cannot transfer to confirmation. Only the ten reserved run IDs and their fixed 50/100-query prefixes are accepted; run steps must commit sequentially. Every episode has at most three charged attempts. No original fourth-attempt exception is inherited.

Confirmation remains locked until all 200 development tasks are committed and the fixed gates pass. The transport layer computes the decision from stored scoring contracts: at least 95 valid outputs per arm, positive effects in both streams, at least five percentage points mean gain, no worse paired-valid MAE, and zero fallback. Success-count comparisons use integer arithmetic; paired errors use Decimal sums. Gate inputs remain evaluator results produced by the later scientific runner; this accounting audit does not independently reconstruct hidden task truth. That scientific replay belongs to Phase 8.3/8.6 integration.

## Worker exclusion, tickets, and atomicity

Worker lifetime holds the original `phase6-worker.lock`, original `runner.lock`, then extension `worker.lock`, in that order. Original locks use existing read-only handles. A read-only original SQLite transaction also stays pinned during the worker, preventing a normal rollback-journal writer from committing original changes during extension reservations. The immutable prefix is rechecked independently of those locks. Legacy live workflows are prohibited while the extension allocation is active; no local guard can account for unrecorded requests made outside these programs.

The extension SQLite database uses foreign keys, `synchronous=FULL`, and serialized `BEGIN IMMEDIATE` mutations. An attempt reservation and its linked event commit before dispatch. A dispatch row commits before its ticket can be consumed. The existing provider `DispatchTicket` callback verifies request fingerprint, namespace, active worker epoch, and unconsumed status. It rechecks quota limits, then atomically claims the ticket and records the current dispatch timestamp/Pacific day. The original preparation time stays in the event log. A delay crossing midnight therefore uses the actual claim day. A closed worker or reused/stale ticket cannot send another request; an orphaned dispatch retains its charge on recovery.

The append-only event chain records reservations, dispatches, claims, saved responses, failures, commits, pauses, resumes, and stops. An independent read-only audit checks SQLite consistency, event coverage/identities, counters, caps, request settings, cache provenance, parse/scoring consistency, quota history, and confirmation authority. Each worker performs this audit before recovery. A recorded permanent stop is authoritative even if a control row is edited back to ready; no API clears a stop or refunds an attempt.

## Restart and failure behavior

- A crash after reservation reuses that same undispatched, already-charged reservation.
- A committed dispatch without a saved response becomes charged ambiguous loss on worker recovery, including a ticket that was never claimed. Another ordinary attempt consumes the same shared extra pool.
- A response is persisted before scoring and logical commit. A restart replays that saved response without a model call.
- Logical result and its commit event are atomic. A crash during commit rolls both back; a crash after commit leaves one completed prediction. Repeating the same committed mock task adds no requests; changed inputs are rejected.
- A completed invalid answer is a scored failure and is not repaired or regenerated. Exact rendered request/model/decoding fingerprints can reuse a saved extension response across runs, with response ownership and a cache flag retained. Original caches are preserved read-only; this layer does not import them.
- Timeouts, network interruptions, transient/minute throttles, and classified daily quota failures remain charged and can retry only within the episode/shared limits. Permission, invalid request, unknown quota, cancellation, integrity failure, or exhausted allocation stops the journal for review. A third failed attempt stops; there is no fourth attempt.

Ordinary opening only resumes existing accounting. Journal creation is a separate one-time initialization used by the isolated fixture builder now and the future Phase 8.3 preparation. A durable birth marker binds the journal to one authority. Losing the journal, marker, or both causes an ordinary resume to fail closed; it cannot silently recreate counters. Partial initialization is retained as a blocker. There is no reset CLI. Preserve all private accounting/authority files and recover backups for missing state; source reports are not a replacement for a lost attempt history.

## Quotas and clock behavior

Both original recorded dispatches for the selected model and new extension dispatches count toward **450 per Pacific calendar day, 3 per rolling minute, and 12,000 bounded input TPM**. Twenty-second pacing is retained. Requests are bounded by prompt UTF-8 bytes plus the frozen 128-token overhead; reported input usage can increase that durable bound, never decrease it. Missing token usage remains null.

Local quota checks occur before a new reservation and again before dispatch. A classified provider daily-quota failure persists a global pause until Pacific midnight or a later provider delay; restarting or selecting another run cannot probe before that wake time. Pacific resets use `America/Los_Angeles`, including 23/25-hour DST days. A backward clock cannot open a new request window. Backoff and quota waits return checkpoints; the layer does not sleep, alter power settings, or schedule an automation.

## Authority and implemented commands

The production loader requires an explicit future `runs/consistency/activation.json` with version `consistency-accounting-authority-v1`, mode `live`, phase `8.3`, activated true, workspace device/inode, original count/fingerprints, config hash, the frozen provider namespace, and source hashes including all three prerequisite milestone manifests. Prerequisite hashes cannot be overridden by activation. It does not create that authority. Its absence blocks production initialization before new files or credentials are accessed. The Phase 8.3 runner/authority generation and final scientific execution freeze remain unimplemented here.

Mock authority creation requires a new empty temporary workspace, a mock provider namespace, and no real Phase 8.0 freeze. The mock executor refuses non-mock providers. The numeric mock answers and hypothetical prior charges exercise infrastructure only; they are not Gemini results or additions to the actual 1,944-attempt ledger.

```bash
.venv/bin/python -m pytest -q tests/consistency

# Capture the first new offline verification artifacts.
.venv/bin/python scripts/consistency/phase82.py --write-report

# Repeat the temporary smoke and compare with existing artifacts, without replacing them.
.venv/bin/python scripts/consistency/phase82.py
```

The command denies socket operations, has no live option, verifies the real Phase 8.0 state before/after, and checks saved Phase 8.1 identities. It writes only new extension reports when requested. The smoke uses three mock attempts, one retained transient failure, three logical commits, one exact cache reuse, and zero new calls for the committed task after reopening. Tests separately exercise the full synthetic 800-prediction/850-attempt limit and daily pauses. No historical report writer or real model comparison runs.

See the [mock smoke](../reports/consistency/phase82_smoke.json), [milestone identities](../reports/consistency/phase82_manifest.json), and [verification](../reports/consistency/phase82_verification.json). Phase **8.3** is next: integrate the scientific runner, full mock replay, stream seals, and execution freeze with provider dispatch disabled.
