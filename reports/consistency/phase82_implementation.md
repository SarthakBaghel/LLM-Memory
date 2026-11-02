# Phase 8.2 implementation and verification

Completed offline on 3 November 2026. Implemented the linked accounting journal, worker exclusion, durable tickets/recovery, quota checkpoints, confirmation gate, independent accounting audit, and explicit mock-only integration helpers. The production journal and activation authority remain absent; no API requests were made.

## Implemented behavior

- Bind every extension reservation/dispatch to an immutable original ledger prefix and scientific configuration. Keep the original ledger read-only, acquire both original worker locks plus the extension lock, and pin an original SQLite read transaction during worker lifetime. Validate authority/source/access identities before requests. Live authority creation and final execution freeze remain Phase 8.3.
- Persist all charged states, with separate development **200 firsts + 20 extras / 220 maximum** and confirmation **600 firsts + 30 extras / 630 maximum**. Enforce three attempts per episode, fixed run/query identities, extension maximum **850**, and aggregate ceiling **3,000**. No pool transfer, original fourth-attempt exception, cache-funded extra query, or counter reset is provided.
- Commit reservations before dispatch and one-use claims before provider invocation. Fence closed/stale workers and mismatched requests. Recheck limits at claim and record the actual claim timestamp/Pacific day, including a delayed ticket crossing midnight. Keep the ticket-preparation time in the event log.
- Preserve saved responses before logical commits. Reuse an undispatched reservation after a crash, charge orphaned dispatches as ambiguous, replay saved responses without another call, and commit each logical result once. Invalid completed outputs remain scored failures. Exact extension-cache reuse retains response ownership and costs no new attempt.
- Persist global quota pauses and permanent stops. Include original recorded model usage in 450/Pacific-day, 3-RPM, 12,000-bounded-input-TPM controls and 20-second pacing. Keep known input-usage increases and unknown usage fields. Reopening or choosing another run cannot bypass a quota wake or recorded stop.
- Separate one-time journal initialization from ordinary resume. A missing journal, birth marker, or both blocks normal reopening. Audit the private event chain and relational accounting before recovery; a manually cleared stop or damaged history fails closed. No reset or live CLI exists.
- Lock confirmation behind complete development coverage and every fixed gate. Integer success comparisons and Decimal paired-error sums preserve boundary decisions. Actual evaluator truth reconstruction remains a scientific-runner/replay responsibility; this layer checks transport and scoring-record consistency.

## Verification

**100 extension tests passed**, with zero failures, errors, or skips: 53 prior extension regression cases plus 47 Phase 8.2 cases. The [public case results](phase82_tests.json) preserve actual outcomes; raw JUnit remains private.

The full synthetic allocation test committed **800 mock predictions** using exactly **850 mock attempts**: development 220 with 20 extras, confirmation 630 with 30 extras, and no more than 450 mock dispatches in a Pacific day. Its fictional 1,944-attempt prefix reconciled to 2,794, leaving 206 below the cap. Separate tests exercised the 3,000 boundary, exhausted shared extras before total-pool exhaustion, refusal to transfer unused development extras, all six crash boundaries, one-use/stale tickets, original SQL writer exclusion, same-count original-prefix tampering, configuration drift, cleared-stop detection, cancelled reservations, invalid-output non-repair, source preservation, provider daily quota, persistent TPM bounds, DST resets, the midnight claim boundary, and strict gate failures including worse MAE despite more successes.

The [independent offline smoke](phase82_smoke.json) used a new temporary fixture: **3 mock attempts**, including one retained transient failure, **3 logical commits**, one exact cache reuse, and zero new mock calls for the committed task after reopening. It was independently audited, then replayed in a fresh temporary fixture and matched the saved public artifacts. These preset outcomes test infrastructure only; they are not model-performance evidence.

Executed checks:

```bash
.venv/bin/python -m pytest -q tests/consistency --junitxml=runs/consistency-phase82-tests-raw.xml
.venv/bin/python scripts/consistency/phase82.py --write-report
.venv/bin/python scripts/consistency/phase82.py
```

The verifier denied socket access, checked Phase 8.0 before/after, and checked Phase 8.1 source/diagnostic identities. All **56** original frozen sources and **139** preserved records remain unchanged. The original database, private checkpoints/access metadata, Phase 8.0 scientific configuration, and prior milestone artifacts are preserved. No historical report writer was rerun, no fresh reserved stream was generated, and no automation was created.

The actual canonical ledger still contains **1,944 charged attempts** and **2,400 committed main predictions**. Mock attempts were isolated and added **zero** real requests. The 850-request proposal is not activated. See [preservation checks](phase82_preservation.json) and [verification](phase82_verification.json).

Next is **Phase 8.3**: scientific-runner integration, full mock replay, manifest seals, and final execution freeze, with live provider dispatch disabled. Real model execution remains Phase 8.4.
