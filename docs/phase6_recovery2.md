# Second Phase 6 single-query recovery

Historical second exception. The user later authorized the currently blocked query-52 recovery and completion of the remaining daily allocation; see [phase6_recovery3.md](phase6_recovery3.md) for current v3 continuation/audit commands. The two earlier authorities and source versions remain unchanged.

On 31 October 2026, the user answered **yes** to the concrete proposal for one delayed additional attempt of query 43. This authorizes only `main-v1-evaluation-000-exact-reversible`, query index 42, frozen schedule ordinal 1009, after three charged timeout attempts. The prior query-18 exception remains preserved and unchanged.

The starting state is 1,009 saved predictions with intact replay, 978 cumulative requests, 637 main attempts and 27 shared extra attempts. The additional request uses the existing shared 100-extra allowance: at most 979 cumulative requests, 638 main attempts and 28 extras at recovery commit. The original three charges, all 1,009 earlier records, all manifests, prompt bytes, model/thinking/decoding/timeout, quotas, schedule, and every other retry rule remain unchanged. The fourth attempt starts at least five minutes after the third timeout. No fifth attempt, extra model probe, answer repair, or grant to a third episode is authorized.

The separate write-once `runs/phase6-recovery2-one-shot.json`, public `reports/phase6_recovery2_amendment.json`, and second SQLite amendment/dispatch tables bind the second exception to the exact request, prior state, original attempts, historical prefix, new source hashes and the first amendment's hash. The first amendment's original validator is also required on every second-recovery validation. Original source files and the first recovery's three frozen source files are retained without edits.

The second verifier runs the original full replay/accounting audit and both amendment validators, permitting a fourth linked attempt only for these two named episodes. It reports both authorities and retains the original rule deviation explicitly. Any unapproved fourth, fifth attempt, history/source/request alteration, or other original audit failure blocks execution. Main success/MAE comparisons and Phase 7 analysis remain outside this work.

```bash
.venv/bin/python scripts/continue_phase6_v2.py                          # zero-request preflight
.venv/bin/python scripts/continue_phase6_v2.py --live --recovery-only    # one authorized dispatch maximum
.venv/bin/python scripts/verify_phase6_recovery2.py                     # offline amended audit
caffeinate -i .venv/bin/python scripts/continue_phase6_v2.py --live      # current Mac quota batch; prevent idle sleep
.venv/bin/python scripts/verify_phase6_recovery2.py --require-complete
```

The temporary Mac idle-sleep assertion lasts only while the worker runs and changes no scientific settings or persistent power settings. Daily continuation is re-enabled only if the recovery commits and the combined audit passes. Any later permanent stop still requires review, and all 2,400 predictions remain required for Phase 6 completion.
