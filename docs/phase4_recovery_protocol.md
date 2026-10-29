# Phase 4 recovery amendment

Authorized by the user's instruction to execute the Gemini-versus-Gemma recovery comparison on 28 October 2026. This amends the original stop decision for one bounded, separately reported development comparison. Original results, settings, and failed gate remain unchanged and are hash-checked.

Use the first three queries of the already sealed development-001 stream, six-dimensional mapping, 24 memories, nearest-six retrieval, five corrupted bank entries, and tolerance 1. The selected corrupted-example counts are 1, 2, and 2. Clean and corrupted prompts differ only in example outputs. No-memory retains the same query/instructions without demonstrations. Both models receive identical condition prompts; condition and model order alternate deterministically. No evaluation stream is inspected.

Candidates:

| Model | Thinking | Temperature | Combined generation cap | HTTP timeout |
|---|---|---:|---:|---:|
| gemini-3.5-flash-lite | medium | 0 | 8,192 tokens | 60 seconds |
| gemma-4-31b-it | high (enabled) | 0 | 8,192 tokens | 60 seconds |

The model/settings combinations are candidates, not a controlled comparison of model architectures at equal reasoning compute. The generation cap includes reasoning tokens. No tools, code execution, grounding, or paid endpoint is enabled. First task calls establish model access; there are no separate discovery or parsing calls. SDK retries, HTTP redirects, and automatic continuations remain disabled.

The normal design uses 2 models × 3 queries × 3 conditions = 18 calls. One extra physical attempt is shared across candidates for transient/network/timeout/minute-throttle/interruption failures. Completed invalid model output is never repaired with another request. Permission errors stop both candidates. Other permanent failures stop that candidate. All failures and ambiguous calls remain charged; absent token usage remains unknown.

Initial shared reservations: 21. Maximum additional reservations: 19. The existing cumulative ceilings of 40 through feasibility, 500 through pilot, and 3,000 overall remain enforced in the same canonical database. A new protocol ID cannot reset the retry allowance. Global local pacing is at most one call per 20 seconds; model-specific minute/day/token limits persist and can further pause dispatch. Authenticated AI Studio limits for the matched free-tier project are recorded separately; neither billing nor credentials are changed.

The protocol JSON is flushed privately to runs/phase4-recovery-plan.json before credentials are opened. It contains exact prompts, selected IDs, evaluator-only targets, quotas, settings, source hashes, original-artifact hashes, and all decision rules. Targets do not enter provider request arguments. Reserved unsent calls resume their reservation. Saved responses replay without another call. An interrupted dispatch without a saved response is charged ambiguous and can use only the single shared recovery retry.

Assess each candidate separately. It must complete all nine tasks, have at least 95% valid numeric responses, improve clean MAE over no-memory MAE by at least 0.25, and show an absolute corrupted-versus-clean MAE difference of at least 0.25. All responses must parse to compute the paired error gates. Conditions cannot be uniformly at floor or ceiling. Successful response latency must be at most 60 seconds; reported total token usage must be known and at most 16,000 per response; truncated/MAX_TOKENS responses and input-bound violations prevent a pass. The 16,000 total-token control accommodates the bounded 8,192 generation tokens plus small prompt overhead; it is not an assumed server quota. Unknown thinking-token counters alone do not establish zero thinking or invalidate a known total.

No tolerance rescore, seed change, easier task, prompt adjustment, or post-result model addition is allowed in this amendment. Among passing candidates, choose the one with lowest clean MAE; exact ties favor the listed candidate order. Three pairs are a small engineering screen and development selection, not significance testing. A selected candidate permits starting the four-policy development pilot under the 500 cumulative ceiling. If no candidate passes, close this recovery unsuccessfully and stop live experimentation before pilot requests.

Commands:

```bash
.venv/bin/python scripts/recover_phase4.py
.venv/bin/python scripts/recover_phase4.py --prepare
.venv/bin/python scripts/recover_phase4.py --live
.venv/bin/python scripts/recover_phase4.py --report-only
```

The default command runs isolated offline tests. Prepare/report-only and completed-run replay do not construct a provider or read credentials. Live dispatch always acquires the workspace writer lock and uses runs/experiment-ledger.sqlite3. Reports are reports/phase4_recovery.md and reports/phase4_recovery.json; they never overwrite the original feasibility reports.

Official API controls checked before execution: [Gemini thinking](https://ai.google.dev/gemini-api/docs/generate-content/thinking), [Gemma on the Gemini API](https://ai.google.dev/gemma/docs/core/gemma_on_gemini_api).
