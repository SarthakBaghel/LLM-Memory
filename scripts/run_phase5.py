#!/usr/bin/env python3
"""Complete the saved pilot and prespecified controls with one sequential worker."""
from dataclasses import asdict
import argparse
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from phase5_support import Controls,freeze_execution,install_allocation_guard,load_frozen,run_prefix
from umem.budget import BudgetExceeded,open_project_ledger
from umem.pilot_start import POLICIES,STREAMS
from umem.provider import GeminiProvider


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true")
    args=parser.parse_args()
    pilot,config,runtime,quotas=load_frozen(ROOT)
    with open_project_ledger(ROOT,config.budget) as ledger:
        protocol=freeze_execution(ROOT,ledger,pilot,config)
        install_allocation_guard(ledger)
        if not args.live:
            print(json.dumps({"status":"prepared","budget":asdict(ledger.summary())}));return 0
        provider=GeminiProvider(ROOT/".cache/umem-secrets/gemini_api_key",runtime)
        def invoke(call):
            while True:
                result=call()
                if result.get("status")=="stopped":
                    print(json.dumps(result),flush=True);return False
                wake=result.get("wake_at_unix")
                if wake is None:
                    return result
                delay=wake-time.time()
                if delay>60:
                    print(json.dumps({"status":"paused","reason":result.get("reason"),"wake_at_unix":wake}),flush=True);return False
                time.sleep(max(0.,min(delay,10.)))
        try:
            for prefix in range(2,51):
                ordered_streams=STREAMS if prefix%2==0 else STREAMS[::-1]
                shift=prefix%4
                order=POLICIES[shift:]+POLICIES[:shift]
                for index in ordered_streams:
                    for kind in order:
                        result=invoke(lambda:run_prefix(ledger,ROOT,pilot,config,runtime,quotas,provider,index,kind,prefix))
                        if not result or result["committed_steps"]<prefix:
                            return 2
                        print(json.dumps({"prefix":prefix,"stream":index,"policy":kind,"committed_steps":result["committed_steps"],"reserved":ledger.summary().reserved_units}),flush=True)
                state={"phase":"normal_pilot","completed_prefix":prefix,"committed_predictions":prefix*8,"budget":asdict(ledger.summary())}
                (ROOT/"runs/phase5-progress.json").write_text(json.dumps(state,indent=2)+"\n")
            for prefix in range(1,5):
                for index in STREAMS:
                    for kind in ("utility_ucb","reversible"):
                        result=invoke(lambda:run_prefix(ledger,ROOT,pilot,config,runtime,quotas,provider,index,kind,prefix,exact=True))
                        if not result or result["committed_steps"]<prefix:
                            return 2
                        print(json.dumps({"phase":"exact_control","prefix":prefix,"stream":index,"policy":kind,"reserved":ledger.summary().reserved_units}),flush=True)
            controls=Controls(ledger,protocol,config,runtime,quotas,provider)
            for probe in protocol["control_probes"]:
                result=invoke(lambda:controls.call(probe))
                if not result or result["status"]!="completed":
                    return 2
                print(json.dumps({"phase":"memory_control",**result,"reserved":ledger.summary().reserved_units}),flush=True)
            (ROOT/"runs/phase5-progress.json").write_text(json.dumps({"phase":"completed","committed_predictions":400,"exact_control_predictions":16,"memory_control_predictions":18,"budget":asdict(ledger.summary())},indent=2)+"\n")
            print(json.dumps({"status":"completed","budget":asdict(ledger.summary())}),flush=True)
        except BudgetExceeded:
            print(json.dumps({"status":"stopped","reason":"allocation_or_request_ceiling","budget":asdict(ledger.summary())}),flush=True)
            return 2
        finally:
            provider.close()
    return 0


if __name__=="__main__":
    raise SystemExit(main())
