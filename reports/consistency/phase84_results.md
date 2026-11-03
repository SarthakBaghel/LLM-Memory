# Phase 8.4 development screen

The recovered run completed all 200 predictions. The independent replay passed, and the candidate failed the advancement gate. The confirmation allocation remains locked.

| Development stream | Similarity success | Filtered success | Gain | Similarity MAE | Filtered MAE |
|---|---:|---:|---:|---:|---:|
| development-120 | 17/50 (34%) | 13/50 (26%) | −8 pp | 1.8153 | 2.3289 |
| development-121 | 20/50 (40%) | 22/50 (44%) | +4 pp | 1.3506 | 1.1553 |
| Pooled | 37/100 (37%) | 35/100 (35%) | −2 pp | 1.5830 | 1.7421 |

Both arms produced 100 valid outputs and used no fallback. The MAEs use all 50 valid outputs per arm on each stream and 100 per arm when pooled. All 100 query pairs were valid, so pooled individual-valid and paired MAEs agree. The candidate missed the positive effect requirement on development-120, the mean gain threshold of 5 percentage points, and the paired MAE requirement.

The journal reconciles 178 charged attempts against the development cap of 220. There were 177 saved responses, 23 exact-request cache reuses, and one retained ambiguous network attempt. Aggregate usage is 2,122 charged attempts. The verifier replayed schedule order, selections, prompts, and all committed scores. It found zero unresolved attempts. The aggregate 800-prediction coverage flag remains false because it includes the conditional confirmation stage.

The [machine-readable results](phase84_results.json) contain the gate checks and denominators. The [recovery record](../../docs/phase84_timestamp_recovery.md) documents the timestamp fix and retained interruption.
