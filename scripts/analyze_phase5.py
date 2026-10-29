#!/usr/bin/env python3
"""Offline audit, pilot report, and conditional main-study protocol freeze."""
from collections import Counter
from dataclasses import asdict,replace
from datetime import datetime
import argparse
import json
import math
import os
from pathlib import Path
import sqlite3
import statistics
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from phase5_support import load_frozen
from umem.benchmark import Family,generate_stream,load_generator_config
from umem.config import Stage,canonical_json
from umem.contracts import Eligibility
from umem.evaluation_contracts import QueryTruth
from umem.evaluator import evaluate_response
from umem.phase0 import deny_network
from umem.pilot_start import POLICIES,STREAMS
from umem.policies import make_policy
from umem.policies.state_io import selection_to_json,state_to_json
from umem.prompts import render_prompt
from umem.provider import InferenceRequest
from umem.recovery import file_hash,sha
from umem.stream_io import bundle_paths,export_bundle,load_evaluator_bundle


def analyze_run(db,root,pilot,config,run_id,index,kind,planned,*,exact=False):
    stream=load_evaluator_bundle(root,Family.DEVELOPMENT,index)
    bad={m.memory_id for m in stream.evaluator.memories if m.corrupted}
    policy=make_policy(kind,config.policy,6,config.seeds.policy)
    state=policy.initialize(stream.public.bank,stream.public.stream_id)
    row=db.execute("SELECT * FROM runner_runs WHERE run_id=?",(run_id,)).fetchone()
    rows=db.execute("SELECT * FROM runner_episodes WHERE run_id=? AND committed=1 ORDER BY step_id",(run_id,)).fetchall()
    errors=[];results=[];events=[];selected=[];exposure=Counter();opportunities=Counter();trajectory=[]
    active_suppressions={};recoveries=[]
    if row is None:
        return {"run_id":run_id,"stream":stream.public.stream_id,"policy":kind,"committed":0,"planned":planned,"complete":False,
                "integrity_errors":["missing_run"],"true_success_rate":None,"events":{},"exposure_counts":{},"scores":[],"selected":[]}
    manifest=json.loads(row["manifest_json"])
    expected_runtime={**pilot["runtime"],"feedback_mode":"exact" if exact else pilot["runtime"]["feedback_mode"]}
    if (manifest["config"]!=config.to_dict() or manifest["runtime"]!=expected_runtime
            or manifest["quotas"]!=pilot["configured_controls"] or manifest["policy_sha256"]!=policy.signature
            or manifest["provenance"]!=pilot["provenance"]):
        errors.append("frozen_manifest_mismatch")
    for step,episode in enumerate(rows):
        query=stream.public.queries[step]
        rendered=render_prompt(query,stream.public.bank,policy.select(query,stream.public.bank,state),input_decimals=3,retrieval_count=6)
        if episode["step_id"]!=step or selection_to_json(rendered.selection)!=episode["selection_json"] or rendered.text!=episode["prompt"]:
            errors.append(f"selection_or_prompt_mismatch:{step}")
        stored=db.execute("SELECT response_json FROM provider_responses WHERE attempt_id=?",(episode["response_attempt"],)).fetchone()
        if stored is None:
            errors.append(f"missing_response:{step}");break
        response=json.loads(stored[0])
        request=InferenceRequest(rendered.text,config.decoding,expected_runtime["thinking_budget"],expected_runtime["thinking_level"])
        expected_key=request.fingerprint(manifest["provider_namespace"])
        origin=db.execute("SELECT a.request_sha256,a.model_id,d.namespace FROM attempts a JOIN request_dispatches d USING(attempt_id) WHERE a.attempt_id=?",(episode["response_attempt"],)).fetchone()
        if (episode["request_key"]!=expected_key or origin is None or origin["request_sha256"]!=expected_key
                or origin["namespace"]!=manifest["provider_namespace"] or origin["model_id"]!=config.decoding.model_id):
            errors.append(f"response_request_identity_mismatch:{step}")
        truth=stream.evaluator.queries[step]
        if exact:
            truth=replace(truth,flip_feedback=False)
        score=evaluate_response(response["text"],truth,config.benchmark.success_tolerance)
        if canonical_json(asdict(score))!=episode["result_json"]:
            errors.append(f"score_or_feedback_mismatch:{step}")
        update=policy.observe(rendered.selection,score.observed_feedback,state)
        if canonical_json([asdict(e) for e in update.events])!=episode["events_json"]:
            errors.append(f"policy_event_mismatch:{step}")
        ids=[e.memory_id for e in rendered.selection.entries]
        selected.append(ids);exposure.update(ids)
        opportunities.update(rendered.selection.context.relevant_suppressed_ids)
        for event in update.events:
            item={"step":step,"kind":event.kind.value,"memory_id":event.memory_id,"corrupted":event.memory_id in bad if event.memory_id else None}
            events.append(item)
            if event.kind.value=="suppressed":
                active_suppressions[(event.memory_id,event.after.epoch)]={"memory_id":event.memory_id,"corrupted":event.memory_id in bad,
                    "start_step":step,"opportunity_start":event.after.relevant_opportunities}
            elif event.kind.value=="restored":
                key=(event.memory_id,event.before.epoch)
                prior=active_suppressions.pop(key,None)
                if prior is None:
                    errors.append(f"restoration_without_suppression:{step}")
                else:
                    recoveries.append({**prior,"end_step":step,"task_delay":step-prior["start_step"],
                        "relevant_opportunities":event.before.relevant_opportunities-prior["opportunity_start"],"censored":False})
        state=update.state
        trajectory.append({"step":step+1,"active":sum(e.eligibility is Eligibility.ACTIVE for e in state.evidence),
                           "suppressed":sum(e.eligibility is Eligibility.SUPPRESSED for e in state.evidence),
                           "deleted":sum(e.eligibility is Eligibility.DELETED for e in state.evidence)})
        results.append({"step":step,"true_success":score.true_success,"observed_success":score.observed_feedback.success,
                        "absolute_error":float(score.absolute_error) if score.absolute_error is not None else None,
                        "parse_error":score.parse_error,"corrupted_selected":sum(mid in bad for mid in ids),
                        "probation_slots":sum(e.role.value=="probation" for e in rendered.selection.entries),
                        "cached":bool(episode["cache_hit"]),"response_attempt":episode["response_attempt"]})
    if state_to_json(state)!=row["state_json"]:
        errors.append("final_state_replay_mismatch")
    for (memory_id,epoch),prior in active_suppressions.items():
        evidence=next(e for e in state.evidence if e.memory_id==memory_id and e.epoch==epoch)
        recoveries.append({**prior,"end_step":None,"task_delay":None,
                           "relevant_opportunities":evidence.relevant_opportunities-prior["opportunity_start"],"censored":True})
    counts=[exposure[m.memory_id] for m in stream.public.bank.entries]
    total=sum(counts)
    entropy=-sum((n/total)*math.log(n/total) for n in counts if n)/math.log(24) if total else None
    gini=sum((2*i-25)*n for i,n in enumerate(sorted(counts),1))/(24*total) if total else None
    errors_valid=[s["absolute_error"] for s in results if s["absolute_error"] is not None]
    event_counts=Counter(e["kind"] for e in events)
    return {"run_id":run_id,"stream":stream.public.stream_id,"policy":kind,"committed":len(results),"planned":planned,
            "complete":len(results)==planned,"status":row["status"],"reason":row["reason"],"integrity_errors":errors,
            "true_successes":sum(s["true_success"] for s in results),
            "true_success_rate":sum(s["true_success"] for s in results)/len(results) if results else None,
            "observed_success_rate":sum(s["observed_success"] for s in results)/len(results) if results else None,
            "feedback_disagreements":sum(s["true_success"]!=s["observed_success"] for s in results),
            "valid_outputs":len(errors_valid),"mae":statistics.mean(errors_valid) if errors_valid else None,
            "cached_predictions":sum(s["cached"] for s in results),"exposure_counts":dict(exposure),
            "memories_with_at_least_4_exposures":sum(n>=4 for n in counts),"median_exposures":statistics.median(counts),
            "normalized_exposure_entropy":entropy,"exposure_gini":gini,
            "top6_exposure_fraction":sum(sorted(counts,reverse=True)[:6])/total if total else None,
            "corrupted_exposure_fraction":sum(s["corrupted_selected"] for s in results)/total if total else None,
            "events":dict(event_counts),"event_trace":events,"recovery_intervals":recoveries,
            "correct_memory_suppression_events":sum(e["kind"]=="suppressed" and not e["corrupted"] for e in events),
            "correct_memory_deletion_events":sum(e["kind"]=="deleted" and not e["corrupted"] for e in events),
            "relevant_suppressed_opportunities":sum(opportunities.values()),"eligibility_trajectory":trajectory,
            "scores":results,"selected":selected}


def evaluate_gates(report,thresholds):
    normal=report["normal_runs"];exact=report["exact_runs"]
    complete=len(normal)==8 and all(r["committed"]==50 for r in normal)
    exact_complete=len(exact)==4 and all(r["committed"]==4 for r in exact)
    valid=sum(r.get("valid_outputs",0) for r in normal)
    n=sum(r["committed"] for r in normal)
    reversible=[r for r in normal if r["policy"]=="reversible"]
    deltas=report["noisy_stream_contrasts"]
    exact_deltas=report["exact_stream_contrasts"]
    memory=report["memory_control_summary"]
    integrity=all(not r["integrity_errors"] for r in normal+exact) and not report.get("control_integrity_errors",[])
    parse=valid/n if n else None
    checks={"normal_complete":complete,"exact_controls_complete":exact_complete,
            "all_memory_controls_complete":report["memory_controls_complete"],
            "offline_replay_integrity":integrity,
            "numeric_validity":parse is not None and parse>=thresholds["numeric_valid_rate"],
            "memory_signal":memory.get("clean_mae_improvement") is not None and memory["clean_mae_improvement"]>=.25
                and abs(memory["corrupted_minus_clean_mae"])>=.25,
            "repeated_exposure":len(reversible)==2 and all(r.get("memories_with_at_least_4_exposures",0)>=12 for r in reversible),
            "suppression_exercised":sum(r["events"].get("suppressed",0) for r in reversible)>=1,
            "reconsideration_exercised":sum(r["events"].get("reconsidered",0) for r in reversible)>=2,
            # Pilot success contrasts have 1/50 (pooled 1/100) resolution;
            # remove binary floating-point ulps at the prespecified margins.
            "noisy_competitiveness":complete and len(deltas)==2 and round(statistics.mean(deltas),12)>=-.05 and round(min(deltas),12)>=-.10,
            "exact_control_non_degradation":exact_complete and len(exact_deltas)==2 and statistics.mean(exact_deltas)>=-.125,
            "budget_compliance":report["budget"]["reserved_units"]<=500 and report["extra_attempts"]<=40
                and report["control_first_attempts"]<=28 and report["normal_first_attempts"]<=400}
    return {"checks":checks,"passed":all(checks.values()),"numeric_valid_rate":parse,
            "blocked_reasons":[name for name,value in checks.items() if not value]}


def analyze(root):
    pilot,config,runtime,quotas=load_frozen(root)
    protocol=json.loads((root/"runs/phase5-execution.json").read_text())
    db=sqlite3.connect(f"file:{root/'runs/experiment-ledger.sqlite3'}?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        db.execute("BEGIN")
        normal=[analyze_run(db,root,pilot,config,f"pilot-v1-development-{i:03d}-{k}",i,k,50) for i in STREAMS for k in POLICIES]
        exact=[analyze_run(db,root,pilot,config,f"phase5-exact-development-{i:03d}-{k}",i,k,4,exact=True) for i in STREAMS for k in ("utility_ucb","reversible")]
        contrasts=[];exact_contrasts=[];overlap={}
        for i in STREAMS:
            group=[r for r in normal if r["stream"]==f"development-{i:03d}"]
            ucb=next(r for r in group if r["policy"]=="utility_ucb");r=next(r for r in group if r["policy"]=="reversible")
            if r["true_success_rate"] is not None and ucb["true_success_rate"] is not None:
                contrasts.append(r["true_success_rate"]-ucb["true_success_rate"])
            paired=list(zip(r["selected"],ucb["selected"]))
            overlap[f"development-{i:03d}"]={"paired_steps":len(paired),
                "identical_context_fraction":sum(a==b for a,b in paired)/len(paired) if paired else None,
                "mean_shared_memory_fraction":statistics.mean(len(set(a)&set(b))/6 for a,b in paired) if paired else None}
            e=[x for x in exact if x["stream"]==f"development-{i:03d}"]
            eu=next(x for x in e if x["policy"]=="utility_ucb");er=next(x for x in e if x["policy"]=="reversible")
            if er["true_success_rate"] is not None and eu["true_success_rate"] is not None:
                exact_contrasts.append(er["true_success_rate"]-eu["true_success_rate"])
        controls=[];control_integrity_errors=[]
        table=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='phase5_controls'").fetchone()
        for p in protocol["control_probes"]:
            row=db.execute("SELECT * FROM phase5_controls WHERE control_id=?",(p["control_id"],)).fetchone() if table else None
            source=db.execute("SELECT response_json FROM provider_responses WHERE attempt_id=?",(row["attempt_id"],)).fetchone() if row and row["completed"] else None
            if source:
                response=json.loads(source[0])
                original=db.execute("SELECT a.request_sha256,a.model_id,d.namespace FROM attempts a JOIN request_dispatches d USING(attempt_id) WHERE a.attempt_id=?",(row["attempt_id"],)).fetchone()
                namespace=db.execute("SELECT manifest_json FROM runner_runs WHERE run_id LIKE 'pilot-v1-development-%' LIMIT 1").fetchone()
                namespace=json.loads(namespace[0])["provider_namespace"] if namespace else None
                request=InferenceRequest(p["prompt"],config.decoding,runtime.thinking_budget,runtime.thinking_level)
                expected_key=request.fingerprint(namespace) if namespace else None
                if (row["identity"]!=sha(protocol) or row["request_key"]!=expected_key or original is None
                        or original["request_sha256"]!=expected_key or original["namespace"]!=namespace
                        or original["model_id"]!=config.decoding.model_id):
                    control_integrity_errors.append(p["control_id"])
                score=evaluate_response(response["text"],QueryTruth(p["stream_id"],p["step_id"],p["target"],False),1.)
                controls.append({"control_id":p["control_id"],"condition":p["condition"],"stream":p["stream_id"],
                    "step":p["step_id"],"success":score.true_success,"absolute_error":float(score.absolute_error) if score.absolute_error is not None else None,
                    "parse_error":score.parse_error,"response_attempt":row["attempt_id"]})
        mstats={}
        for c in ("no_memory","clean","corrupted"):
            group=[x for x in controls if x["condition"]==c]
            errs=[x["absolute_error"] for x in group if x["absolute_error"] is not None]
            mstats[c]={"responses":len(group),"valid":len(errs),"successes":sum(x["success"] for x in group),"mae":statistics.mean(errs) if errs else None}
        msummary={"conditions":mstats,"clean_mae_improvement":None,"corrupted_minus_clean_mae":None}
        if all(x["valid"]==6 for x in mstats.values()):
            msummary["clean_mae_improvement"]=mstats["no_memory"]["mae"]-mstats["clean"]["mae"]
            msummary["corrupted_minus_clean_mae"]=mstats["corrupted"]["mae"]-mstats["clean"]["mae"]
        attempts=db.execute("SELECT a.*,e.stage FROM attempts a JOIN experiment_runs e USING(run_id)").fetchall()
        p_attempts=[dict(a) for a in attempts if a["stage"]=="pilot"]
        groups=Counter((a["run_id"],a["request_sha256"]) for a in p_attempts)
        responses={}
        for a in p_attempts:
            raw=db.execute("SELECT response_json FROM provider_responses WHERE attempt_id=?",(a["attempt_id"],)).fetchone()
            responses[a["attempt_id"]]=json.loads(raw[0]) if raw else None
        token_usage={f:{"known_sum":sum(r[f] for r in responses.values() if r and r[f] is not None),
                        "unknown_attempts":sum(r is None or r[f] is None for r in responses.values())}
                     for f in ("input_tokens","output_tokens","thinking_tokens","total_tokens")}
        continuation_start=db.execute("""SELECT MIN(d.dispatched_unix) FROM request_dispatches d
            JOIN episode_attempts e USING(attempt_id) WHERE e.run_id LIKE 'pilot-v1-development-%' AND e.step_id>=1""").fetchone()[0]
        dispatch_times=[r[0] for r in db.execute("""SELECT d.dispatched_unix FROM request_dispatches d
            JOIN attempts a USING(attempt_id) JOIN experiment_runs e USING(run_id) WHERE e.stage='pilot'""")]
        finish=max((datetime.fromisoformat(a["updated_at"]).timestamp() for a in p_attempts),default=None)
        span=finish-continuation_start if continuation_start is not None and finish is not None else None
        continuation_calls=sum(t>=continuation_start for t in dispatch_times) if continuation_start is not None else 0
        result={"version":"phase5-analysis-v1","execution_protocol_sha256":sha(protocol),"model":config.decoding.model_id,
                "normal_runs":normal,"exact_runs":exact,"noisy_stream_contrasts":contrasts,"exact_stream_contrasts":exact_contrasts,
                "context_overlap":overlap,"memory_controls":controls,"memory_controls_complete":len(controls)==18,
                "control_integrity_errors":control_integrity_errors,
                "memory_control_summary":msummary,"token_usage":token_usage,
                "physical_pilot_attempts":len(p_attempts),"attempt_status_counts":dict(Counter(a["status"] for a in p_attempts)),
                "extra_attempts":sum(n-1 for n in groups.values()),
                "normal_first_attempts":sum(run.startswith("pilot-v1-development-") for run,key in groups),
                "control_first_attempts":sum(run.startswith(("phase5-control-","phase5-exact-")) for run,key in groups),
                "budget":{"reserved_units":len(attempts),"global_limit":3000,"pilot_limit":500,"remaining_units":3000-len(attempts)},
                "continuation_wall_seconds":span,"continuation_physical_requests":continuation_calls,
                "observed_continuation_requests_per_minute":continuation_calls*60/span if span and span>0 else None,
                "throughput_note":"Measured continuation span starts after the original one-step initiation; pauses/restarts are included. This is observed throughput, not maximum capacity or a completion-time promise.",
                "success_latency_ms_median":statistics.median(r["latency_ms"] for r in responses.values() if r) if any(responses.values()) else None}
        result["freeze_decision"]=evaluate_gates(result,protocol["freeze_gates"])
        result["decision"]="ready_to_freeze" if result["freeze_decision"]["passed"] else "blocked_or_inconclusive"
        return result,pilot,protocol,config
    finally:
        db.close()


def freeze_main(root,result,pilot,execution,config):
    if not result["freeze_decision"]["passed"]:
        payload={"status":"blocked","phase5_execution_sha256":sha(execution),"reasons":result["freeze_decision"]["blocked_reasons"],
                 "main_inference_authorized":False,"evaluation_manifests_generated":False}
    else:
        generator=load_generator_config(root/"configs/benchmark.json")
        seals=[]
        for i in range(3):
            paths=bundle_paths(root,Family.EVALUATION,i)
            expected=generate_stream(config.benchmark,generator,config.seeds,Family.EVALUATION,i,100)
            if not any(p.exists() for p in paths.values()):
                export_bundle(root,expected,i)
            # Integrity regeneration only: no predictions, fitting, task scores,
            # policy selection, or final-performance diagnostics are computed.
            sealed=load_evaluator_bundle(root,Family.EVALUATION,i)
            if sealed.recipe_json!=expected.recipe_json:
                raise ValueError("Evaluation manifest differs from frozen recipe")
            seals.append(json.loads(paths["seal"].read_text()))
        payload={"status":"frozen","phase5_execution_sha256":sha(execution),"selected_model":config.decoding.model_id,
                 "config":replace(config,stage=Stage.MAIN).to_dict(),"runtime":pilot["runtime"],"policies":pilot["policies"],"policy_provenance":pilot["provenance"],
                 "configured_controls":pilot["configured_controls"],"verified_account_quotas":pilot.get("verified_account_quotas"),
                 "execution_provenance":execution["source_sha256"],"analysis_source_sha256":file_hash(root/"scripts/analyze_phase5.py"),
                 "policy_formulas":{
                    "similarity":"S=(cosine+1)/2; zero vectors use cosine 0. Stable memory-ID tie breaking.",
                    "posterior":"Beta(1+successes,1+failures); mean=(successes+1)/(exposures+2). Only observed feedback updates counters.",
                    "utility":"Q=S+lambda*(2*posterior_mean-1), lambda=0.2.",
                    "utility_ucb":"Q+lambda*kappa*sqrt(log(1+total_exposures)/max(memory_exposures,1)), kappa=1. Retrieval-only adaptation, no RL training.",
                    "history_delete":"Delete when exposures>=3 and successes/exposures<0.5, preserving six active entries. Documented scaled reconstruction.",
                    "reversible":"Normal utility ranking; suppress at exposures>=4 and posterior Pr(p<0.5)>=0.95, preserving six active entries.",
                    "reconsideration":"Every fifth task replaces one normal slot using a suppressed entry in the original nearest 12; least probation exposure first, then seeded SHA-256 tie break.",
                    "restoration":"At least two fresh probation exposures and fresh-posterior Pr(p>0.5)>=0.8; archive the old epoch and reset evidence to the prior.",
                    "credit_assignment":"One observed task outcome is associated with all six selected memories. Posterior confidence is a heuristic, not calibrated individual causal harm."},
                 "feedback_conditions":{"exact":"Disable every stored feedback flip; initialize fresh policy state.",
                                        "noisy":"Apply the sealed 20-of-100 flip mask; initialize fresh policy state independently of exact runs."},
                 "task_generator":json.loads((root/"configs/benchmark.json").read_text()),"evaluation_seals":seals,
                 "main_design":{"policies":4,"independent_streams":3,"queries_per_stream":100,"feedback_flip_rates":[0.,.2],"normal_predictions":2400},
                 "primary_contrast":"Mean paired stream difference in true success: reversible minus utility-UCB, 20% flipped feedback",
                 "secondary":"Exact-feedback contrast, noise interaction, MAE, exposure, suppression, restoration and cost",
                 "analysis_units":"Independent streams; retain all three paired contrasts. Exploratory 95% percentile bootstrap over paired streams, 10000 resamples, seed 777; disclose n=3 and weak coverage. No task-level independent-sample tests, significance or power claim.",
                 "missing_data":"Invalid completed text counts as failure; transport errors do not update policy state. Stop/pause on infrastructure limits; incomplete unmatched coverage cannot establish a complete comparison.",
                 "denominators":"Primary success: all 100 planned tasks per completed stream/run. MAE uses valid finite predictions with parsing/coverage reported separately. Censored restoration cases retained.",
                 "retry_rules":"At most 3 physical attempts per episode; each is charged. Preserve cache references and ambiguous losses. Stop at 3000 overall; no new calls to repair completed invalid answers.",
                 "scheduling":"Balanced prefixes and rotating policy/stream/feedback order; one sequential worker with durable checkpoints",
                 "budget":{"global_ceiling":3000,"pilot_ceiling":500,"main_normal_predictions":2400,"remaining_extra_main_allowance":100},
                 "parameter_selection_history":"Initial 6-D/default-thinking feasibility failed; separate 3-query reasoning recovery selected Gemini medium after Gemma HTTP 500/503. Pilot settings unchanged; no policy grid or evaluation-result tuning.",
                 "main_inference_executed":False}
    path=root/"reports/protocol_freeze.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        old=json.loads(path.read_text())
        if old.get("status")=="frozen" and canonical_json(old)!=canonical_json(payload):
            raise ValueError("An already-frozen final protocol cannot be overwritten")
    path.write_text(json.dumps(payload,indent=2)+"\n")
    return payload


def write_report(root,result):
    reports=root/"reports";reports.mkdir(exist_ok=True)
    (reports/"phase5_verification.json").write_text(json.dumps(result,indent=2)+"\n")
    lines=["# Phase 5 development pilot","",f"Decision: **{result['decision']}**. Model: `{result['model']}`.",
           "All freeze gates and their values are recorded in phase5_verification.json.","",
           "Four policies, two independent 50-query noisy-feedback streams. Settings were frozen at pilot initiation and unchanged. All saved selections, scores, feedback, events and final states are replayed offline against the original policy code.","",
           "| Stream | Policy | Completed | True success | MAE | Corrupt exposure | Suppress / reconsider / restore |", "|---|---|---:|---:|---:|---:|---|"]
    for r in result["normal_runs"]:
        e=r["events"]
        lines.append(f"| {r['stream']} | {r['policy']} | {r['committed']}/50 | {r['true_success_rate']} | {r.get('mae')} | {r.get('corrupted_exposure_fraction')} | {e.get('suppressed',0)} / {e.get('reconsidered',0)} / {e.get('restored',0)} |")
    lines += ["",f"Paired noisy-feedback controller-minus-UCB success differences: `{result['noisy_stream_contrasts']}`.",
              f"Small exact-feedback control differences (four queries per stream): `{result['exact_stream_contrasts']}`.",
              "Two noisy streams and eight exact-control predictions per policy provide weak evidence. Gate margins are prespecified engineering criteria, not statistical significance. Correctness/corruption labels and task outcomes do not identify an individual memory's causal contribution.","",
              "## Interpretation","",
              "| Policy | Pooled successes / planned tasks |", "|---|---:|"]
    for kind in POLICIES:
        group=[r for r in result["normal_runs"] if r["policy"]==kind]
        lines.append(f"| {kind} | {sum(r.get('true_successes',0) for r in group)} / {sum(r['planned'] for r in group)} |")
    reversible=[r for r in result["normal_runs"] if r["policy"]=="reversible"]
    lines += ["",f"Reversible retrieval produced {sum(r['events'].get('suppressed',0) for r in reversible)} suppressions, "
              f"{sum(r['events'].get('reconsidered',0) for r in reversible)} reconsiderations, and "
              f"{sum(r['events'].get('restored',0) for r in reversible)} restorations. "
              f"{sum(r.get('correct_memory_suppression_events',0) for r in reversible)} suppression events involved correct stored outputs. "
              "Unrestored cases remain censored. This does not demonstrate successful memory recovery or calibrated identification of harmful examples.","",
              f"The exact-feedback control reused {sum(r.get('cached_predictions',0) for r in result['exact_runs'])} of "
              f"{sum(r['committed'] for r in result['exact_runs'])} saved predictions. Reuse is valid for identical requests, but these short prefixes cannot establish a feedback-noise interaction.","",
              "## Clean-memory diagnostic","", "```json",json.dumps(result["memory_control_summary"],indent=2),"```","",
              "The first three pilot queries per stream were fixed before continuing the pilot. Clean/no-memory controls are extra model requests; corrupted references reuse exact similarity contexts. No label from this diagnostic updates a pilot policy.","",
              "The diagnostic gate concerns mean absolute error. Report its binary success counts separately; an MAE improvement does not imply higher binary success. A six-query pass near the threshold is fragile evidence and does not establish a general memory advantage.","",
              "## Evidence and recovery","","| Stream / policy | Memories exposed ≥4 | Median exposures | Entropy | Gini | Correct-memory suppression | Relevant opportunities |", "|---|---:|---:|---:|---:|---:|---:|"]
    for r in result["normal_runs"]:
        lines.append(f"| {r['stream']} / {r['policy']} | {r.get('memories_with_at_least_4_exposures')} | {r.get('median_exposures')} | {r.get('normalized_exposure_entropy')} | {r.get('exposure_gini')} | {r.get('correct_memory_suppression_events')} | {r.get('relevant_suppressed_opportunities')} |")
    lines += ["", "Restoration intervals, relevant-opportunity delays and unrecovered/censored cases are retained in phase5_verification.json. No observed restoration does not establish successful recovery; sparse transition counts can block freezing.","",
              "## Accounting and limits","",f"Shared budget: `{result['budget']}`. Physical pilot/control attempts: {result['physical_pilot_attempts']}; extra attempts: {result['extra_attempts']}.",
              f"Attempt states: `{result['attempt_status_counts']}`. Median successful-response latency: {result['success_latency_ms_median']} ms.",
              f"Observed continuation: {result['continuation_wall_seconds']} seconds, {result['observed_continuation_requests_per_minute']} physical requests/minute. {result['throughput_note']}",
              "Token accounting counts each physical pilot attempt once; absent counters and lost responses remain unknown:","","```json",json.dumps(result["token_usage"],indent=2),"```","",
              "The allocation explicitly reassigns eight unused Phase 4 units to additional controls: 32 actual feasibility + 400 normal + 28 control + 40 extra = 500 cumulative maximum. Cache savings remain unused.","",
              "Final evaluation inference has not started. reports/protocol_freeze.json records readiness or explicit blockers. Final manifests are generated only when every gate passes; no final evaluation performance is used to tune methods.","",
              "Reproduce offline: `.venv/bin/python scripts/analyze_phase5.py --freeze`."]
    if all(r["committed"] for r in result["normal_runs"]):
        lines += ["", "## Pilot curves", "", "![Per-stream cumulative true success](phase5_success.png)", "",
                  "![Reversible eligibility counts](phase5_eligibility.png)", "",
                  "Curves describe two development streams. They are not confidence intervals or final-evaluation results."]
    (reports/"pilot.md").write_text("\n".join(lines)+"\n")


def write_figures(root,result):
    os.environ.setdefault("MPLCONFIGDIR",str(root/"runs/matplotlib"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    labels={"similarity":"Similarity","history_delete":"History deletion","utility_ucb":"Utility + UCB","reversible":"Reversible"}
    colors={"similarity":"#64748b","history_delete":"#d97706","utility_ucb":"#2563eb","reversible":"#059669"}
    fig,axes=plt.subplots(1,2,figsize=(11,4),sharey=True,layout="constrained")
    for ax,index in zip(axes,STREAMS):
        for r in result["normal_runs"]:
            if r["stream"]!=f"development-{index:03d}" or not r["scores"]:
                continue
            total=0;ys=[]
            for n,s in enumerate(r["scores"],1):
                total+=s["true_success"];ys.append(total/n)
            ax.plot(range(1,len(ys)+1),ys,label=labels[r["policy"]],color=colors[r["policy"]],linewidth=1.8)
        ax.set(title=f"Development stream {index:03d}",xlabel="Completed query",ylim=(0,1),xlim=(1,50))
        ax.grid(alpha=.2)
    axes[0].set_ylabel("Cumulative true success rate")
    axes[1].legend(loc="best",fontsize=8)
    fig.suptitle("Pilot: 20% feedback flips · two development streams",fontsize=12)
    fig.savefig(root/"reports/phase5_success.png",dpi=170);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,3.7),sharey=True,layout="constrained")
    for ax,index in zip(axes,STREAMS):
        r=next(r for r in result["normal_runs"] if r["stream"]==f"development-{index:03d}" and r["policy"]=="reversible")
        for name,color,initial in (("active","#2563eb",24),("suppressed","#d97706",0)):
            ax.step([0]+[x["step"] for x in r.get("eligibility_trajectory",[])],
                    [initial]+[x[name] for x in r.get("eligibility_trajectory",[])],where="post",label=name.title(),color=color)
        ax.axhline(6,color="#94a3b8",linestyle="--",linewidth=1,label="Active floor")
        for e in r.get("event_trace",[]):
            if e["kind"]=="restored":
                ax.axvline(e["step"]+1,color="#059669",alpha=.25,linewidth=1)
        ax.set(title=f"Reversible · stream {index:03d}",xlabel="Completed query",ylim=(0,25),xlim=(0,50))
        ax.grid(alpha=.2)
    axes[0].set_ylabel("Memories")
    axes[1].legend(fontsize=8)
    fig.suptitle("Eligibility trajectories · green markers indicate restoration",fontsize=12)
    fig.savefig(root/"reports/phase5_eligibility.png",dpi=170);plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--freeze",action="store_true")
    args=parser.parse_args();sys.addaudithook(deny_network)
    result,pilot,execution,config=analyze(ROOT)
    write_report(ROOT,result)
    write_figures(ROOT,result)
    if args.freeze:
        freeze_main(ROOT,result,pilot,execution,config)
    print(json.dumps({"decision":result["decision"],"gates":result["freeze_decision"],"budget":result["budget"]}))


if __name__=="__main__":
    main()
