# Phase 8.3 execution

The runner uses the original renderer, parser, scorer, and model adapter. Each stage follows a frozen query-first schedule. Development reverses stream and arm order on odd queries. Confirmation rotates streams by query index and reverses arm order on odd queries. The journal determines the earliest unfinished slot after restart.

The offline audit checks schedule order and independently rebuilds selection metadata, prompts, and committed scores. The mock uses previously seen development fixtures with synthetic replies and covers both stages, a persisted-response crash, daily quota, a timeout, invalid output, and exact cache reuse. Phase 8.2 tests cover the full accounting ceilings.

Preparation binds the implementation sources before generating the five reserved streams. It records public manifest and private evaluator hashes, schedule digests, the provider namespace, and the allocation. Public manifests contain the original stored examples and queries. Private evaluator sidecars have mode 0600.

```bash
.venv/bin/python scripts/consistency/phase83.py --prepare
.venv/bin/python scripts/consistency/phase83.py
```

The first command performs the one-time offline preparation. The second verifies the saved freeze or replays committed work. Both deny socket operations.

Run the appropriate command only when executing that live phase. The live runner checks AC power and lid state. Offline preparation creates the private authority and empty linked journal. Live invocations open the existing journal.

```bash
caffeinate -is .venv/bin/python scripts/consistency/phase83.py --live development
caffeinate -is .venv/bin/python scripts/consistency/phase83.py --live confirmation
```

Resume with the same stage command after the saved wake time. The confirmation command requires the audited, passing development decision. Partial initialization or an integrity failure requires review of the retained state.
