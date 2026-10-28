# U-Mem policy specification

**Implementation version:** `policies-v1`  
**Checkpoint schema:** 1  
**Status:** Implemented and verified offline; development parameters are not scientifically frozen.

## Shared protocol

All policies are created through `umem.policies.make_policy`. Configuration is immutable. Initialize once with the public bank and stream identity:

```python
policy = make_policy("reversible", config.policy, config.benchmark.retrieval_count, config.seeds.policy)
state = policy.initialize(public_bank, stream_id)
selection = policy.select(query, public_bank, state)
rendered = render_prompt(query, public_bank, selection, input_decimals=3)
# Only after the completed prediction has been evaluated:
update = policy.observe(rendered.selection, observed_feedback, state)
state = update.state
```

`observed_feedback` must be an `ObservedFeedback` record. Neither selection nor observation accepts evaluator targets, corruption labels, hidden mappings, or the full evaluation result. The policy package imports no evaluator or Gemini provider.

Selection is pure and does not increment exposure or opportunity counters. A completed observation produces a new immutable state; the previous state remains unchanged. Query IDs must match the current stream and next zero-based step. A state is bound to its policy/configuration/ablation signature and original bank content.

Each issued selection records its original state digest, policy signature, bank digest, stream/step, entry digest, and reconsideration opportunity metadata. Observation rejects a stale selection against a newer state, changed entries, wrong-policy state, wrong-stream queries, and changed bank content. The renderer preserves this context while putting entries into the common presentation order.

This detects accidental stale/tampered workflow data. It is not a security sandbox or cryptographic authentication. Calling a pure observation function twice with the same old state computes the same result twice; Phase 3 must enforce unique persisted episode commits transactionally.

## Selection, ordering, and evidence

- Normal context size is `K=6`; the diagnostic no-memory policy explicitly selects zero.
- The original bank is retained as immutable public data. Deletion changes eligibility rather than destroying evidence.
- Filter for `ACTIVE` entries first, then take up to the nearest `L=24` available candidates. This allows fallback to available entries when nearer ones are suppressed or deleted.
- Rank candidates by policy score, then descending similarity, then ascending memory ID.
- Present the chosen set by descending public similarity and ascending ID, independent of the policy score.
- Every selected entry receives the same observed binary task outcome once. Unselected entries receive no success/failure update. This is associational shared credit, not individual causal attribution.
- Let `s`, `f`, and `n=s+f` describe an entry's current evidence epoch. The neutral prior is `Beta(1,1)`, giving `mu=(1+s)/(2+n)`.
- Counts across current and archived epochs must sum to `K * completed_steps`, or zero for no-memory. A memory cannot have more total exposures than completed tasks.

Cosine similarity is normalized to `S=(1+cosine)/2`. A comparison involving a zero vector has `S=0.5`. Public-bank container ordering does not affect initialization or selection.

## Implemented policies

| Identifier | Rule |
|---|---|
| `no_memory` | Empty context; step advances but memory counters remain zero |
| `similarity` | Select highest `S`; evidence is logged but does not change selection |
| `history_delete` | Similarity selection; delete exposed entries when `n>=3` and `s/n<0.5`, subject to the floor |
| `utility` | Select by `S + lambda*(2*mu-1)` |
| `utility_ucb` | Select by `S + lambda*(2*mu-1) + lambda*kappa*sqrt(log(1+N)/max(n,1))` |
| `reversible` | Utility ranking plus the suppression and reconsideration rules below |

Defaults are `lambda=0.2` and `kappa=1.0`. `N` is total completed retrieval exposure over the bank. Using `log(1+N)` makes cold-start exploration zero and avoids `log(0)`; all initially unobserved entries have neutral utility and are eligible. The bounded utility adjustment lies in `[-lambda, lambda]`; the UCB bonus is an additional term.

History deletion evaluates only normally exposed entries after feedback. Eligible transitions are processed by lowest empirical success fraction, then highest exposure count, then ID. Exact threshold ties are retained because the configured comparison is strict `<`. Deleted entries are never selected again or restored.

## Reversible controller

### Suppression

After a normal exposure, an active entry is eligible for suppression when:

```text
n >= 4
P(p < 0.5 | s, f, Beta(1,1)) >= 0.95
```

Four failures with no successes give `31/32 = 0.96875`; a single failure is insufficient. Probability calculations use the integer-count beta/binomial identity, with an exact rational computation at the default `0.5` boundary. Other configured boundaries use a log-space binomial sum.

Both history deletion and suppression preserve at least six active entries. If several transitions qualify together, use the deterministic worst-first order described above. A blocked transition emits `floor_guard`. The guard ensures six available ordinary entries even when one is temporarily displaced by probation.

### Reconsideration

On the 5th, 10th, 15th, and subsequent task opportunities, one suppressed entry may replace the lowest-ranked ordinary selection slot. Eligible suppressed entries are those among the 12 nearest entries in the **original**, unfiltered bank.

Choose the eligible entry with the fewest previous probation exposures in its current epoch. Break ties using a stable SHA-256 ordering over the policy seed, stream, memory ID, and epoch, followed by ID. This gives a reproducible fair pass over a stable eligible set without mutable in-memory RNG state.

At most one of the six demonstrations is probationary. This creates no additional prediction request. If no entry is eligible on a due step, emit `no_eligible_reconsideration`.

At each completed query, increment relevant-opportunity counters for all currently suppressed entries among the original nearest 12, including entries not selected for probation. Entries outside that set gain no opportunity or failed-probation count. Selection alone, retries, and pending infrastructure failures do not advance these counters.

### Restoration and history

Maintain fresh probation successes/failures separately from the entry's total epoch evidence. Restore after at least two probation exposures if:

```text
P(p > 0.5 | fresh probation outcomes, Beta(1,1)) >= 0.8
```

Two successful reconsiderations give `7/8 = 0.875`. Restoration archives the full old epoch, including pre-suppression outcomes and opportunity/probation counters, then creates an active epoch with zero counts and incremented epoch number. A restored entry can later be suppressed again. Archived counts remain part of exposure accounting.

This fresh-window heuristic can also restore an unreliable entry after lucky outcomes. It is a behavior to evaluate, not a calibrated guarantee of usefulness. Co-retrieval outcomes remain correlated and confounded.

### No-reconsideration ablation

Construct `reversible` with `reconsideration_enabled=False`. The signature changes, preventing checkpoint mixing with the full controller. Suppression and relevant-opportunity accounting remain enabled, but there are no probation slots or restoration transitions. Other policies reject this ablation switch.

## Checkpoints and events

`umem.policies.state_io` provides strict JSON codecs for state and selection records. Unknown fields and duplicate JSON keys are rejected. Resume selection/observation with the same configuration and original public bank; no extra warm-up or inference is needed to reconstruct policy behavior.

`StateUpdate.events` contains incremental suppression, deletion, reconsideration, restoration, floor-guard, and empty-opportunity records. Entry transitions include before/after evidence snapshots and step IDs. The runner must persist these alongside episode outcomes; archived epochs additionally preserve old evidence in current state.

## Relationship to source methods

The base paper's RegAgent setup uses five retrievals as the minimum history frequency and a `0.5` utility threshold. Our current three-exposure, strict-below-threshold deletion rule and six-entry floor are explicit development adaptations; this is not an exact baseline reproduction. [Base study](https://arxiv.org/html/2505.16067).

RetroAgent uses EMA utility, its own semantic filtering, and a relevance/utility mixture with UCB exploration. Our count-smoothed utility, fixed candidate pool, score scaling, and cold-start convention are benchmark adaptations. We reproduce neither its training framework nor its reported results. [RetroAgent](https://arxiv.org/html/2603.08561v6).

Source-aligned parameter comparisons and baseline tuning must be considered before Phase 5's protocol freeze. Phase 2 does not establish a performance advantage over either source system.
