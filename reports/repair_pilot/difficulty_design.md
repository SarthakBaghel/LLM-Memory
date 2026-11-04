# Development difficulty screen

The screen uses 12 new development tasks across three families. Each repair is evaluated against local tests. The preflight checks that every reference passes all tests and each deliberately incomplete repair passes more tests than the original buggy version while still failing at least one. The existing worked examples supply the memory bank. Held-out families are outside this run.

Each task receives two requests, one with the top three relevance-ranked memories and one with a single matched replacement at a fixed position. Calibration and the screen share the same matching rule. Pair order alternates across tasks. The demonstration budget uses a shared byte ceiling, and the protocol records actual prompt sizes. Both arms use the same scorer and Gemini configuration.

The development gate requires all 24 responses, 3 to 10 of 12 tasks solved by the relevance arm, at least 11 valid patches per arm, and differences in test counts for at least three pairs across at least two families. Only pairs with two valid patches count as evidence of differences. These are pilot thresholds for difficulty and usable variation. Gains and losses both count toward variation.

The separate journal starts from 2,162 prior charges. This screen allows 24 first attempts and four shared extra attempts, at most three per episode. It uses the existing daily, minute, and input limits. Reference repairs, expected outputs, and incomplete repairs stay on the scoring side.

Prepare with `.venv/bin/python scripts/repair_pilot/difficulty_screen.py --prepare`. The same command without flags audits the journal and replays complete results offline. The live flag runs the frozen development schedule.
