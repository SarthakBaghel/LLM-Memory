# Phase 6 interruption on 1 November 2026

**Phase 6 stopped with 2,200 / 2,400 committed predictions. This daily batch and the full experiment are incomplete.** The combined v3 integrity audit passes. Automatic continuation is paused for review.

## Blocked episode

`main-v1-evaluation-000-noisy-reversible`, query **92** (step 91, frozen schedule ordinal 2200), exhausted its three ordinary attempts. All three were recorded as ambiguous timeouts, with no saved response. No fourth attempt was dispatched or authorized for this episode. The three earlier individually approved exceptions remain unchanged and completed.

The worker exited with code 2 and checkpoint reason `attempt_limit`, then released its lock. The stop is permanent under the current authority; unused daily or global quota does not permit bypassing an episode limit.

## Accounting

| Measure | Result |
|---|---:|
| Committed predictions before → after | 1,655 → **2,200** |
| New committed predictions | **545** |
| Remaining predictions | **200** |
| Pacific-day requests | **378 / 450** |
| New saved model responses | **371** |
| New ambiguous timeout charges | **7** |
| New cache-supplied predictions | **174** |
| Cumulative request reservations | **1,806 / 3,000** |
| Global remaining units | **1,194** |
| Main first / extra / physical attempts | **1,422 / 43 / 1,465** |

The seven ambiguous charges include the blocked episode's three attempts. All remain charged. Three additional committed predictions failed numeric parsing, bringing the retained total to four. Completed invalid outputs remain task failures without repair or regeneration. Saved-response counts describe transport completion, not task accuracy.

## Local execution evidence

The blocked attempts ran from 15:54:32–16:05:04, 16:05:05–16:24:33, and 16:24:35–16:32:26 IST. Their elapsed wall times were approximately 633, 1,167, and 472 seconds despite the unchanged 60-second request timeout. Local power logs show **7, 7, and 2 sleep entries**, respectively, overlapping those windows while the Mac was on battery.

This supports local system sleep as a likely contributor to the interruption; it does not establish that every timeout had only that cause. The worker used the authorized temporary `caffeinate -is` assertions. No persistent power settings were changed. Detailed power logs remain private under ignored `runs/`; this report contains only operational findings.

## Verification and required review

The post-stop `.venv/bin/python scripts/verify_phase6_recovery3.py` exited successfully: integrity passed, 2,200 committed, 200 missing, no audit errors, no unresolved physical attempts, and no unlinked attempts. The unfinished episode remains retained. All three earlier amendments validate. All 53 recorded frozen source hashes match, 19 historical public Phase 4/5/protocol records match the prior Git checkpoint, and retained access-file metadata is unchanged.

No implementation changed, so the relevant validation is the current full replay/accounting audit and preservation checks. The saved regression checkpoint remains 295 passing tests; no unrelated experiment or earlier-phase report writer was rerun. Main success/MAE comparisons and Phase 7 analysis remain deferred.

The recurring continuation is **PAUSED**. Before any further live execution, review local availability (keep the Mac on power, awake, and available) and explicitly decide whether to authorize a separate bounded recovery for this exact query. Existing grants do not authorize another fourth attempt, a fifth attempt, a counter reset, or changed settings. This interruption record grants no recovery authority.

Evidence: [operational accounting and preservation checks](phase6_interruption_2026-11-01.json), [current combined audit](phase6_recovery3_verification.json), and [current coverage report](phase6_verification.md).
