# Phase 4 recovery comparison

Decision: **proceed_to_pilot**. Selected model: `gemini-3.5-flash-lite`.
Original result files preserved: True. Shared ledger: {'global_limit': 3000, 'reserved_units': 32, 'dispatched_attempts': 32, 'remaining_units': 2968}.

The user authorized this separate amendment after the original failure. Task dimension, six demonstrations, tolerance 1, and scoring thresholds are unchanged. The first three queries of development-001 are shared across candidates; corrupted contexts contain 1, 2, and 2 damaged examples. No evaluation stream is opened.
Gemini 3.5 Flash-Lite uses medium thinking; Gemma 4 31B uses high/enabled thinking. Temperature 0, 8,192 generation tokens including thinking, 60-second timeout. Both use the same prompts. No additional access or repair calls; one shared transport-failure retry allowance.

| Model | Condition | Successes / 3 | MAE |
|---|---|---:|---:|
| gemini-3.5-flash-lite | no_memory | 1 | 1.4255077814669792 |
| gemini-3.5-flash-lite | clean | 2 | 0.5566364185330208 |
| gemini-3.5-flash-lite | corrupted | 2 | 0.9837915955668473 |

`gemini-3.5-flash-lite` gates: `{'complete': True, 'parse': True, 'clean_signal': True, 'corruption_effect': True, 'not_floor_or_ceiling': True, 'manageable_usage_latency': True, 'no_operational_stop': True}`. Valid numeric rate: 1.0. Median latency: 22102.875709009822 ms.
Clean MAE improvement: 0.8688713629339584; corrupted-minus-clean MAE: 0.42715517703382644.
Token accounting (missing counters remain unknown):

```json
{
  "input_tokens": {
    "known_sum": 3178,
    "unknown_attempts": 0
  },
  "output_tokens": {
    "known_sum": 71,
    "unknown_attempts": 0
  },
  "thinking_tokens": {
    "known_sum": 21819,
    "unknown_attempts": 0
  },
  "total_tokens": {
    "known_sum": 25068,
    "unknown_attempts": 0
  }
}
```

| gemma-4-31b-it | no_memory | 0 | None |
| gemma-4-31b-it | clean | 0 | None |
| gemma-4-31b-it | corrupted | 0 | None |

`gemma-4-31b-it` gates: `{'complete': False, 'parse': False, 'clean_signal': False, 'corruption_effect': False, 'not_floor_or_ceiling': False, 'manageable_usage_latency': False, 'no_operational_stop': False}`. Valid numeric rate: None. Median latency: None ms.
Clean MAE improvement: None; corrupted-minus-clean MAE: None.
Token accounting (missing counters remain unknown):

```json
{
  "input_tokens": {
    "known_sum": 0,
    "unknown_attempts": 2
  },
  "output_tokens": {
    "known_sum": 0,
    "unknown_attempts": 2
  },
  "thinking_tokens": {
    "known_sum": 0,
    "unknown_attempts": 2
  },
  "total_tokens": {
    "known_sum": 0,
    "unknown_attempts": 2
  }
}
```

Three paired development queries per model; engineering feasibility and development selection only, no significance or superiority claim.

The original failed feasibility report remains authoritative for the initial settings; this report describes a separate recovery. A passing candidate permits the development pilot only. Neither candidate passing closes Phase 4 unsuccessfully and blocks pilot requests.

Rebuild from saved data without reading the key: `.venv/bin/python scripts/recover_phase4.py --report-only`.
