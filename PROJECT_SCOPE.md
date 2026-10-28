# Final direction: U-Mem

Decision date: 28 October 2026.

## Decision

Proceed with **U-Mem: Reliable Memory Retrieval under Noisy Feedback**.

This is an empirical research project on the tradeoff between suppressing misleading experiences and preserving useful experiences when task feedback is imperfect. A small, reversible retrieval controller is the candidate method. Its benefit must be established against existing utility and exploration methods.

The primary question is:

> Under a limited inference budget, when does reversible, evidence-sensitive memory suppression improve sequential task performance over similarity retrieval and history-based deletion, and when is simple utility plus exploration sufficient?

Use the local machine for development, numerical retrieval, exact evaluation, state, and analysis. Use an available free-tier Gemini model for short predictions. Colab CPU is an optional execution environment, not a prerequisite. Preserve the existing SSH credentials, CLI state, and Gemini key.

## Why this direction

The base study establishes experience following, error propagation, and the importance of evaluator quality. Its synthetic RegAgent task offers a much smaller entry point than AgentDriver.

Prior work already covers similarity plus historical utility and exploration (RetroAgent), evidence-aware suppression (EvoGraph-Mem), outcome counters and their confounds (Memory Worth), and counterfactual memory attribution (MeClear and other work). A weighted similarity/utility formula, confidence score, quarantine mechanism, or paired test alone is not an established novelty claim.

The intended contribution is a reproducible comparison of suppression, mistaken suppression, and recovery under controlled feedback quality and an explicit inference budget. The controller is a hypothesis, not a promised improvement or a claim to be first.

Sources:

- Base paper: https://aclanthology.org/2026.acl-long.27/
- Base paper's preprint with RegAgent details: https://arxiv.org/html/2505.16067
- Released code, AgentDriver only: https://github.com/yuplin2333/agent_memory_manage
- RetroAgent: https://arxiv.org/html/2603.08561v6
- EvoGraph-Mem: https://arxiv.org/html/2608.11248v1
- Memory Worth: https://arxiv.org/html/2604.12007
- MeClear: https://arxiv.org/html/2609.09115

## First benchmark

Build a small **RegAgent-inspired reconstruction**. The original task predicts a hidden linear mapping from numerical demonstrations and has an exact local evaluator. Its released repository does not provide RegAgent code; therefore this is a reconstruction, and scaled experiments are not direct reproductions of reported results.

Default development setting:

- A hidden six-dimensional linear mapping, numeric inputs, and short numeric model outputs.
- A small initial bank, provisionally 24 memories, with six retrieved demonstrations per query. These are deliberate resource reductions from the paper's larger bank and task stream.
- Nearest-neighbor retrieval in NumPy; no embedding API, vector database, training, or large model download.
- Ground-truth outputs computed locally. Success tolerance and output-noise conventions must be explicit and versioned.
- Distinct development and evaluation query streams. Never expose the hidden mapping or final evaluation outcomes to the prediction prompt.
- Establish that the model can use accurate demonstrations and that plausible inaccurate demonstrations can change its behavior before running method comparisons.

Use a fixed initial memory bank for the first mechanism experiment. Methods may change selection or delete entries, but new generated memories are not admitted in this first stage. This isolates retrieval and suppression from admission quality and bank growth. Only add an online-memory-growth experiment after the fixed-bank pilot is informative.

## Candidate controller

Keep the implementation small:

1. Retrieve a fixed-size candidate pool by similarity.
2. Track each exposed memory's successful and failed task outcomes, using a conservative prior for unobserved entries.
3. Apply a bounded utility adjustment. Sparse evidence should have a smaller influence than repeated evidence.
4. Temporarily suppress a memory only when repeated negative evidence meets a prespecified threshold.
5. Reserve a small fraction of normal retrieval slots for reconsidering suppressed memories on relevant queries. Reconsideration replaces a normal slot and does not trigger another LLM call.
6. Restore retrieval eligibility when new evidence supports doing so.

Task outcomes are associational feedback. In a six-demonstration context, assigning the outcome to all six entries does not identify individual causal contributions. The method and write-up must say this explicitly. Posterior confidence is a working heuristic under the selected feedback model, not a guarantee that a memory is harmful.

Tune only a small predefined development grid. Freeze similarity weighting, evidence threshold, candidate-pool size, and reconsideration rate before final evaluation. Include an ablation removing reconsideration. Compare against a standard exploration method so that reconsideration is not credited merely for doing what UCB already does.

## Comparators

Run progressively, rather than launching a full grid at once:

1. No episodic memory: checks whether retrieval actually adds value.
2. Similarity retrieval: same bank, prompt format, and demonstration count.
3. Similarity with history-based deletion: documented reconstruction of the base mechanism.
4. Similarity with smoothed outcome utility: the original U-Mem idea as a simple baseline.
5. Similarity, utility, and UCB exploration: a retrieval-only adaptation of RetroAgent's mechanism, not a reproduction of its RL framework.
6. Candidate reversible controller.

Do not reproduce large RL frameworks or graph-memory systems in the first study. Discuss them as related work and state the narrower comparison. Final claims must match the comparators actually implemented.

For the pilot, run only similarity, history deletion, utility-UCB, and the candidate controller. A small no-memory/clean-memory diagnostic precedes them. Add the plain-utility baseline and ablations only after the pilot passes.

## Experimental conditions

Separate memory corruption from feedback corruption. They are different interventions.

- Memory quality: accurate initial memories versus a prespecified fraction with perturbed stored outputs.
- Feedback quality: exact task feedback versus controlled corruption of the feedback supplied to the memory policy.
- Keep uncorrupted ground-truth outcomes in a separate evaluation ledger. Only the designated online feedback may update the policy.
- A targeted development diagnostic can introduce a temporary false-negative feedback burst and measure whether suppressed entries regain exposure after feedback becomes reliable again. Clearly label this as an artificial stress test.
- Freeze corruption generation, stream seeds, and all settings before final comparisons. Use the same exogenous streams and perturbations across methods; let their actual subsequent memory states diverge.
- Do not select final tasks because they favor the proposed method.

For the main comparison, hold initial memory corruption fixed, provisionally at 20%, and vary only online feedback corruption: 0% versus 20%. This isolates feedback quality without requiring a full factorial grid. The clean-memory diagnostic checks task validity but is not a powered clean-performance comparison. A crossed clean/corrupt memory and clean/noisy feedback study is a later extension if resources allow it.

## Metrics and interpretation

Primary: true sequential task success, with paired differences across matched independent streams.

Secondary:

- Numeric prediction error, especially if success rates are near ceiling or floor.
- Exposure to deliberately corrupted memories. Call this corrupted-memory exposure, not proven harmful retrieval.
- Suppression of correct memories. Correctness is not proof of contextual usefulness.
- Reconsideration and restoration frequency; time to restoration measured in relevant retrieval opportunities, with unrecovered cases reported as censored.
- Normal inference calls, retries, input/output tokens, latency, invalid outputs, and infrastructure errors.

Treat streams, not individual adaptive task steps, as the main independent units. Use multiple independent streams and paired uncertainty estimates. Three streams are only a minimum exploratory check and provide weak evidence; report that limitation. No power or significance claim is warranted from the pilot.

Any small paired memory-removal diagnostic must be separately budgeted, must hold the remaining context and task fixed, and must not provide uncounted privileged feedback to one method. Routine per-query counterfactual audits are outside the core scope.

## Resource envelope and gates

No paid API usage, fine-tuning, mandatory GPU, or continuously running Colab session is required.

**Stage 0 — access and task validity, at most 40 Gemini requests.** Confirm a free model is available, record its exact identifier, test numeric output parsing, inspect actual account quotas, and check whether clean versus degraded demonstrations measurably affect predictions. Do not assume a model name, request quota, or runtime duration from generic documentation.

**Stage 1 — pilot, at most 500 total Gemini requests including Stage 0 and retries.** The development comparison uses four policies, two matched 50-query streams, and one prespecified stress setting: 400 normal requests. The remaining allowance covers Stage 0, a small clean diagnostic, and bounded failures. This establishes feasibility and evidence density, not publication-level superiority.

**Stage 2 — initial study, maximum 3,000 total requests including the pilot, retries, and any diagnostic audits.** Default main design: four policies (similarity, history deletion, utility-UCB, candidate controller), three independent matched 100-query streams, and two feedback conditions at the same initial memory corruption rate. This is 4 x 3 x 100 x 2 = 2,400 normal requests. Together with the 500-request pilot ceiling, this leaves 100 requests for additional failures or checks. The no-memory diagnostic, plain-utility comparison, and controller ablations do not each receive another full grid; they must fit development allowances or be explicitly deferred. Freeze final settings and stream manifests after development. If observed variance or sparse exposures make this design uninformative, narrow the claim or report an inconclusive result rather than silently increasing the budget.

All API experiments are resumable and logged per request. Checkpoint after each completed prediction. Cache only exact identical requests; changed memory contexts require new inference. Keep a single sequential worker initially, enforce request/token limits, and stop on exhausted daily quota instead of retrying continuously. API failures are not negative feedback about a memory. Never mix a replacement model into an existing comparison without a separately labeled rerun.

Expansion requires: valid model outputs, a nontrivial memory effect, enough repeated exposure for policies to update, a manageable observed quota, and evidence that the candidate is competitive with utility-UCB under exact feedback as well as noisy feedback. Inspect clean-memory behavior in development and report that the clean comparison is small. If utility-UCB matches the controller, keep it as the simpler engineering choice and report the comparison honestly.

Quota and Colab references:

- https://ai.google.dev/gemini-api/docs/rate-limits — project/model-dependent limits; actual active limits must be checked.
- https://research.google.com/colaboratory/faq.html — availability and runtime limits vary; no GPU or uninterrupted session is assumed.

## Optional extension

Only after an informative synthetic result and a remaining free-call allowance: one small Python-programming transfer experiment using MBPP/EvalPlus, with task-disjoint memory, development, and evaluation IDs and locally executed tests in an isolated environment. Audit benchmark versions and splits before selection. It is an extension, not a dependency of the first milestone.

Sources: https://github.com/evalplus/evalplus and https://huggingface.co/datasets/google-research-datasets/mbpp

AgentDriver, nuScenes, large RL training, graph-memory infrastructure, adversarial-security claims, and comprehensive multi-benchmark comparisons are outside the current scope.

## Deliverables

One small experiment runner, versioned generated streams, policy implementations, resumable API logs, exact evaluation, and a short report with success/error curves, suppression/restoration traces, uncertainty, and a complete request/token ledger.

The first deliverable is the capped feasibility pilot. A positive synthetic pilot justifies further investigation; it does not establish broad long-term-agent robustness or guarantee a publishable method.
