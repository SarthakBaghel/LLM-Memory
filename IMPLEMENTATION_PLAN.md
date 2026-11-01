# U-Mem implementation plan

**Project:** Reliable Memory Retrieval under Noisy Feedback  
**Plan date:** 28 October 2026  
**Scope authority:** [PROJECT_SCOPE.md](PROJECT_SCOPE.md)  
**Status:** Phases 0–5 complete. [Phase 5](reports/phase5_verification.md) passed the predeclared engineering gates and froze the exploratory main protocol after 341 cumulative requests. Phase 6 is implemented and verified offline (295 tests including the three recoveries), and live execution is underway in resumable quota batches. Three separately authorized [query-18](docs/phase6_recovery.md), [query-43](docs/phase6_recovery2.md), and [query-52](docs/phase6_recovery3.md) retry amendments resolved timeout interruptions without changing scientific settings or broadly relaxing retry limits. See [current coverage and integrity](reports/phase6_verification.md) and [Phase 6 execution protocol](docs/phase6_protocol.md). Its full 24 × 100 grid remains incomplete until the completion audit passes. Original Phase 4/5 result snapshots and all scientific settings are preserved; performance analysis is deferred to Phase 7.

## 1. Outcome and boundaries

Build a small, reproducible experiment that asks whether reversible, evidence-sensitive memory suppression improves sequential predictions when some stored examples and task feedback are inaccurate. The strongest core comparison is our controller versus utility retrieval with UCB exploration. Similarity retrieval and history deletion provide simpler reference points.

The first benchmark is a scaled RegAgent-inspired reconstruction: an LLM infers a hidden numerical mapping from six retrieved demonstrations. Local Python supplies exact evaluation. This is an empirical study of a synthetic setting, not a reproduction of the original paper's scores or proof of general agent robustness.

The first study changes retrieval, suppression, and deletion. The initial bank stays fixed: no generated experience admission, rewriting, or memory growth. The proposed improvement has three components: conservative use of sparse outcome evidence, reversible suppression, and reconsideration using ordinary retrieval slots. The experiments must establish whether these components outperform a simpler exploration baseline.

### Resource allocation

| Resource | Work assigned |
|---|---|
| Local CPU | Development, stream generation, numerical similarity, exact scoring, policy state, scheduling, analysis, plots |
| Free Gemini API | One short numerical prediction per normal task |
| Colab CPU | Optional alternate execution host using the same manifests and checkpoints |
| Existing SSH and key files | Preserve existing access; exclude secrets from reports and experiment bundles |

No GPU, model training, embedding API, vector database, paid API, or large dataset is required. Colab does not increase the Gemini project's API quota. Active quotas depend on model and project and must be inspected rather than assumed. [Gemini rate-limit documentation](https://ai.google.dev/gemini-api/docs/rate-limits), [Colab FAQ](https://research.google.com/colaboratory/faq.html).

## 2. Phase map

| Phase | Purpose | Main deliverable | Gemini budget |
|---|---|---|---:|
| 0 | Establish contracts, environment, and budget ledger | Validated offline configuration and schema | 0 |
| 1 | Build the numerical benchmark and exact evaluator | Reproducible stream manifests | 0 |
| 2 | Implement baselines and the candidate controller | Policies with meaningful behavior tests | 0 |
| 3 | Build the provider and resumable runner | Restart-safe dry run with a mock provider | 0 |
| 4 | Verify API access and task validity | Feasibility report | At most 40 |
| 5 | Run the development pilot and freeze the protocol | Pilot report and frozen main configuration | At most 500 cumulative |
| 6 | Run the small main comparison | Complete matched experiment grid | 2,400 normal predictions |
| 7 | Analyze, reproduce, and report | Figures, tables, report, reproducibility bundle | 0 additional by default |
| 8 | Consider extensions after the first study | Explicit extension decision | No allocation in core budget |

Implement phases 0–3 before any model experiment. Phase 4 gates the pilot; phase 5 gates the main study. The full initial study has an absolute 3,000-request ceiling including access checks, retries, and diagnostics.

## 3. Planned repository structure

The following paths are the overall implementation targets. Phase 0's implemented subset is documented in the verification report.

```text
PROJECT_SCOPE.md
IMPLEMENTATION_PLAN.md
README.md
pyproject.toml
requirements.lock.txt
configs/
  benchmark.json
  policies.json
  pilot.json
  main.json
  quotas.local.example.json
umem/
  contracts.py
  config.py
  seeds.py
  benchmark.py
  evaluator.py
  retrieval.py
  policies/
    similarity.py
    history_delete.py
    utility.py
    utility_ucb.py
    reversible.py
  provider.py
  budget.py
  storage.py
  runner.py
  analysis.py
scripts/
  umem_colab.py                  # existing access helper; retain
  configure_gemini_secret.py     # existing secret helper; retain
  prepare_streams.py
  check_environment.py
  run_experiment.py
  summarize_results.py
tests/
  test_benchmark.py
  test_policies.py
  test_runner_recovery.py
  test_budget.py
manifests/
  development/
  evaluation/
runs/                           # ignored; local ledger/checkpoints
reports/
  feasibility.md
  pilot.md
  protocol_freeze.json
  main_results.csv
  figures/
  final_report.md
.cache/
  colab-cli/                    # existing; retain
  colab-state/                  # existing credentials; retain
  umem-secrets/                 # existing Gemini key; retain
```

Use Python, NumPy, the official Gemini Python client, pytest, and a plotting library. Prefer standard-library JSON, SQLite, dataclasses, logging, and argparse for the rest. Pin actual installed versions after checking the available local Python runtime; avoid an unnecessary framework or web interface.

## 4. Phase 0 — contracts, environment, and budget control

### Implementation

1. Confirm the local Python version, available disk space, and CPU-only dependency support. Create a project environment separate from the existing Colab CLI environment.
2. Preserve the existing credential locations and helpers. Read the Gemini key only inside the provider boundary. Do not place its value in configuration, shell arguments, logs, or bundles.
   Extend ignore rules for the new project environment, `runs/`, and local quota configuration. Keep sanitized result summaries and reproducible synthetic manifests separately from private runtime state.
3. Create configuration validation: bank size, feature dimension, retrieval count, corruption counts, seeds, model identifier, decoding settings, policy parameters, and global request limits.
4. Create a global SQLite experiment ledger. Every network attempt reserves a budget unit before dispatch. All experiment commands use the same ledger and enforce the cumulative ceiling.
5. Separate random-number generators for mapping generation, initial bank, queries, memory perturbations, feedback flips, and policy exploration. Changing a method's exploration must not change the task stream or corruption schedule.
6. Define immutable records and policy interfaces:

```python
initialize(public_memory_bank, stream_id) -> PolicyState
select(query_features, public_memory_bank, state) -> Selection
observe(selection, observed_success, state) -> StateUpdate
```

Policies receive no hidden mapping, corruption identity, uncorrupted target, or true success when feedback is designated noisy. They may access the stored demonstration inputs/outputs and their own retrieval history.

### Core records

| Record | Important fields |
|---|---|
| Memory | Stable ID, displayed input vector, stored output; true output and corruption flag are evaluator-only |
| Query | Stream ID, step ID, displayed features; true target is evaluator-only |
| Selection | IDs, similarity values, internal ranking scores, normal/probation role, prompt order |
| Feedback | True success in the evaluator ledger; only observed success passed to a policy |
| Policy state | Evidence counts, eligibility state, reconsideration schedule, transition events |
| Attempt | Request ID, prompt/config hash, model ID, attempt status, token usage, timing, error category |

### Validation and exit criteria

- Reject configurations with fewer than six initial memories, duplicate IDs, invalid rates, or missing seeds.
- Check that logging and configuration dumps cannot contain the key.
- Verify global budget accounting across separate runs and simulated restarts.
- Produce an offline run manifest and environment report with zero API calls.

## 5. Phase 1 — benchmark, streams, and exact scoring

### Task definition

For each independent stream, generate a hidden vector `w` of dimension six and query features `x`. The clean target is `y = dot(w, x)`.

Proposed development defaults, all frozen before main evaluation:

| Setting | Starting value |
|---|---|
| Initial bank | 24 examples |
| Demonstrations per prediction | 6 |
| Candidate pool | All 24 initial entries, subject to method eligibility |
| Input distribution | Mixture of three Gaussian centers, following the general RegAgent construction |
| Input precision | Three decimals; compute targets from these displayed values |
| Clean bank output noise | Zero initially, to separate corruption from base noise |
| Success rule | Absolute prediction error at most 1.0 initially |
| Corrupted entries | Five of 24, reported as 20.8%, approximately the scope's 20% |
| Main feedback conditions | 0 or 20 flipped feedback labels per 100-query stream |

Sample and record the mapping distribution explicitly, initially independent coefficients from `Uniform(-2, 2)`. Store the realized mapping only in evaluator data. These are reconstruction choices, not claimed original-paper defaults. The original paper motivates the hidden six-dimensional mapping and retrieved demonstrations. [Base paper, task setup](https://arxiv.org/html/2505.16067).

### Implementation

1. Generate independent development and evaluation stream families. Each evaluation stream has its own mapping, bank, queries, perturbations, and seeds; methods within that stream share those exact exogenous inputs.
2. Exclude exact query duplication with initial-bank examples. Do not repeat a final query for development tuning.
3. Select corrupted IDs by seeded sampling before any LLM outcomes. Perturb their stored outputs using a fixed, plausible signed offset defined relative to the success tolerance; retain clean values only in the evaluator ledger.
4. Use fixed feedback-flip indices shared across policies. At an affected step, `observed_success = 1 - true_success`. This is an artificial corruption model, not a claim about real-world judge errors.
5. Compute cosine similarity locally with explicit zero-vector handling, deterministic ID tie-breaking, and a common scale such as `(cosine + 1) / 2`.
6. Build one prompt template shared by all methods. Present only numerical demonstrations and the query, not utility scores, suppression status, or policy names. Sort the selected examples by the same similarity/ID rule for every method so that prompt ordering is not another intervention.
7. Require one finite numeric output. Parse without `eval`. Treat finite but incorrect predictions and invalid model-generated outputs as task failures. Record format failures separately.
8. Add a diagnostic least-squares solver using the same clean demonstrations to check numerical solvability. It is a benchmark check, not the competing LLM method.

### Meaningful validation

- Same seeds reproduce identical data and hashes; different policy seeds do not affect them.
- Targets match the values actually displayed in prompts, avoiding hidden rounding discrepancies.
- Perturbations and feedback flips affect only the intended channels.
- Policies cannot access evaluator-only fields.
- Exact scoring handles boundary values, NaN, infinity, malformed output, and missing output consistently.
- Report rank and conditioning of clean demonstration matrices; do not remove evaluation cases after seeing method results.

### Exit criteria

Versioned development manifests, an evaluation-manifest generator, a correct local evaluator, and diagnostic summaries exist. Evaluation manifests can be generated and sealed without inspecting their method outcomes. No model access has been used yet.

## 6. Phase 2 — policies and state transitions

Implement the policies behind the same `select/observe` interface. Each method begins from a fresh copy of the same initial bank. A policy may update its state only after the current prediction has been evaluated and its designated feedback delivered.

### Baselines

| Policy | Behavior |
|---|---|
| No memory | Empty demonstration context; development diagnostic only |
| Similarity | Select six nearest entries; no outcome-based selection changes |
| History deletion | Track exposed-entry outcomes; delete after a minimum exposure count if mean observed success is below a threshold |
| Smoothed utility | Bounded combination of similarity and smoothed observed success; local implementation and small development comparison if budget remains |
| Utility-UCB | Combine similarity, outcome utility, and an exploration bonus based on exposure count |

The history baseline reconstructs the base mechanism; source-specific thresholds and any deviations must be documented. The UCB baseline adapts RetroAgent's retrieval mechanism to this benchmark and does not reproduce its RL training or reported scores. Its relevance/utility/exploration structure follows [RetroAgent](https://arxiv.org/html/2603.08561v6).

For utility policies, a starting score is:

```text
score = similarity + lambda * (2 * posterior_mean_success - 1)
posterior_mean_success = (1 + observed_successes) / (2 + exposures)
```

The prior already shrinks sparse evidence toward a neutral contribution. The bounded utility component prevents arbitrary domination of relevance. UCB adds its documented exploration term, with an explicit cold-start convention. Choose baseline parameters on development data with comparable care to the candidate.

### Candidate reversible controller

Use two states, `ACTIVE` and `SUPPRESSED`. A reconsideration is an exposure role rather than a third persistent state.

1. Rank active candidates with the bounded, smoothed utility score.
2. Update each exposed entry with the same observed task outcome, including entries used for reconsideration. This shared credit is explicitly associational.
3. Suppress only after a minimum number of exposures and a conservative posterior criterion. A starting development setting is at least four exposures and `P(success_probability < 0.5 | outcomes) >= 0.95` under a `Beta(1,1)` prior.
4. Preserve at least six active entries. If a transition would break that floor, postpone it and log the guard. Apply the same six-entry floor to history deletion, ensuring equal prompt demonstration counts.
5. Every fifth task opportunity, allow at most one suppressed entry among the 12 nearest original entries to replace an ordinary retrieval slot. Select fairly among eligible entries using a seeded schedule; log when no entry is eligible. This is at most one of six slots on 20% of tasks, with no extra model request.
6. Track fresh reconsideration evidence separately from the pre-suppression history. A starting restoration rule requires at least two reconsideration exposures and `P(success_probability > 0.5 | fresh outcomes) >= 0.8`. Upon restoration, begin a new ranking-evidence epoch while retaining the complete old event history for analysis.
7. Log suppression, reconsideration, restoration, repeated suppression, and floor-guard events.

These thresholds are development defaults, not settled scientific facts. A posterior computed from correlated co-retrieval outcomes is a decision heuristic; do not describe it as calibrated causal confidence. Fresh evidence epochs improve reversibility but can also restore bad entries by chance, which must be measured.

### Tests and offline diagnostics

- Cold-start examples have neutral utility rather than being excluded.
- A single failure cannot trigger suppression under the proposed rule.
- Repeated failures can suppress; deletion never restores; reconsideration can restore.
- A suppressed entry with no relevant opportunities is not reported as a failed restoration attempt.
- Each normal selection contains six distinct IDs, using the same prompt format.
- All updates occur after selection; current or future feedback cannot alter the current prompt.
- Use a deterministic mock provider to exercise lockout, recovery, persistent bad feedback, and budget-independent state transitions. Mock outcomes validate the machinery, not empirical LLM performance.

### Exit criteria

All four core policies work offline, and the runner can distinguish their behavior on controlled fixtures. A short policy specification records every formula, threshold, initialization, tie-break rule, and adaptation from source methods.

## 7. Phase 3 — Gemini adapter, runner, and recovery

### Provider implementation

- Accept the model identifier and supported decoding/output settings through configuration; do not hard-code a model whose free availability is unverified.
- Start with one worker, short prompts, and a conservative output allowance. Record available usage information, including thinking-token usage when reported. A short visible answer is not a guarantee of low internal token use.
- Inspect and disable automatic SDK retries where possible. Every actual outbound attempt, including retries and access checks, belongs in the project ledger.
- Classify permission errors, daily exhaustion, short-term throttling, transient service failures, timeouts, and invalid model output separately.
- Use bounded backoff for clearly transient failures. Suspend on daily exhaustion. Do not label rate-limit or transport failures as unsuccessful agent tasks.
- An invalid answer returned by a successful inference is a task failure; do not spend an automatic repair call to improve it.

### Runner order

```text
load frozen query and committed policy state
  -> select six memories
  -> render and hash the exact request
  -> reserve a budget unit and dispatch, or reuse an exact recorded response
  -> persist response/attempt status
  -> parse and compute true outcome locally
  -> apply the precomputed feedback-flip mask
  -> update policy using observed feedback only
  -> atomically commit episode result and next policy state
```

Cache only exact request matches including model, prompt, and generation settings. Shared queries with different selected memories are different requests. Cached responses must retain their original attempt IDs for accounting; report reuse explicitly.

### Restart and failure semantics

- Use SQLite transactions and stable episode IDs to prevent duplicate feedback updates.
- Persist responses before deriving state updates, allowing an interrupted update to replay locally without another model call.
- A request whose response is lost after dispatch is an ambiguous attempt. Count it against the ceiling; do not claim exactly-once inference. Any later retry is a new counted attempt.
- A temporary infrastructure failure leaves the episode pending with unchanged policy state. Stop the stream if the retry allowance is exhausted; do not skip to an easier query.
- Save configuration, stream, prompt-template, dependency, and source hashes in every run. A model/configuration change creates a separate experiment.
- Run experiments sequentially. There must be one active writer to a ledger. Never run the local machine and Colab concurrently against independent copies of the same budget.
- If Colab is used, transfer a secret-free code/data bundle and provision credentials separately through the retained access boundary. Export committed checkpoints back to durable local storage.

### Validation and exit criteria

With a mock provider, deliberately interrupt before dispatch, after reservation, after response persistence, and during state commit. Resuming must preserve completed outputs, avoid double updates, and keep budget totals correct. Test exhaustion and quota suspension without contacting Gemini. Produce a complete offline end-to-end report.

## 8. Phase 4 — access and task-validity check

**Budget: at most 40 requests, counted inside the pilot ceiling.**

**Executed amendment:** After the original failure, the user authorized a separate, frozen two-model reasoning comparison on three fresh development queries with at most 19 additional attempts. The task and thresholds stayed unchanged. Gemini passed; Gemma stopped after HTTP 500/503 and the single shared retry. Total Phase 4 consumption: 32. See [recovery protocol](docs/phase4_recovery_protocol.md) and [results](reports/phase4_recovery.md). Original failed results remain unchanged.

### Actions

1. Verify access to a model available under the existing free tier. Record the exact model ID and active project quota information where available. If quota information cannot be read programmatically, use AI Studio's displayed limits or a conservative configured limit; mark unverified information rather than guessing.
2. Send a few basic numeric requests to check parsing, response length, latency, usage fields, and failure categories.
3. On a small, prespecified development set, compare no memory, clean demonstrations, and corrupted demonstrations. Use the same queries across conditions.
4. Inspect whether clean examples produce a useful signal and whether corrupted examples alter prediction error. Check both success rate and absolute error, so a threshold artifact is visible.
5. Record requests consumed and measured sustainable throughput; do not extrapolate completion time from an assumed generic daily quota.

### Gate

Proceed only if access is usable, valid outputs are common (target at least 95% of successful inference responses), and the task exhibits a nontrivial memory effect. This tiny check supports a feasibility judgment, not significance testing.

If parsing fails, repair the interface. If all variants are at floor or ceiling, make one documented development-only adjustment to task scale or tolerance within the remaining allowance. Never cherry-pick favorable evaluation seeds. If access is unavailable or the task remains uninformative, stop live experimentation and issue a concrete feasibility report.

### Deliverable

`reports/feasibility.md`: model identity, verified/unknown quotas, actual call/token ledger, example parsing results, memory-effect diagnostic, and proceed/stop decision.

## 9. Phase 5 — development pilot and protocol freeze

**Budget: at most 500 requests cumulatively.**

**Completed:** See [execution protocol](docs/phase5_protocol.md), [pilot report](reports/pilot.md), [verification](reports/phase5_verification.md), and [frozen main protocol](reports/protocol_freeze.json). The implemented allocation explicitly reassigns eight unused Phase 4 planning units: 32 actual feasibility + 400 normal + 28 control first attempts + 40 shared extra attempts = 500. Actual cumulative usage is 341. Original policy parameters and scientific source hashes were preserved. The pilot supports an exploratory main comparison, with no superiority or successful-restoration claim.

### Planned allocation

| Activity | Maximum planned requests |
|---|---:|
| Phase 4 access and validity | 40 |
| Additional small clean-memory/control diagnostic | 20 |
| Four policies x two streams x 50 predictions, one stress condition | 400 |
| Bounded retries and recovery allowance | 40 |
| Total | 500 |

Unused allowance remains unused unless explicitly reassigned in the ledger. A plain-utility or no-reconsideration LLM diagnostic can use genuine remaining development allowance, but is not an additional promised experiment beyond this cap. Their offline state tests are mandatory; claims about their LLM performance require actual measured comparisons.

### Pilot execution

1. Use two fresh 50-query development streams, each with 24 initial examples, five corrupted entries, and a precomputed 20% feedback-flip schedule.
2. Run similarity, history deletion, utility-UCB, and the candidate controller on the same streams with independent policy state.
3. Use the initial default configurations. Inspect local mock simulations before choosing them; avoid an expensive LLM parameter sweep.
4. Examine exposure concentration, posterior evidence counts, suppression frequency, floor guards, and reconsideration opportunities. Fifty steps may be insufficient; report that rather than interpreting no transitions as success.
5. Inspect clean-memory behavior through the small control diagnostic. It cannot support a powered non-degradation claim.

### Freeze decision

Proceed to phase 6 when the benchmark is informative, outputs and restart handling are reliable, repeated exposure is sufficient for policies to act, and the controller is plausibly competitive with UCB. Pilot means do not need to demonstrate a statistically significant win.

If the controller is clearly worse or redundant, simplify it or document an inconclusive pilot. Changes after viewing pilot data require fresh evaluation data and must fit the remaining budget; they do not reset the 500-call allowance. If further development cannot fit, stop rather than consume the main budget with an unfrozen method.

### Frozen protocol contents

- Exact model/settings and dependency/source hashes.
- Task distributions, precision, success tolerance, corruption mechanism, and counts.
- All policy formulas, thresholds, exploration schedules, and parameter-selection history.
- Fresh evaluation manifest hashes and all independent seeds.
- Core primary contrast: controller minus UCB success under noisy feedback.
- Exact-feedback comparison and interaction with feedback noise as secondary analyses.
- Retry/missing-data rules, analysis units, denominators, plots, and request ceiling.

Deliver `reports/pilot.md` and `reports/protocol_freeze.json`. No final evaluation result may be used to alter the frozen method.

## 10. Phase 6 — main experiment

### Design

| Factor | Setting |
|---|---|
| Policies | Similarity, history deletion, utility-UCB, reversible controller |
| Independent streams | 3, with independent mappings/banks/query draws |
| Queries per stream | 100 |
| Initial bank corruption | Five of 24 entries in both feedback conditions |
| Feedback conditions | Exact labels; 20 of 100 labels flipped |
| Normal inference count | 4 x 3 x 100 x 2 = 2,400 |

The main experiment isolates feedback quality while holding the memory-corruption mechanism fixed. It does not establish a full memory-noise response curve. Begin each policy/feedback run from a clean state copy; do not carry learning from one condition into another.

### Execution

1. Dry-run the grid, verify its manifest count, and reserve the planned budget before inference.
2. Confirm sufficient remaining headroom: the pilot ceiling of 500 plus 2,400 main predictions leaves 100 requests under the 3,000 ceiling.
3. Keep prompts, task inputs, bank contents, feedback masks, and output parsing consistent across matched runs. Selection and bank eligibility may diverge as intended.
4. Use a prespecified balanced run schedule to reduce complete confounding between policy and calendar time. Keep each run's sequential state intact.
5. Checkpoint every episode; suspend and resume across quota resets as needed. Do not switch models to bypass a limit.
6. Monitor only operational completeness, parse failures, quota errors, and hashes. Do not tune methods based on main-study success curves.
7. If the ceiling is reached before completion, mark affected runs incomplete and report coverage. Do not claim a complete matched comparison from unmatched survivors.

### Exit criteria

All 24 policy/stream/feedback runs have 100 committed episode records, or a complete interruption report explains missing runs. Each comparison has verified matching manifests, conserved budgets, and no hidden-label access.

## 11. Phase 7 — analysis and reproducibility

### Metrics

| Metric | Definition and interpretation |
|---|---|
| True success | Correct predictions divided by committed task responses; infrastructure-pending episodes reported separately |
| Absolute error | Mean/median `abs(prediction - true_target)` on valid numerical predictions, alongside invalid-output rate |
| Corrupted exposure | Corrupted IDs selected divided by all selected IDs; corruption is not proof of causal harm |
| Correct-entry suppression | Fraction of originally uncorrupted entries suppressed, plus fraction of their relevant opportunities spent suppressed |
| Reconsideration | Number of probation-role selections and outcomes, with eligible-opportunity denominator |
| Restoration | Suppression episodes restored divided by suppression episodes, plus repeated-suppression counts |
| Restoration latency | Relevant query opportunities from suppression to first restoration; report un-restored cases as censored |
| Resource use | All dispatch attempts, successful predictions, retries, cache reuse, tokens, latency, and stopped runs |

Define a relevant opportunity from the original bank's similarity ordering, independent of current suppression. This avoids making recovery look fast merely because the policy stops considering an entry. Do not interpret suppression of a correct example as proven loss of a useful one.

### Statistical treatment

- Compute controller-minus-baseline differences within each matched independent stream.
- Show all three stream-level effects, not only their average.
- Use stream-level uncertainty summaries with explicit small-sample assumptions; a paired t interval with two degrees of freedom is possible but likely wide. A three-stream bootstrap must not be presented as strong precision.
- Do not treat 100 correlated adaptive steps as 100 independent replications.
- Keep the UCB/noisy-feedback contrast primary. Treat other contrasts as secondary/exploratory and avoid selective significance claims.
- Plot trajectories descriptively. Pointwise curves do not establish significance at every step.

### Required figures and tables

1. Success and absolute-error summaries by policy and feedback condition.
2. Paired stream-level differences against UCB.
3. Descriptive cumulative-success curves.
4. Corrupted-entry exposure and correct-entry suppression.
5. Suppression/reconsideration/restoration event traces, including censored cases.
6. Complete request/token/runtime ledger and incomplete-run accounting.

### Report and reproducibility

Write `reports/final_report.md` with the question, relationship to prior work, reconstruction choices, method specification, protocol freeze, results, limitations, and a continue/simplify/stop recommendation. Distinguish evidence of task improvement from merely changing retrieval frequency.

Package code, pinned dependencies, public configurations, synthetic manifests, analysis scripts, and suitable synthetic response data. Exclude credentials and Colab authentication state. Confirm an offline replay regenerates tables and plots without model calls. Confirm that a fresh local environment can reproduce the mock-provider smoke run.

## 12. Phase 8 — optional extensions

None of these are required to complete the first study or included as guaranteed extra calls:

- Plain utility and no-reconsideration ablations with adequate matched samples.
- A full crossed memory-quality/feedback-quality grid or a broader noise sweep.
- Longer streams or more independent seeds; these may be more valuable than a second benchmark when uncertainty is large.
- Online admission of generated experiences, using one common admission rule and preserving separation from retrieval experiments.
- One small MBPP/EvalPlus transfer study with task-disjoint memory/development/evaluation IDs and isolated local test execution.
- A second model under verified available resources.

AgentDriver/nuScenes, fine-tuning, large RL frameworks, graph-memory systems, routine per-query counterfactual audits, and security/poisoning-defense claims remain outside this scope.

## 13. Completion and scheduling

The first implementation milestone is phases 0–3 passing offline. The first scientific milestone is the capped 500-request feasibility/pilot report. The initial project is complete when the main comparison is reported or a documented gate failure establishes why it cannot be informative within the agreed resources, and the code/data ledger is reproducible.

Do not promise a calendar completion date before measuring usable quota and latency. After phase 4, estimate remaining API days from remaining requests divided by the measured sustainable daily allowance, also accounting for token limits and service availability. Colab is optional; the local checkpoint is the durable source of progress.

An informative negative result is acceptable. If utility-UCB performs as well as the more complex controller, recommend it as the simpler practical choice. A positive synthetic result justifies further validation; it does not guarantee a novel publishable method.
