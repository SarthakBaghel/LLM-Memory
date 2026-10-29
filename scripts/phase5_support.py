"""Phase 5 orchestration helpers; the frozen scientific modules stay unchanged."""
from dataclasses import asdict, replace
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time

from umem.benchmark import Family
from umem.budget import AttemptStatus, BudgetExceeded, ErrorCategory, LedgerError, utc_now
from umem.config import Stage, canonical_json, from_dict
from umem.contracts import MemoryBank, Selection
from umem.pilot_start import POLICIES, STREAMS, pilot_run
from umem.policies import make_policy
from umem.prompts import render_prompt
from umem.provider import InferenceRequest, ProviderFailure
from umem.recovery import file_hash, sha
from umem.runner import ExperimentRunner
from umem.runtime import Quotas, RuntimeConfig
from umem.storage import RunStore, writer_lock
from umem.stream_io import _write_new, load_evaluator_bundle


def load_frozen(root):
    plan=json.loads((root/"runs/pilot-plan.json").read_text())
    for relative, expected in plan["provenance"]["source_sha256"].items():
        if file_hash(root/relative)!=expected:
            raise LedgerError("A frozen pilot source changed; refusing continuation")
    return plan,from_dict(plan["config"]),RuntimeConfig(**plan["runtime"]),Quotas(**plan["configured_controls"])


def control_probes(root, config):
    probes=[]
    for index in STREAMS:
        bundle=load_evaluator_bundle(root,Family.DEVELOPMENT,index)
        truth={m.memory_id:m.true_output for m in bundle.evaluator.memories}
        clean=MemoryBank(tuple(replace(m,stored_output=truth[m.memory_id]) for m in bundle.public.bank.entries))
        for q,target in zip(bundle.public.queries[:3],bundle.evaluator.queries[:3]):
            from umem.retrieval import nearest_selection
            selection=nearest_selection(q,bundle.public.bank,6)
            for condition in ("no_memory","clean","corrupted"):
                rendered=render_prompt(q,clean if condition=="clean" else bundle.public.bank,
                    Selection(()) if condition=="no_memory" else selection,input_decimals=3,retrieval_count=6,allow_no_memory=True)
                probes.append({"control_id":f"{bundle.public.stream_id}-q{q.step_id}-{condition}","condition":condition,
                               "stream_id":bundle.public.stream_id,"step_id":q.step_id,"prompt":rendered.text,"target":target.target})
    return probes


def freeze_execution(root, ledger, pilot, config):
    protocol={"version":"phase5-v1","pilot_plan_sha256":sha(pilot),"starting_committed_steps":8,
              "starting_global_requests":34,"phase4_actual_requests":32,
              "allocation":{"normal_predictions":400,"additional_control_requests":28,"extra_attempts":40,"cumulative_ceiling":500},
              "allocation_note":"Reassign 8 unused Phase 4 reservation units (40 minus 32) to exact-feedback controls. 32+400+28+40=500; cached requests stay unused.",
              "main_schedule":"For each prefix 2..50, rotate stream and policy order deterministically; preserve each run's sequential state.",
              "control_probes":control_probes(root,config),
              "exact_feedback_controls":{"policies":["utility_ucb","reversible"],"streams":list(STREAMS),"prefix":4},
              "control_accounting":"12 new no-memory/clean prompts plus 16 exact-feedback steps, maximum 28 first physical attempts; corrupted references reuse matched similarity responses.",
              "freeze_gates":{"all_normal_steps":400,"all_exact_control_steps":16,"numeric_valid_rate":.95,
                 "clean_mae_improvement":.25,"absolute_corruption_mae_difference":.25,
                 "reversible_memories_with_at_least_4_exposures_each_stream":12,
                 "minimum_suppressions":1,"minimum_reconsiderations":2,
                 "noisy_candidate_minus_ucb_minimum":-.05,"noisy_each_stream_minimum":-.10,
                 "exact_control_candidate_minus_ucb_minimum":-.125},
              "interpretation":"Engineering gates before main-study freeze, not statistical significance. Two noisy streams and eight exact-control predictions per policy give weak evidence; no superiority claim.",
              "source_sha256":{p:file_hash(root/p) for p in ("scripts/run_phase5.py","scripts/phase5_support.py")}}
    path=root/"runs/phase5-execution.json"
    with writer_lock(ledger.path.parent):
        if path.exists():
            if canonical_json(json.loads(path.read_text()))!=canonical_json(protocol):
                raise LedgerError("Frozen Phase 5 execution changed")
        else:
            if ledger.summary().reserved_units!=34:
                raise LedgerError("Expected the saved 34-request pilot start")
            _write_new(path,protocol,True)
        ledger.db.execute("CREATE TABLE IF NOT EXISTS phase5_protocol(identity TEXT PRIMARY KEY,protocol_json TEXT NOT NULL)")
        ledger.db.execute("INSERT OR IGNORE INTO phase5_protocol VALUES(?,?)",(sha(protocol),canonical_json(protocol)))
    return protocol


def install_allocation_guard(ledger):
    """Extra attempts share one cap; normal/control first attempts keep their caps."""
    reserve=ledger.reserve
    def guarded(run_id,request_sha256,attempt_id=None):
        with ledger.transaction():
            run=ledger.db.execute("SELECT stage FROM experiment_runs WHERE run_id=?",(run_id,)).fetchone()
            if run and run[0]==Stage.PILOT.value:
                rows=ledger.db.execute("""SELECT a.run_id,a.request_sha256,COUNT(*) n FROM attempts a
                    JOIN experiment_runs r USING(run_id) WHERE r.stage='pilot' GROUP BY a.run_id,a.request_sha256""").fetchall()
                extras=sum(r["n"]-1 for r in rows)
                own=next((r for r in rows if r["run_id"]==run_id and r["request_sha256"]==request_sha256),None)
                if own is not None and extras>=40:
                    raise BudgetExceeded("Shared Phase 5 extra-attempt allowance reached")
                controls=sum(r["run_id"].startswith(("phase5-control-","phase5-exact-")) for r in rows)
                normals=sum(r["run_id"].startswith("pilot-v1-development-") for r in rows)
                if own is None and ((run_id.startswith(("phase5-control-","phase5-exact-")) and controls>=28)
                                    or (run_id.startswith("pilot-v1-development-") and normals>=400)):
                    raise BudgetExceeded("Phase 5 first-attempt allocation reached")
            return reserve(run_id,request_sha256,attempt_id)
    ledger.reserve=guarded


def run_prefix(ledger,root,pilot,config,runtime,quotas,provider,index,kind,prefix,*,exact=False,**kwargs):
    if not exact:
        return pilot_run(ledger,root,config,runtime,quotas,provider,pilot["provenance"],index,kind,steps=prefix,**kwargs)
    stream=load_evaluator_bundle(root,Family.DEVELOPMENT,index)
    policy=make_policy(kind,config.policy,6,config.seeds.policy)
    runner=ExperimentRunner(ledger,f"phase5-exact-development-{index:03d}-{kind}",config,
        replace(runtime,feedback_mode="exact"),quotas,policy,stream,provider,pilot["provenance"],**kwargs)
    return runner.run(max_steps=prefix)


class Controls:
    def __init__(self,ledger,protocol,config,runtime,quotas,provider,*,now=time.time):
        self.ledger,self.db,self.protocol=ledger,ledger.db,protocol
        self.config,self.runtime,self.quotas,self.provider,self.now=config,runtime,quotas,provider,now
        self.store=RunStore(ledger)
        self.identity=sha(protocol)
        self.db.execute("""CREATE TABLE IF NOT EXISTS phase5_controls(
            control_id TEXT PRIMARY KEY,identity TEXT NOT NULL,request_key TEXT NOT NULL,
            attempt_id TEXT REFERENCES attempts(attempt_id),completed INTEGER NOT NULL DEFAULT 0,wake_at REAL,error TEXT)""")

    def call(self,p):
        with writer_lock(self.ledger.path.parent):
            return self._call(p)

    def _call(self,p):
        if p not in self.protocol["control_probes"]:
            raise LedgerError("Control differs from frozen protocol")
        req=InferenceRequest(p["prompt"],self.config.decoding,self.runtime.thinking_budget,self.runtime.thinking_level)
        key=req.fingerprint(self.provider.namespace)
        row=self.db.execute("SELECT * FROM phase5_controls WHERE control_id=?",(p["control_id"],)).fetchone()
        if row and (row["identity"]!=self.identity or row["request_key"]!=key):
            raise LedgerError("Control identity changed")
        cached=self.store.cached(key)
        if cached:
            with self.ledger.transaction():
                self.db.execute("INSERT INTO phase5_controls VALUES(?,?,?,?,1,NULL,NULL) ON CONFLICT(control_id) DO UPDATE SET attempt_id=excluded.attempt_id,completed=1,wake_at=NULL,error=NULL",
                    (p["control_id"],self.identity,key,cached[0]))
            return {"status":"completed","control_id":p["control_id"],"cached":True}
        if row and row["wake_at"] and row["wake_at"]>self.now():
            return {"status":"paused","wake_at_unix":row["wake_at"],"reason":row["error"]}
        run_id="phase5-control-"+p["control_id"]
        attempt=self.ledger.get_attempt(row["attempt_id"]) if row and row["attempt_id"] else None
        if attempt and attempt.status is AttemptStatus.DISPATCHED:
            self.ledger.transition(attempt.attempt_id,AttemptStatus.AMBIGUOUS,error=ErrorCategory.INTERRUPTED)
            attempt=None
        if attempt and attempt.status is not AttemptStatus.RESERVED:
            attempt=None
        count=self.db.execute("SELECT COUNT(*) FROM attempts WHERE run_id=?",(run_id,)).fetchone()[0]
        if attempt is None and count>=3:
            return {"status":"stopped","reason":"control_attempt_limit"}
        if row and row["error"] in {"permission","invalid_request","quota_unknown","daily_quota"}:
            return {"status":"stopped","reason":row["error"]}
        bound=len(p["prompt"].encode())+128
        reason,wake=self.store.rate_gate(self.config.decoding.model_id,self.quotas,self.now(),bound)
        if reason:
            return {"status":"paused","reason":reason,"wake_at_unix":wake}
        if attempt is None:
            with self.ledger.transaction():
                self.ledger.register_run(run_id,Stage.PILOT,self.identity,self.config.decoding.model_id)
                attempt=self.ledger.reserve(run_id,key)
                self.db.execute("INSERT INTO phase5_controls VALUES(?,?,?,?,0,NULL,NULL) ON CONFLICT(control_id) DO UPDATE SET attempt_id=excluded.attempt_id,wake_at=NULL,error=NULL",
                                (p["control_id"],self.identity,key,attempt.attempt_id))
        ticket=self.store.dispatch(attempt,self.provider.namespace,key,self.now(),bound)
        try:
            response=self.provider.generate(req,ticket)
        except ProviderFailure as exc:
            with self.ledger.transaction():
                self.ledger.transition(attempt.attempt_id,AttemptStatus.AMBIGUOUS if exc.category in {ErrorCategory.TIMEOUT,ErrorCategory.NETWORK} else AttemptStatus.FAILED,error=exc.category)
                wake=self.now()+max(2.,exc.retry_after or 0.)
                self.db.execute("UPDATE phase5_controls SET wake_at=?,error=? WHERE control_id=?",(wake,exc.category.value,p["control_id"]))
            return {"status":"paused","reason":exc.category.value,"wake_at_unix":wake}
        self.store.save_response(attempt.attempt_id,key,response)
        self.db.execute("UPDATE phase5_controls SET completed=1,wake_at=NULL,error=NULL WHERE control_id=?",(p["control_id"],))
        return {"status":"completed","control_id":p["control_id"],"cached":False}
