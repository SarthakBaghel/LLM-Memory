# Phase 6 execution

Phase 6 executes the main design frozen after the Phase 5 pilot. The scientific authority remains `reports/protocol_freeze.json`; this document specifies operational scheduling and verification. No policy, task, model, tolerance, feedback mask, parsing rule, or decoding parameter changes.

**Individually authorized exceptions:** [phase6_recovery.md](phase6_recovery.md), [phase6_recovery2.md](phase6_recovery2.md), and [phase6_recovery3.md](phase6_recovery3.md) grant one fourth attempt each for evaluation-001 / exact / utility-UCB query 18, evaluation-000 / exact / reversible query 43, and evaluation-002 / exact / reversible query 52. All followed three timeouts and returned valid numeric outputs without changing scientific settings or original manifests. Every other episode retains three attempts. Use `scripts/continue_phase6_v3.py --live` and `scripts/verify_phase6_recovery3.py` now; earlier commands/verifiers below remain historical. No fifth attempt or grant to any other query is authorized.

## Grid and independent state

Four policies (similarity, history deletion, utility-UCB, reversible) × three fresh sealed evaluation streams × two feedback conditions × 100 queries = **2,400 logical prediction steps**, in 24 independent run IDs. Exact feedback disables the sealed flip mask; noisy feedback applies its 20-of-100 mask. Both conditions use the same initial corrupted memory bank and matched query inputs. Every run initializes its own policy state. All scoring and policy observation use the unchanged frozen runner; policies receive public records and the observed task outcome, never evaluator targets or corruption labels.

The selected model is Gemini 3.5 Flash-Lite with medium thinking, temperature 0, an 8,192-token generation cap, and a 60-second request timeout. Retrieval still uses six demonstrations from the fixed bank of 24, five of whose stored outputs are corrupted. The tolerance remains 1. No model change or benchmark adaptation is used to bypass quotas or obtain a favorable result.

## Preparation and capacity

Default `scripts/run_phase6.py` is offline preflight: no key access or model probe. It verifies the successful pilot freeze, original scientific/executor/analysis source hashes, Python/dependency versions, task generator, all evaluation seals, and exact evaluation regeneration. It freezes `runs/phase6-execution.json`, a canonical SQLite protocol row, and a 2,400-slot schedule; then initializes all 24 manifests at zero steps.

The allocation is a durable capacity earmark, not fictitious billable requests: at most 2,400 first episode attempts plus **100 shared extra physical attempts**, at most three physical attempts per episode, and at most 2,500 main-stage attempts. The canonical 3,000 cumulative ceiling remains unchanged. At the verified starting point, 341 prior requests + 2,500 maximum main attempts = 2,841; the 159 unused pilot units are not reassigned. Every failed, ambiguous, cancelled, or still-reserved unit remains charged. Cache matches reduce physical consumption without changing the logical grid. New run IDs do not reset the allocation.

## Balanced order and daily batches

At query index t = 0..99, execute every one of the 24 policy/stream/feedback combinations before advancing to t+1. Rotate the three stream IDs by t mod 3, reverse exact/noisy order on odd indices, and rotate the four policy IDs by t mod 4. This exact order is sealed and retained in SQLite. Each run advances sequentially; partial daily coverage differs by at most one query. The earliest unfinished slot is the next resumed slot, including when a crash occurs after state commit but before the orchestration checkpoint.

The frozen local controls remain **3 requests/minute, 12,000 bounded input tokens/minute, and 450 requests per Pacific calendar day**. The saved account verification records 500 RPD; current external project activity can reduce availability. The existing quota gate counts recorded model usage across earlier stages and run IDs. A classified provider daily-quota response pauses the whole main schedule rather than probing the remaining runs. Quotas are per project/model, not multiplied by API keys or by Colab.

Short rate-window waits are bounded to ten seconds per sleep. A long/daily pause writes the wake time and exits without holding a provider call or writer lock. Resume the same command after Pacific midnight. Before that wake time, repeating the live command returns the saved pause without reading the key or dispatching a request. A whole-worker file lock prevents overlapping daily workers; the frozen runner retains its separate transactional episode lock. Daily execution may end mid-prefix; its exact frontier is retained.

`--prefix N` bounds an invocation by a balanced query prefix. `--max-new-attempts N` provides an optional hard per-invocation reservation cap that includes retries, without resetting per-episode or shared caps. These operational stopping points do not alter the schedule or scientific settings. The default continues until completion, a quota pause, or a classified stop. A permanent stop, attempt-limit failure, source mismatch, or budget exhaustion requires review; automatic continuation must not override it or enlarge allowances.

## Durable recovery

Every dispatch requires a committed one-use ticket and reservation. Responses are persisted before scoring/state commits. A saved response is replayed rather than regenerated after interruption. A dispatched attempt with no saved response becomes charged ambiguous loss on resumption. A completed invalid numeric answer remains a task failure; it is never repaired by another generation request. Retry limits persist across days and crashes. Every policy update occurs once. Original ledger, plans, source hashes, stream sidecars, checkpoints, and cache must be retained.

## Monitoring and exit criteria

Only operational completeness, parsing failures, quota/error categories, budget use, and integrity checks are monitored during the main run. Main success rates, MAE curves, restoration performance, policy comparisons, and tuning are deferred to Phase 7. The implementation does not run a parameter search or select methods from evaluation outcomes.

`scripts/verify_phase6.py` opens a read-only SQLite snapshot and blocks network/DNS. It independently replays every committed public selection and observed-feedback update, re-renders prompts, verifies source/manifest/request/response identities, recomputes scores and the correct feedback mask internally, compares events and final states, and checks schedule coverage, request caps, ticket linkage, per-episode retries, daily/RPM/input-token controls, and missing data. It reports coverage and parsing counts, not performance comparisons.

Artifacts: `runs/phase6-progress.json`, the SQLite checkpoint, `reports/phase6_verification.json`, and `reports/phase6_verification.md`. Reports retain every partial run and explain missing coverage. A passing integrity audit on a partial batch is explicitly **incomplete**; it is not a completed matched experiment. `--require-complete` returns nonzero until all 24 runs reach 100 committed episodes and all checks pass. Full completion permits Phase 7 analysis; a terminal interruption remains an explicit interruption report rather than a claim of success.

## Commands

```bash
.venv/bin/python scripts/run_phase6.py                         # freeze/preflight, zero requests
.venv/bin/python -m pytest -q --junitxml=reports/phase6_tests.xml
.venv/bin/python scripts/run_phase6.py --live                  # run/resume until pause/completion
.venv/bin/python scripts/verify_phase6.py                      # offline current coverage audit
.venv/bin/python scripts/verify_phase6.py --require-complete    # full completion gate
```

The offline tests include the complete 2,400-step grid with synthetic responses, simulated Pacific-day resets, transient/daily quota errors, crash recovery, cache reuse, invalid text, frozen-source refusals, allocation boundaries, overlapping workers, and tampered saved scores. Mock coverage is implementation evidence, not model-performance evidence.

Earlier Phase 4/5 report files are historical frozen inputs. Do not rerun prior-phase report writers after main execution begins: those writers incorporate current ledger totals and could change a frozen input. Use only the Phase 6 verifier for current coverage. The Phase 5 freeze's `main_inference_executed: false` remains an accurate historical statement about its creation; the Phase 6 ledger/checkpoint is authoritative for current execution.

The agreed multi-day execution has a daily continuation in this chat at 1:35 p.m. Asia/Calcutta time, after Pacific midnight in either DST season. It resumes the current quota batch, audits coverage, stays quiet on routine non-actionable checks, and pauses on full verified completion or a required user decision. Local scheduled execution requires the computer on, the app running, and this project available. The active continuation ID is `complete-phase-6-daily-batches`; details are recorded in reports/phase6_implementation.md.
