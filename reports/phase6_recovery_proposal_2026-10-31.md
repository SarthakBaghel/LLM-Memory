# Second single-query recovery proposal — approved 31 October 2026

**Historical proposal, subsequently approved:** The user answered yes on 31 October. The single extra request succeeded, advancing coverage to 1,010 and cumulative usage to 979; see [recovery verification](phase6_recovery2.md). The proposal below preserves the pre-approval state and scope.

Checked 31 October 2026. This is a proposal only: **no additional API request has been made**, no retry counter changed, and automatic continuation is paused.

The amended offline audit passes at **1,009/2,400** committed predictions. The worker stopped at frozen schedule ordinal 1009: `main-v1-evaluation-000-exact-reversible`, query index 42 (query 43). Its three linked attempts are charged ambiguous timeouts. This is a different episode from the previously authorized query-18 recovery; that original exception remains intact and does not cover this stop.

## Concrete proposed exception

Authorize exactly **one delayed additional attempt** for this query only, using the same prompt bytes, selection, model, medium thinking, decoding, original 60-second timeout, and prior state. Keep the original three attempts and all 1,009 earlier committed records unchanged. No fifth attempt, completed-answer repair, alternative-model probe, or grant to another query is included. If the additional attempt fails, stop for review.

The additional request would use the existing shared allowance: main extra attempts **27 → at most 28 of 100**, main physical attempts **637 → at most 638**, and cumulative requests **978 → at most 979 of 3,000**. Daily accounting showed zero recorded Gemini requests in the new Pacific day; the unchanged 450-RPD and 3-RPM local limits still apply. The minimum five-minute delay after the original timeout is already satisfied.

A successful saved response would commit this episode once, advancing coverage **1,009 → 1,010**, after which the original balanced schedule could resume. All existing scientific settings and the prior query-18 amendment would remain preserved. An additional amendment-aware audit would explicitly recognize both narrowly authorized exceptions; the original three-attempt limit would remain in force everywhere else.

This proposal does not inspect main success rates or MAE, change the benchmark, or start Phase 7. It requires authorization because the existing [query-18 amendment](../docs/phase6_recovery.md) explicitly grants only its named fourth attempt and no further exceptions.
