# Evaluation streams

The evaluation generator and sealed export/loader are implemented and tested using temporary, test-only data. Main-study evaluation streams have not been published here or analyzed.

After development choices are frozen in Phase 5, generate the held-out family explicitly:

```bash
.venv/bin/python scripts/prepare_streams.py --family evaluation --streams 3 --queries 100 --seal-evaluation
```

Generation uses a separate family namespace, independent mappings, banks, and queries. It writes public input manifests and integrity seals here, with evaluator-only provenance, weights, targets, corruption labels, and masks under ignored `runs/streams/evaluation/`. It produces no evaluation diagnostics and makes no model calls. A content seal is not the Phase 5 scientific protocol freeze.

Artifacts cannot be overwritten. Use the same command with `--verify-only` to verify existing streams. Keep the evaluator sidecars with the local experiment state; public manifests alone cannot regenerate their targets because they deliberately omit hidden generation seeds and weights.
