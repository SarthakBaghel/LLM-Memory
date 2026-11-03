# Phase A reader ablation

The offline replay verified 200 committed Phase 8.4 predictions against the frozen schedule and recovered journal. Least squares fit the six saved feature vectors and their original stored outputs for each prompt. The hidden target was used only for scoring. Both readers use the original absolute error tolerance of 1.

| Prompt group | Retrieval | Queries | Gemini successes | Gemini MAE | Solver successes | Solver MAE | Full rank | Median condition | Corrupted slots |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| all | Similarity | 100 | 37 | 1.583 | 41 | 24.65 | 100 | 22.57 | 126/600 |
| all | Filtered | 100 | 35 | 1.742 | 100 | 4.76e-15 | 100 | 19.16 | 0/600 |
| development-120 | Similarity | 50 | 17 | 1.815 | 24 | 41.33 | 50 | 25.93 | 56/300 |
| development-120 | Filtered | 50 | 13 | 2.329 | 50 | 5.254e-15 | 50 | 26.74 | 0/300 |
| development-121 | Similarity | 50 | 20 | 1.351 | 17 | 7.976 | 50 | 20.98 | 70/300 |
| development-121 | Filtered | 50 | 22 | 1.155 | 50 | 4.266e-15 | 50 | 17.75 | 0/300 |
| changed prompt | Similarity | 77 | 28 | 1.537 | 18 | 32.02 | 77 | 21.88 | 126/462 |
| changed prompt | Filtered | 77 | 26 | 1.744 | 77 | 4.579e-15 | 77 | 17.69 | 0/462 |
| identical prompt | Similarity | 23 | 9 | 1.737 | 23 | 5.366e-15 | 23 | 27.65 | 0/138 |
| identical prompt | Filtered | 23 | 9 | 1.737 | 23 | 5.366e-15 | 23 | 27.65 | 0/138 |

All outputs were valid, so each MAE uses the full row denominator. Prompt groups are paired by query and classified using the saved exact request keys. The 23 identical prompts reuse Gemini responses and are shared controls.

Filtering eliminated 126 corrupted slots across the baseline prompts. Among the 77 changed pairs, the solver gained 59 successes and Gemini lost two. All matrices had rank six. The result measures recoverability under a known linear model on two development streams. The prompt changes combine example identity and label quality, so this retrospective comparison cannot isolate their effects on Gemini.

Run `.venv/bin/python scripts/consistency/phase_a.py` to reproduce the [aggregate JSON](phase_a_reader_ablation.json). Two runs produced byte-identical output. The journal hash matched before and after replay, and aggregate charged usage was 2,122. The ablation added zero API calls.
