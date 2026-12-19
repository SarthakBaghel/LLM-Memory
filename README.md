# U-Mem | Reversible Memory Suppression under Noisy Feedback

U-Mem is a completed experimental study of whether a language model can improve sequential predictions by temporarily suppressing and later reconsidering retrieved examples. It compares similarity, history deletion, utility-UCB, and reversible suppression on three independently generated linear regression streams, with exact feedback and with 20% of feedback bits flipped. Each query uses six demonstrations from a fixed 24-entry bank containing five corrupted labels.

[IEEE paper (PDF)](output/pdf/umem-ieee-paper.pdf) · [LaTeX source and build instructions](docs/paper/ieee/) · [Full results](reports/final_report.md) · [Standalone replay bundle](reports/phase7_reproducibility.tar.gz)

## Run the implementation

Run from the repository root. The pinned environment was verified on **CPython 3.13.2 on macOS ARM64**. Package installation needs a package index or compatible local wheels. After installation, the smoke test and replay run offline without an API key.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
.venv/bin/python -m pip check

umem_replay_dir="$(mktemp -d)"
export MPLCONFIGDIR="$umem_replay_dir/matplotlib"

.venv/bin/python scripts/replay_phase7.py --smoke --out "$umem_replay_dir/smoke"
.venv/bin/python scripts/replay_phase7.py \
  --input reports/phase7_input.json \
  --out "$umem_replay_dir/results"
```

- **Smoke test.** Runs the retrieval policy and experiment runner against a mock model in an isolated ledger. It commits three steps, then verifies that restarting adds zero requests. The summary is in `$umem_replay_dir/smoke/smoke.json`.
- **Main replay.** Regenerates evaluation streams and replays all 2,400 saved predictions, including scoring, policy updates, and event records. It writes refreshed results and figures to `$umem_replay_dir/results`. The replay uses normalized saved responses and makes zero Gemini requests.

The [standalone archive](reports/phase7_reproducibility.tar.gz) includes its own code, pinned dependencies, sanitized inputs, manifests, expected outputs, and `REPRODUCE.md`. On the pinned runtime, the [saved verification](reports/phase7_verification.json) reproduced 20 result artifacts byte for byte. Exact figure bytes can vary across rendering environments.

## Results

The main comparison completed **2,400 predictions in 24 runs**. Success was defined as absolute prediction error of at most one. The replicate for paired analysis was the stream, giving three independent pairs per condition.

| Policy | Exact feedback | Noisy feedback |
|---|---:|---:|
| Similarity | 44.67% | 44.67% |
| History deletion | 23.00% | 31.00% |
| Utility-UCB | 44.00% | 42.33% |
| Reversible suppression | 35.33% | 37.33% |

Reversible suppression trailed utility-UCB by **5 percentage points** under noisy feedback, with paired differences of −6, −2, and −7 points. It suppressed 27 of 57 correct entries in that condition and restored 2 of 31 suppression episodes before stream end.

The [consistency-filter screen](reports/consistency/phase84_results.md) completed 200 development predictions and closed at its prespecified stopping gate. The [reader comparison](reports/consistency/phase_a_reader_ablation.md) found that removing all 126 corrupted slots raised least-squares accuracy from 41% to 100%, while Gemini went from 37% to 35%. The [repair calibration](reports/repair_pilot/phase_c_completion.md) and [harder difficulty screen](reports/repair_pilot/difficulty_completion.md) each concluded with both arms at ceiling on their assigned development tasks.

![Paired success differences across the three evaluation streams](reports/figures/phase7_paired.png)

## Where to look

| Path | Contents |
|---|---|
| [`umem/`](umem/) | Benchmark generation, retrieval policies, evaluator, experiment runner, provider adapters, consistency filter, and repair tasks |
| [`scripts/`](scripts/) | Entrypoints for offline replay, experiment execution, and verification |
| [`configs/`](configs/) and [`manifests/`](manifests/) | Shared settings, public stream records, and frozen evaluation manifests |
| [`reports/`](reports/) | [Per-run data](reports/main_results.csv), [paired effects](reports/paired_differences.csv), [resource accounting](reports/resources.json), and archived results |
| [`docs/`](docs/) | [Policy rules](docs/policy_specification.md), [runner specification](docs/runner_specification.md), and [analysis protocol](docs/phase7_protocol.md) |
| [`docs/paper/`](docs/paper/) and [`output/pdf/`](output/pdf/) | Research brief, IEEE manuscript sources, figure generator, and compiled report |
| [`tests/`](tests/) | Regression and integration tests for the offline implementation |

The [project scope](PROJECT_SCOPE.md), [original implementation plan](IMPLEMENTATION_PLAN.md), [frozen protocol](reports/protocol_freeze.json), and [completion audit](reports/phase6_completion.md) document the study design and execution history. The [historical README](https://github.com/SarthakBaghel/LLM-Memory/blob/3a905a6c96157508293473c76828a2ed5b2e8601/README.md) records the phase-by-phase operator workflow.
