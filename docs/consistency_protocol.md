# Consistency retrieval: Phase 8.0 protocol

This protocol implements preparation in the [executable phase guide](consistency_retrieval_execution_phases.md) and preserves the [bounded scientific plan](consistency_retrieval_test_plan.md). Phase 8.0 declares scientific choices and inventories the original study. It does not implement the selector, account for real extension attempts, generate new streams, activate an allocation, or provide a live command.

The machine-readable specification is [extension.json](../configs/consistency/extension.json). Its scientific identity and the original baseline are sealed in [phase80_freeze.json](../reports/consistency/phase80_freeze.json). The final implemented selector/executor/manifest freeze belongs to Phase 8.3; its later activation authority must reference this preparation rather than rewriting it.

## Scientific specification

Two static arms compare unchanged similarity retrieval with consistency-filtered similarity. Both can read the same public 24-entry bank; the model receives exactly six original examples in the unchanged common prompt. Five stored outputs are corrupted by the original generator. Neither arm updates from task feedback, so there is no duplicate exact/noisy grid. The known noiseless linear structure is a task-specific assumption, not a general agent-memory claim.

Keep Gemini `gemini-3.5-flash-lite`, medium thinking, temperature 0, maximum 8,192 output tokens, and a 60-second request timeout. Disable SDK retries; one executor dispatch is one charged physical attempt. Retain the original strict finite-number parser, inclusive error tolerance 1, and original input/output formatting. A completed invalid answer counts as failure and is not regenerated.

The selector fits public feature vectors and public stored outputs only. In memory-ID order, use float64 and PCG64 seed 1729 per bank, 128 six-row subset draws without replacement within a draw, and condition limit `1e8`. Minimize median absolute residual across all 24 rows; keep the first minimum. Eligible rows have residual at most `1e-7 * max(1,max(abs(stored_outputs)))`. Require at least six eligible rows and rank six. Refit only for the specified diagnostic/finite check; do not expand the original eligibility mask. On failed fit or deficient consensus, select six by the original similarity fallback and record it. Do not force exactly five rejections or optimize query conditioning/diversity.

Retrieve six eligible entries using original cosine ordering, ID tie-breaks, and canonical prompt ordering. Never change stored values or send solver weights, solver predictions, residuals, repaired outputs, evaluator targets, or corruption labels into the prompt. The public selector interface returns eligible IDs and an audit reason. Evaluator records are passed only to the separate scorer and post-execution diagnostic reporter. Observed feedback is unused by either arm. These boundaries are implemented and tested in Phase 8.1, not claimed as completed here.

## Reserved streams, run identities, and schedule

Keep the original generator and seeds: mapping 101, bank 202, queries 303, perturbations 404, feedback 505, policy 606. Reserve the following identities now; generate and seal them once in Phase 8.3 after implementation freeze:

| Stage | Stream IDs | Generated queries | Evaluated prefix | Arms / runs |
| --- | --- | ---: | ---: | ---: |
| Development | development-120, development-121 | 100 each | First 50 each | 2 / 4 |
| Confirmation | evaluation-003, evaluation-004, evaluation-005 | 100 each | All 100 each | 2 / 6 |

Run IDs use `{experiment_id}-{stage}-{stream_id}-{arm}` with experiment ID `consistency-v1`, stages `development` or `confirmation`, and arms `similarity` or `consistency_filtered_similarity`. Each run has independent progress and response provenance. Example: `consistency-v1-development-development-120-similarity`. These are reservations in a specification, not registered live runs.

Development order: query index ascending, reverse the stream list on odd indices, and reverse arm order on odd indices. Confirmation order: query index ascending, rotate the three-stream list left by index modulo three, and reverse arm order on odd indices. Finish all four or six stage combinations before advancing the query index. Resume the earliest unfinished slot without changing run identity or order.

The [stream inventory](../reports/consistency/stream_inventory.json) records existing development 000–003 and evaluation 000–002 as seen. Development 100–119 were previously generated in memory for a reported exploratory CPU diagnostic and are also seen. That diagnostic is not repeated during Phase 8.0. Freshness checks cover the recorded manifest inventory and disclosed prior exploration, not unrelated sessions. An unexpected reserved-ID collision stops preparation instead of selecting another seed.

## Endpoints and decision gates

Success is measured against evaluator truth with all planned tasks in the denominator, including invalid completed outputs as failures. The primary contrast is filtered minus similarity success within each stream, averaged equally across streams. Paired MAE pools the common set of queries having valid outputs in both arms; also report each arm's individual-valid MAE, invalid counts, and every denominator.

Development advances only after all 200 predictions and integrity checks pass, with at least 95% valid outputs per arm, positive success effect in both streams, mean gain at least 5 percentage points, no worse paired MAE, and zero fallback, missing coverage, integrity failure, or unresolved permanent stop. Do not inspect comparisons before complete development coverage. A failed gate stops confirmation; it does not trigger threshold/model/seed tuning.

Confirmation uses the same fixed method and gates on all 600 tasks: positive effects in all three streams, mean gain at least 5 percentage points, and the same validity, MAE, fallback, and integrity requirements. Unlock comparisons after full coverage. Show all effects and the predeclared exploratory paired-stream bootstrap: 10,000 resamples, seed 777, linear 2.5/97.5 percentile endpoints. Three streams provide limited uncertainty evidence; do not pool development with confirmation or present a task-specific result as general memory-controller validation.

## Linked accounting design — not yet implemented or activated

The original canonical ledger remains unchanged at 1,944 charged attempts. The [baseline inventory](../reports/consistency/original_baseline.json) records all 24 completed main runs, 2,400 committed predictions, all original table-content identities, database/WAL fingerprints, frozen sources including four recovery authorities, dependency versions, and saved completion/reproduction evidence. Raw rows, predictions, responses, and access metadata are not exported in that inventory.

Later accounting must link `runs/consistency/extension-ledger.sqlite3` to this original prefix. Before every reservation/dispatch, revalidate the original attempt prefix and immutable history; a changed prefix stops execution rather than rebasing to a new count. Count all original reservations plus all extension reservations under the original 3,000 ceiling. Enforce the tighter extension cap of 850, with separate development `200 + 20 = 220` and confirmation `600 + 30 = 630` pools. Do not reassign cache savings, unused extras, original pilot units, or the 206-unit global reserve.

Use durable one-use tickets committed before dispatch. Reserved, failed, ambiguous, and cancelled attempts stay charged. Persist responses before scoring, replay saved responses after a crash, and commit each prediction once. Permit only exact rendered-request/model/decoding cache matches with provenance. Use at most three physical attempts per episode, including prior days. The four original fourth-attempt exceptions apply only to their original named episodes and never extend here.

Before entering a live workflow, hold the shared project exclusion, original `runs/phase6-worker.lock`, and appropriate episode lock, plus the extension worker lock, in a fixed documented order. Prohibit concurrent legacy model workflows that do not participate in the aggregate guard. The preparation command acquires both existing original locks non-blockingly through read-only file handles; it never creates original lock files or starts a worker. Final transactional/concurrency design and injected-failure verification are Phase 8.2 requirements. A new journal is not a budget reset.

Retain 450 requests per Pacific day, 3 RPM, and 12,000 bounded input TPM, including historical recorded usage and known shared-project activity. Checkpoint on a classified provider daily quota; do not probe. The first real task checks access. Missing access, an altered original prefix, integrity errors, permanent stops, exhausted extras, or caps stop the extension for review. No further exception or automatic continuation is authorized by this preparation.

## Public and private layout

| Location | Purpose |
| --- | --- |
| `umem/consistency/` | Isolated extension modules; currently preparation only |
| `scripts/consistency/` | Offline preparation/verifier; later stage-specific entry points |
| `configs/consistency/` | Public scientific specification |
| `tests/consistency/` | Isolated temporary-fixture tests |
| `reports/consistency/` | Public baseline, freeze, stream inventory, and sanitized verification |
| `manifests/consistency/` | Reserved future public manifest namespace; not populated in Phase 8.0 |
| `runs/consistency/` | Ignored private inventories; later journals, evaluator sidecars, caches, and checkpoints |

The private inventory records checkpoint hashes and access-file metadata (size, inode, modification time, permissions). Credential contents are neither read nor hashed. Existing Gemini/Colab files stay in place. Private inventories use mode 0600 and remain excluded by the existing `/runs/` ignore rule. Do not force-add private artifacts or change original access files.

## Implemented Phase 8.0 commands

```bash
# One-time offline capture; existing preparation is verified, never replaced.
.venv/bin/python scripts/consistency/phase80.py --prepare --write-report

# Read-only verification, no report writes unless explicitly requested.
.venv/bin/python scripts/consistency/phase80.py

# Targeted preparation tests with temporary fixtures.
.venv/bin/python -m pytest -q tests/consistency
```

The CLI blocks socket operations and has no `--live` option. It imports no model adapter or stream generator. Verification compares current original state with the captured identity; it cannot reset budgets or refresh a changed baseline. A partial preparation is retained and reported for review rather than overwritten. The verification report is the completion authority; this document alone does not claim a passing audit. Preserve the original plan/guide as historical planning records; use the phase-specific reports for current status.

The next implementation milestone after verified Phase 8.0 is **Phase 8.1**, with zero API calls. Live phases remain 8.4 and conditional 8.5.
