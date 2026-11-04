# Phase C calibration preparation

The protocol freezes 20 tasks in two calibration families and 40 distinct requests. Each pair compares three relevance-ranked memories with a single replacement at a fixed position. A deterministic hash chooses among eligible swaps. Eligibility allows a relevance-score difference of at most 0.25 and an example-size difference of at most 80 bytes. The largest realized prompt-length difference is 53 bytes. The order alternates by task.

The scorer uses the change in fraction of tests passed as its training target. It fits five observable swap features with standardized ridge regression and freezes the coefficients after all pairs are scored. The scorer can abstain when the best eligible swap has a predicted change of zero or less.

An isolated mock journal completed all 40 slots with 41 mock attempts, including one charged transient retry, and fitted the selector. The live plan binds the completed original and extension accounting at 2,122 prior charges. Phase C allows 40 first attempts within the 150-attempt pilot allocation. All stages share 20 extras, and each episode allows at most three attempts.

The live launch stopped at the existing AC-power and open-lid checks. The network-enabled worker reported battery power and an open lid. The local audit found zero charged attempts and zero completed slots.

Run the read-only coverage check with `.venv/bin/python scripts/repair_pilot/phase_c.py`. Run the calibration with `caffeinate -is .venv/bin/python -u scripts/repair_pilot/phase_c.py --live` once the Mac is on AC power, with the lid open and network access enabled.
