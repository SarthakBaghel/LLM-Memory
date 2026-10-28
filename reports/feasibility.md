# Phase 4 feasibility

Decision: **stop_live_experiments**.
Gate failures: Clean examples have not improved MAE over no memory by the required amount.

Model used successfully: `gemini-3.5-flash-lite`. Mock execution: False.
Verified project RPM/input TPM/RPD: **15 / 250000 / 500**, free tier, source AI Studio at 2026-10-28T08:18:13.727682+00:00.
Current local ceilings: 5 requests/minute, 50000 bounded input tokens/minute, 40/day. Initial unknown-quota pacing was 1/minute; scheduling changes are recorded separately from the frozen scientific design.
Free-tier model evidence: [Google pricing](https://ai.google.dev/gemini-api/docs/pricing) checked 2026-10-28. Account billing configuration was not changed.
Account evidence: `reports/phase4_quota_evidence.json` when available; [quota documentation](https://ai.google.dev/gemini-api/docs/rate-limits). Other software can consume shared project quota.

Shared ledger: 21 reserved, 21 dispatched; 2979 of 3,000 remain. Phase 4 ceiling: 40, cumulative inside pilot 500.
Successful inference responses: 21; valid numeric: 21; rate: 1.0 (gate ≥0.95).
Basic arithmetic gate: True. Paired comparison complete: True. Memory effect gate: False.

Prespecified: first six queries of sealed development-000; identical queries and nearest-six IDs in clean/corrupted conditions; condition order rotates. Clean outputs replace stored outputs using evaluator truth only. No evaluation streams are opened.
Memory effect requires clean MAE to improve on no memory by ≥0.25×baseline tolerance and an absolute corrupted-versus-clean MAE difference of the same size. Six pairs support feasibility only.

Two pairs contain zero corrupted retrieved examples and therefore have identical clean/corrupted prompt bytes. Their separate responses also expose generation variability, which can remain at temperature zero. Per-query corruption counts and prediction errors are retained in the JSON report; this check does not isolate a causal corruption effect or test significance.

| Condition | Responses | Valid | Successes (original/effective tolerance) | MAE |
|---|---:|---:|---:|---:|
| no_memory | 6 | 6 | 0/0 | 3.5949801222298827 |
| clean | 6 | 6 | 1/1 | 3.595040202231333 |
| corrupted | 6 | 6 | 1/1 | 4.182878519284834 |

Development adjustment: none. Effective tolerance: 1.0. Still at floor/ceiling: False.
Paired mean-error deltas versus clean: `{'no_memory': -6.0080001450302234e-05, 'corrupted': 0.5878383170535013}`.

Observed dispatch span: 494.46989917755127 seconds; rate: 2.4268413547436407 requests/minute. Observed with local pacing, including any logged scheduling changes. This measures this check's throughput, not sustained maximum capacity or a promised study duration.
Median successful-response latency: 1360.578958003316 ms.

Token totals (unknown usage stays unknown):

```json
{
  "input_tokens": {
    "known_sum": 6432,
    "unknown_attempts": 0
  },
  "output_tokens": {
    "known_sum": 227,
    "unknown_attempts": 0
  },
  "thinking_tokens": {
    "known_sum": 0,
    "unknown_attempts": 21
  },
  "total_tokens": {
    "known_sum": 6659,
    "unknown_attempts": 0
  }
}
```

Access attempts and sanitized errors:

- `gemini-3.5-flash-lite` / `access`: succeeded; text='7', finish=FinishReason.STOP, latency=2888.5 ms
- `gemini-3.5-flash-lite` / `numeric-negative`: succeeded; text='-10', finish=FinishReason.STOP, latency=1465.4 ms
- `gemini-3.5-flash-lite` / `numeric-decimal`: succeeded; text='3.75', finish=FinishReason.STOP, latency=1360.6 ms
- `gemini-3.5-flash-lite` / `query-0-no_memory`: succeeded; text='0', finish=FinishReason.STOP, latency=1147.2 ms
- `gemini-3.5-flash-lite` / `query-0-clean`: succeeded; text='-1.282865980075013', finish=FinishReason.STOP, latency=3093.1 ms
- `gemini-3.5-flash-lite` / `query-0-corrupted`: succeeded; text='-0.7811652873491416', finish=FinishReason.STOP, latency=3594.5 ms
- `gemini-3.5-flash-lite` / `query-1-clean`: succeeded; text='-6.732387123964953', finish=FinishReason.STOP, latency=1013.6 ms
- `gemini-3.5-flash-lite` / `query-1-corrupted`: succeeded; text='-7.46950346083', finish=FinishReason.STOP, latency=2727.3 ms
- `gemini-3.5-flash-lite` / `query-1-no_memory`: succeeded; text='0', finish=FinishReason.STOP, latency=1812.7 ms
- `gemini-3.5-flash-lite` / `query-2-corrupted`: succeeded; text='4.298285552431602', finish=FinishReason.STOP, latency=792.3 ms
- `gemini-3.5-flash-lite` / `query-2-no_memory`: succeeded; text='0', finish=FinishReason.STOP, latency=1570.9 ms
- `gemini-3.5-flash-lite` / `query-2-clean`: succeeded; text='3.3980718503803875', finish=FinishReason.STOP, latency=754.6 ms
- `gemini-3.5-flash-lite` / `query-3-no_memory`: succeeded; text='0', finish=FinishReason.STOP, latency=1098.7 ms
- `gemini-3.5-flash-lite` / `query-3-clean`: succeeded; text='-2.923838421683935', finish=FinishReason.STOP, latency=1085.0 ms
- `gemini-3.5-flash-lite` / `query-3-corrupted`: succeeded; text='-3.2384269926839352', finish=FinishReason.STOP, latency=1141.6 ms
- `gemini-3.5-flash-lite` / `query-4-clean`: succeeded; text='7.498845214041131', finish=FinishReason.STOP, latency=1115.6 ms
- `gemini-3.5-flash-lite` / `query-4-corrupted`: succeeded; text='2.8624896229156715', finish=FinishReason.STOP, latency=2091.9 ms
- `gemini-3.5-flash-lite` / `query-4-no_memory`: succeeded; text='0', finish=FinishReason.STOP, latency=1015.1 ms
- `gemini-3.5-flash-lite` / `query-5-corrupted`: succeeded; text='1.8020826978618797', finish=FinishReason.STOP, latency=2083.3 ms
- `gemini-3.5-flash-lite` / `query-5-no_memory`: succeeded; text='0', finish=FinishReason.STOP, latency=1348.5 ms
- `gemini-3.5-flash-lite` / `query-5-clean`: succeeded; text='-3.4862423985472855', finish=FinishReason.STOP, latency=2660.5 ms

If stopped: do not start Phase 5. Resolve the recorded access/interface/task gate first, within the remaining shared allowance. No paid fallback, new key/project, or evaluation-seed search is authorized by this report.

Reproduce offline analysis with `python scripts/check_feasibility.py --report-only --live`. Full records: `reports/phase4_verification.json`; frozen design: `runs/feasibility-plan.json`; request ledger: `runs/experiment-ledger.sqlite3`.
