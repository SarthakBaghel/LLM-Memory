# Phase 8.4 interruption

The development screen stopped with **0 of 200 predictions committed**. The journal retains **one ambiguous network attempt** against the development allocation. Aggregate charged usage is **1,945**.

The initial dispatch ran in the network-restricted sandbox and returned a network error. The worker was interrupted during its pacing wait. The network-enabled resume performed its startup audit and recorded a permanent integrity stop before dispatching another request.

The startup audit flagged `actual_claim_time`. The ticket claim wrote the dispatch row and the claim event using separate wall-clock reads. Those values differ by about 190 microseconds, and the audit compares them for exact equality. Phase 8.3's synthetic clock remained fixed across both reads, so its mock replay missed the mismatch. The record preserves both original timestamps and the charged attempt.

The execution freeze still verifies. The [accounting audit](phase84_interruption.json) records the integrity failure and retained charge. Phase 8.4 has no scientific gate result. Confirmation remains locked.
