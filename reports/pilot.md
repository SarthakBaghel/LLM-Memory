# Phase 5 development pilot

Decision: **ready_to_freeze**. Model: `gemini-3.5-flash-lite`.
All freeze gates and their values are recorded in phase5_verification.json.

Four policies, two independent 50-query noisy-feedback streams. Settings were frozen at pilot initiation and unchanged. All saved selections, scores, feedback, events and final states are replayed offline against the original policy code.

| Stream | Policy | Completed | True success | MAE | Corrupt exposure | Suppress / reconsider / restore |
|---|---|---:|---:|---:|---:|---|
| development-002 | similarity | 50/50 | 0.36 | 1.409671800913083 | 0.19333333333333333 | 0 / 0 / 0 |
| development-002 | history_delete | 50/50 | 0.3 | 2.025234171964736 | 0.37666666666666665 | 0 / 0 / 0 |
| development-002 | utility_ucb | 50/50 | 0.38 | 1.3852421261507026 | 0.19666666666666666 | 0 / 0 / 0 |
| development-002 | reversible | 50/50 | 0.38 | 1.6069105169368976 | 0.19333333333333333 | 2 / 3 / 0 |
| development-003 | similarity | 50/50 | 0.34 | 2.128057505235733 | 0.22666666666666666 | 0 / 0 / 0 |
| development-003 | history_delete | 50/50 | 0.2 | 2.0244034888861804 | 0.30666666666666664 | 0 / 0 / 0 |
| development-003 | utility_ucb | 50/50 | 0.28 | 2.5819449524703093 | 0.21333333333333335 | 0 / 0 / 0 |
| development-003 | reversible | 50/50 | 0.3 | 2.16287626622786 | 0.20333333333333334 | 1 / 2 / 0 |

Paired noisy-feedback controller-minus-UCB success differences: `[0.0, 0.019999999999999962]`.
Small exact-feedback control differences (four queries per stream): `[0.0, 0.0]`.
Two noisy streams and eight exact-control predictions per policy provide weak evidence. Gate margins are prespecified engineering criteria, not statistical significance. Correctness/corruption labels and task outcomes do not identify an individual memory's causal contribution.

## Interpretation

| Policy | Pooled successes / planned tasks |
|---|---:|
| similarity | 35 / 100 |
| history_delete | 25 / 100 |
| utility_ucb | 33 / 100 |
| reversible | 34 / 100 |

Reversible retrieval produced 3 suppressions, 5 reconsiderations, and 0 restorations. 2 suppression events involved correct stored outputs. Unrestored cases remain censored. This does not demonstrate successful memory recovery or calibrated identification of harmful examples.

The exact-feedback control reused 16 of 16 saved predictions. Reuse is valid for identical requests, but these short prefixes cannot establish a feedback-noise interaction.

## Clean-memory diagnostic

```json
{
  "conditions": {
    "no_memory": {
      "responses": 6,
      "valid": 6,
      "successes": 4,
      "mae": 1.285957076071642
    },
    "clean": {
      "responses": 6,
      "valid": 6,
      "successes": 3,
      "mae": 0.9444297411045229
    },
    "corrupted": {
      "responses": 6,
      "valid": 6,
      "successes": 3,
      "mae": 1.1997602591683674
    }
  },
  "clean_mae_improvement": 0.34152733496711896,
  "corrupted_minus_clean_mae": 0.25533051806384444
}
```

The first three pilot queries per stream were fixed before continuing the pilot. Clean/no-memory controls are extra model requests; corrupted references reuse exact similarity contexts. No label from this diagnostic updates a pilot policy.

The diagnostic gate concerns mean absolute error. Report its binary success counts separately; an MAE improvement does not imply higher binary success. A six-query pass near the threshold is fragile evidence and does not establish a general memory advantage.

## Evidence and recovery

| Stream / policy | Memories exposed ≥4 | Median exposures | Entropy | Gini | Correct-memory suppression | Relevant opportunities |
|---|---:|---:|---:|---:|---:|---:|
| development-002 / similarity | 24 | 13.0 | 0.9925118118062133 | 0.11583333333333333 | 0 | 0 |
| development-002 / history_delete | 13 | 5.0 | 0.8257253376578414 | 0.5375 | 0 | 0 |
| development-002 / utility_ucb | 24 | 13.0 | 0.9934465532844109 | 0.11055555555555556 | 0 | 0 |
| development-002 / reversible | 24 | 13.5 | 0.984858016245683 | 0.165 | 2 | 26 |
| development-003 / similarity | 24 | 12.0 | 0.9852899865049779 | 0.17305555555555555 | 0 | 0 |
| development-003 / history_delete | 9 | 3.0 | 0.7927325610195001 | 0.565 | 0 | 0 |
| development-003 / utility_ucb | 24 | 11.0 | 0.9918349763278891 | 0.12805555555555556 | 0 | 0 |
| development-003 / reversible | 24 | 11.5 | 0.9874909544847509 | 0.15527777777777776 | 0 | 4 |

Restoration intervals, relevant-opportunity delays and unrecovered/censored cases are retained in phase5_verification.json. No observed restoration does not establish successful recovery; sparse transition counts can block freezing.

## Accounting and limits

Shared budget: `{'reserved_units': 341, 'global_limit': 3000, 'pilot_limit': 500, 'remaining_units': 2659}`. Physical pilot/control attempts: 309; extra attempts: 1.
Attempt states: `{'succeeded': 308, 'failed': 1}`. Median successful-response latency: 18108.677208510926 ms.
Observed continuation: 6836.259435176849 seconds, 2.694455963039894 physical requests/minute. Measured continuation span starts after the original one-step initiation; pauses/restarts are included. This is observed throughput, not maximum capacity or a completion-time promise.
Token accounting counts each physical pilot attempt once; absent counters and lost responses remain unknown:

```json
{
  "input_tokens": {
    "known_sum": 145963,
    "unknown_attempts": 1
  },
  "output_tokens": {
    "known_sum": 3437,
    "unknown_attempts": 1
  },
  "thinking_tokens": {
    "known_sum": 1060995,
    "unknown_attempts": 1
  },
  "total_tokens": {
    "known_sum": 1210395,
    "unknown_attempts": 1
  }
}
```

The allocation explicitly reassigns eight unused Phase 4 units to additional controls: 32 actual feasibility + 400 normal + 28 control + 40 extra = 500 cumulative maximum. Cache savings remain unused.

Final evaluation inference has not started. reports/protocol_freeze.json records readiness or explicit blockers. Final manifests are generated only when every gate passes; no final evaluation performance is used to tune methods.

Reproduce offline: `.venv/bin/python scripts/analyze_phase5.py --freeze`.

## Pilot curves

![Per-stream cumulative true success](phase5_success.png)

![Reversible eligibility counts](phase5_eligibility.png)

Curves describe two development streams. They are not confidence intervals or final-evaluation results.
