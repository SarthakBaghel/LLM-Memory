# Development difficulty screen results

Gemini completed 24 predictions across 12 pairs. Both arms solved all tasks and passed all 144 tests per arm. All patches met the scorer's syntax rules.

| Development family | Relevance | Matched swap | Pairs with a test-count difference |
|---|---:|---:|---:|
| Deferred credit | 4/4 | 4/4 | 0 |
| Bounded closest pair | 4/4 | 4/4 | 0 |
| Window with descent | 4/4 | 4/4 | 0 |
| Total | 12/12 | 12/12 | 0 |

The development gate failed. The baseline exceeded the ceiling cutoff of 10 solved tasks. No pair changed its test score. This screen provides no useful variation for learning a selector from matched swaps. It tests three development templates with four parameter variants each.

The run used 24 first attempts and zero retries, bringing aggregate usage to 2,186. The offline scorer replay matched the [saved results](difficulty_results.json) byte for byte. The [frozen protocol](difficulty_protocol.json) records the gate and fixture checks.
