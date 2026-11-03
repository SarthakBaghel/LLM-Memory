# Phase 8.4 timestamp recovery

The retry requested after the integrity interruption uses the original journal and frozen development schedule. The recovery retained the ambiguous network attempt and preserved a private snapshot of the stopped journal. The original stop event and both timestamps remain in the event chain.

The versioned runner samples the clock once per dispatch and once per claim. Each operation writes that sample to both records. The recovery audit accepts the historical mismatch only for the specific charged attempt identified by the amendment. It validates the original stop hash and the appended recovery event. Any later stop still blocks execution.

The advancing-wall-clock copy test completed the first scheduled slot with an ordinary second attempt. It reconciled two charges and one extra attempt, then verified that a new permanent stop blocked further work. The production audit passed after application with one charged attempt and zero committed predictions.

The development allocation remains 200 first attempts plus 20 shared extras, with at most three attempts per episode. The amendment grants no additional attempt. Live execution uses the network-enabled runner and the existing Pacific-day and minute controls.

```bash
.venv/bin/python scripts/consistency/recover_phase84.py
caffeinate -is .venv/bin/python scripts/consistency/recover_phase84.py --live
```
