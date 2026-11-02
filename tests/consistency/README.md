# Extension verification

Tests here use temporary fixtures and do not initialize a production experiment or access credentials. Phase 8.0 checks configuration drift, read-only ledger identity, immutable preparation records, stream reuse, path containment, and worker exclusion. Selector and live-execution tests belong to later phases.

Run from the repository root:

```bash
.venv/bin/python -m pytest -q tests/consistency
```
