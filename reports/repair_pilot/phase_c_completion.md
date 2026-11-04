# Phase C calibration results

Live calibration completed all 20 matched pairs. Gemini produced 40 valid patches and every patch passed all eight tests. The run used 40 charged attempts and zero shared extras. Aggregate usage is 2,162.

| Calibration family | Relevance tasks solved | Matched-swap tasks solved | Tests passed per arm |
|---|---:|---:|---:|
| Count within interval | 10/10 | 10/10 | 80/80 |
| Find first multiple | 10/10 | 10/10 | 80/80 |
| Total | 20/20 | 20/20 | 160/160 |

Every paired change in test-pass fraction was zero. The fitted ridge coefficients and intercept are zero. Under the frozen strictly positive swap rule, the calibrated selector keeps the relevance set on every task. The calibration ceiling leaves the proposed held-out comparison without a distinct learned arm.

The read-only replay verified the frozen request sequence, rescored all responses, and reproduced the saved report byte for byte. The held-out evaluation has zero requests. The [calibration results](phase_c_results.json) contain the per-task scores and fitted coefficients.
