#!/usr/bin/env python3
"""Begin each of the eight pilot runs after recomputing recovery gates."""
from dataclasses import asdict
from importlib.metadata import version
import argparse
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from umem.budget import open_project_ledger
from umem.config import load_config
from umem.experiment_cli import provenance
from umem.pilot_start import POLICIES,STREAMS,pilot_run,prepare_pilot
from umem.provider import GeminiProvider
from umem.recovery import RecoverySession,analyze_recovery,file_hash
from umem.storage import writer_lock


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--steps",type=int,default=1,help="Committed prefix per run (1 to 50)")
    args=parser.parse_args()
    if type(args.steps) is not int or not 1<=args.steps<=50:
        raise ValueError("Pilot prefix must be 1 to 50")
    base=load_config(ROOT / "configs/phase0.json")
    protocol=json.loads((ROOT / "runs/phase4-recovery-plan.json").read_text())
    if not all(file_hash(ROOT / p)==h for p,h in protocol["original_sha256"].items()):
        raise ValueError("Original feasibility records changed")
    source=provenance(ROOT)
    source["source_sha256"]["scripts/start_pilot.py"]=file_hash(ROOT / "scripts/start_pilot.py")
    source["source_sha256"]["scripts/recover_phase4.py"]=file_hash(ROOT / "scripts/recover_phase4.py")
    with open_project_ledger(ROOT,base.budget) as ledger:
        with writer_lock(ledger.path.parent):
            stub=SimpleNamespace(namespace=f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1",is_mock=False)
            session=RecoverySession(ledger,stub,protocol)
            stops=[dict(r) for r in ledger.db.execute("SELECT model,reason FROM recovery_stops WHERE identity=?",(session.identity,))]
            result=analyze_recovery(protocol,session.records(),stops)
        plan,config,runtime,quotas=prepare_pilot(ROOT,ledger,base,protocol,result,source)
        if not args.live:
            print(json.dumps({"status":"prepared","model":config.decoding.model_id,"requests_added":0}))
            return 0
        provider=GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key",runtime)
        before=asdict(ledger.summary())
        results=[]
        halt=False
        try:
            for index in STREAMS:
                for kind in POLICIES:
                    while True:
                        current=pilot_run(ledger,ROOT,config,runtime,quotas,provider,source,index,kind,steps=args.steps)
                        if current["committed_steps"]>=args.steps or current["wake_at_unix"] is None:
                            break
                        delay=current["wake_at_unix"]-time.time()
                        if delay>60:
                            break
                        time.sleep(max(0.,min(delay,10.)))
                    results.append(current)
                    print(json.dumps(current),flush=True)
                    if current["committed_steps"]<args.steps:
                        halt=True
                        break
                if halt:
                    break
        finally:
            provider.close()
        summary={"version":"pilot-start-v1","selected_model":config.decoding.model_id,"target_steps_per_run":args.steps,
                 "planned_predictions":400,"committed_predictions":sum(r["committed_steps"] for r in results),
                 "requests_added_this_invocation":ledger.summary().reserved_units-before["reserved_units"],
                 "budget":asdict(ledger.summary()),"runs":results,
                 "interpretation":"Pilot initiation only; no policy-performance conclusion or protocol freeze for final evaluation."}
        (ROOT / "reports/phase5_start.json").write_text(json.dumps(summary,indent=2)+"\n")
        print(json.dumps({k:summary[k] for k in ("selected_model","committed_predictions","requests_added_this_invocation","budget")}),flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
